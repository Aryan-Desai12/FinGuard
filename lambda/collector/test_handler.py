import json
import os
import unittest
from datetime import date
from unittest.mock import Mock, call, patch

from botocore.exceptions import ClientError, ReadTimeoutError

from handler import CollectionBusy, clients, collect_snapshot, lambda_handler
from test_cost_explorer import FakeCostExplorer
from test_forecast import DataUnavailableException, FakeForecastClient
from test_idempotency import ConditionalCheckFailedException, rejected


class HandlerTests(unittest.TestCase):
    day = date(2026, 12, 17)
    today = date(2026, 12, 26)

    def setUp(self):
        self.table = Mock()
        self.table.name = "test-cost-history"
        self.table.meta.client.exceptions.ConditionalCheckFailedException = (
            ConditionalCheckFailedException
        )
        self.writer = Mock()
        self.ce = Mock()
        self.ce.get_cost_and_usage.side_effect = FakeCostExplorer().get_cost_and_usage
        self.ce.get_cost_forecast.side_effect = FakeForecastClient().get_cost_forecast
        self.ce.exceptions.DataUnavailableException = DataUnavailableException
        self.enterContext(patch("idempotency.uuid.uuid4", return_value="mine"))
        self.logs = self.enterContext(patch("builtins.print"))

    def collect(self):
        return collect_snapshot(self.table, self.writer, self.ce, self.day, self.today)

    def reject_lease(self, status):
        self.writer.transact_write_items.side_effect = rejected()
        self.table.get_item.return_value = {"Item": {"status": status, "run_id": "other", "lease_until": 9999999999}}

    @patch.dict(os.environ, AWS_REGION="ap-southeast-2", COST_TABLE_NAME="test-cost-history")
    @patch("handler.clients")
    @patch("handler.datetime")
    def test_lambda_publishes_json_safe_summary(self, clock, factory):
        clock.now.return_value.date.return_value = self.today
        factory.return_value = self.table, self.writer, self.ce
        order = Mock()
        order.attach_mock(self.writer, "writer")
        order.attach_mock(self.ce, "ce")
        result = lambda_handler({"date": self.day.isoformat()}, None)
        factory.assert_called_once_with("ap-southeast-2", self.table.name)
        self.assertEqual(order.method_calls[0][0], "writer.transact_write_items")
        self.assertEqual(self.ce.get_cost_and_usage.call_count, 4)
        self.assertEqual(self.ce.get_cost_forecast.call_args.kwargs["TimePeriod"]["Start"],
                         self.today.isoformat())
        self.assertEqual(result, {
            "status": "COMPLETED", "date": self.day.isoformat(), "run_id": "mine",
            "records_written": 6, "currency": "USD", "estimated": True,
            "record_counts": {"team": 2, "owner": 2, "environment": 2},
            "forecast_status": "AVAILABLE",
        })
        json.dumps(result)
        log = json.loads(self.logs.call_args.args[0])
        self.assertNotIn("account_total", log)
        self.assertEqual(log["status"], "COMPLETED")
        self.assertEqual(self.writer.transact_write_items.call_count, 3)
        put = self.writer.transact_write_items.call_args.kwargs["TransactItems"][0]["Put"]
        self.assertEqual(put["TableName"], self.table.name)
        self.assertEqual(put["Item"]["forecast"]["M"]["remaining_month_cost"], {"N": "10.25"})
        self.table.update_item.assert_not_called()

    @patch("handler.clients")
    def test_invalid_input_before_clients(self, factory):
        for event in ([], None, {"date": None}, {"date": "20261217"},
                      {"date": "2026-W51-4"}, {"date": "2026-02-30"},
                      {"date": "9999-12-31"}):
            with self.subTest(event=event), self.assertRaises(ValueError):
                lambda_handler(event, None)
        factory.assert_not_called()

    def test_duplicate_skips_collection(self):
        self.reject_lease("COMPLETED")
        self.assertEqual(self.collect(), {
            "status": "ALREADY_COMPLETED", "date": self.day.isoformat(), "run_id": "other",
        })
        self.assertTrue(self.table.get_item.call_args.kwargs["ConsistentRead"])
        self.assertFalse(self.ce.method_calls)
        self.writer.transact_write_items.assert_called_once()
        self.assertIn("Put", self.writer.transact_write_items.call_args.kwargs["TransactItems"][0])
        self.table.update_item.assert_not_called()

    def test_busy_raises_for_retry(self):
        self.reject_lease("IN_PROGRESS")
        with self.assertRaises(CollectionBusy):
            self.collect()
        self.assertFalse(self.ce.method_calls)
        self.writer.transact_write_items.assert_called_once()
        self.assertIn("Put", self.writer.transact_write_items.call_args.kwargs["TransactItems"][0])
        self.table.update_item.assert_not_called()

    def test_unavailable_forecast_commits(self):
        self.ce.get_cost_forecast.side_effect = DataUnavailableException()
        result = self.collect()
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["forecast_status"], "UNAVAILABLE")
        summary = self.writer.transact_write_items.call_args.kwargs["TransactItems"][0]["Put"]
        self.assertEqual(summary["Item"]["forecast"]["M"]["remaining_month_cost"], {"NULL": True})

    def test_ce_failure_releases_owned_lease(self):
        self.ce.get_cost_and_usage.side_effect = RuntimeError("CE failed")
        with self.assertRaisesRegex(RuntimeError, "CE failed"):
            self.collect()
        release = self.table.update_item.call_args.kwargs
        self.assertEqual(release["ExpressionAttributeValues"][":run_id"], "mine")
        self.assertIn("run_id = :run_id", release["ConditionExpression"])
        self.writer.transact_write_items.assert_called_once()
        self.assertIn("Put", self.writer.transact_write_items.call_args.kwargs["TransactItems"][0])

    def test_release_failure_preserves_forecast_error(self):
        self.ce.get_cost_forecast.side_effect = RuntimeError("forecast denied")
        self.table.update_item.side_effect = RuntimeError("release failed")
        with self.assertRaisesRegex(RuntimeError, "forecast denied"):
            self.collect()
        self.writer.transact_write_items.assert_called_once()
        self.assertIn("Put", self.writer.transact_write_items.call_args.kwargs["TransactItems"][0])
        self.assertIn("lease_release_failed", self.logs.call_args.args[0])

    def test_bad_totals_do_not_stage(self):
        def inconsistent(**kwargs):
            page = FakeCostExplorer().get_cost_and_usage(**kwargs)
            if "GroupBy" in kwargs:
                page["ResultsByTime"][0]["Groups"].pop()
            return page

        self.ce.get_cost_and_usage.side_effect = inconsistent
        with self.assertRaisesRegex(ValueError, "Reconciliation"):
            self.collect()
        self.writer.transact_write_items.assert_called_once()
        self.assertIn("Put", self.writer.transact_write_items.call_args.kwargs["TransactItems"][0])
        self.table.update_item.assert_called_once()

    def lost_response(self, owner, pointer):
        self.writer.transact_write_items.side_effect = [
            {}, {}, ReadTimeoutError(endpoint_url="https://example.invalid")
        ]
        self.table.get_item.side_effect = [
            {"Item": {"status": "COMPLETED", "run_id": owner}},
            {"Item": {"committed_run_id": pointer}},
        ]

    def test_lost_response_confirmed(self):
        self.lost_response("mine", "mine")
        result = self.collect()
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["records_written"], 6)
        self.assertEqual(self.table.get_item.call_args_list, [
            call(Key={"PK": "RUN#2026-12-17", "SK": "STATUS"}, ConsistentRead=True),
            call(Key={"PK": "DAY#2026-12-17", "SK": "SUMMARY"}, ConsistentRead=True),
        ])
        self.table.update_item.assert_not_called()

    def test_other_run_won(self):
        self.lost_response("other", "other")
        result = self.collect()
        self.assertEqual(result["status"], "ALREADY_COMPLETED")
        self.assertEqual(result["run_id"], "other")
        self.assertNotIn("records_written", result)
        self.table.update_item.assert_not_called()

    def test_inconsistent_pointer_is_not_success(self):
        self.lost_response("mine", "different")
        with self.assertRaises(ReadTimeoutError):
            self.collect()
        self.table.update_item.assert_called_once()

    def test_read_failure_preserves_timeout(self):
        self.lost_response("mine", "mine")
        self.table.get_item.side_effect = RuntimeError("read failed")
        with self.assertRaises(ReadTimeoutError):
            self.collect()
        self.table.update_item.assert_called_once()

    def test_stale_writer_cannot_claim_success(self):
        failure = ClientError({"Error": {"Code": "TransactionCanceledException"}},
                              "TransactWriteItems")
        self.writer.transact_write_items.side_effect = [{}, {}, failure]
        self.table.get_item.return_value = {"Item": {"status": "IN_PROGRESS", "run_id": "new"}}
        self.table.update_item.side_effect = ConditionalCheckFailedException()
        with self.assertRaises(ClientError):
            self.collect()
        self.table.update_item.assert_called_once()

    def test_access_denied_propagates(self):
        self.writer.transact_write_items.side_effect = [{}, ClientError(
            {"Error": {"Code": "AccessDeniedException"}}, "TransactWriteItems"
        )]
        with self.assertRaises(ClientError):
            self.collect()
        self.table.get_item.assert_not_called()
        self.table.update_item.assert_called_once()

    @patch("handler.boto3")
    def test_separate_clients_reused(self, sdk):
        self.addCleanup(clients.cache_clear)
        table, writer, ce = clients("ap-southeast-2", self.table.name)
        self.assertEqual(clients("ap-southeast-2", self.table.name), (table, writer, ce))
        sdk.resource.return_value.Table.assert_called_once_with(self.table.name)
        self.assertIsNot(writer, table.meta.client)
        self.assertEqual([(c.args[0], c.kwargs["region_name"]) for c in sdk.client.call_args_list],
                         [("dynamodb", "ap-southeast-2"), ("ce", "us-east-1")])


if __name__ == "__main__":
    unittest.main()
