import unittest

from decimal import Decimal
from unittest.mock import Mock

from botocore.loaders import create_loader
from botocore.model import ServiceModel
from botocore.validate import validate_parameters

from persistence import (
    build_cost_items,
    serialize_item,
    persist_snapshot,
)


class PersistenceTests(unittest.TestCase):

    def setUp(self):
        self.client = Mock()
        self.table_name = "test-cost-history"
        self.date = "2026-12-17"
        self.run_id = "test-run"

        self.costs = {
            "date": self.date,
            "currency": "USD",
            "account_total": Decimal("10.25"),
            "estimated": True,
            "views": {
                "team": [
                    {
                        "team": "platform",
                        "service": "Lambda",
                        "amount": Decimal("10.25"),
                    }
                ],
                "owner": [
                    {
                        "owner": "Aryan",
                        "service": "Lambda",
                        "amount": Decimal("10.25"),
                    }
                ],
                "environment": [
                    {
                        "environment": "dev",
                        "service": "Lambda",
                        "amount": Decimal("10.25"),
                    }
                ],
            },
            "reconciliation_delta": {
                "team": Decimal("0"),
                "owner": Decimal("0"),
                "environment": Decimal("0"),
            },
        }

        self.forecast = {
            "status": "UNAVAILABLE",
            "remaining_month_cost": None,
        }

    def persist(self):
        return persist_snapshot(
            self.client,
            self.table_name,
            self.date,
            self.run_id,
            self.costs,
            self.forecast,
        )

    def test_decimal_serialization(self):
        result = serialize_item({
            "amount": Decimal("12.50")
        })

        self.assertEqual(
            result["amount"],
            {"N": "12.50"},
        )

    def test_build_cost_items(self):
        items = build_cost_items(
            self.date,
            self.run_id,
            self.costs,
        )

        self.assertEqual(len(items), 3)

        keys = {item["SK"] for item in items}

        self.assertEqual(len(keys), 3)

        self.assertEqual(
            items[0]["PK"],
            "DAY#2026-12-17",
        )

    def test_reconciliation_failure(self):
        self.costs["account_total"] = Decimal("20")

        with self.assertRaises(ValueError):
            self.persist()

        self.client.transact_write_items.assert_not_called()

    def test_successful_persistence(self):
        result = self.persist()

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["records_written"], 3)

        self.assertEqual(
            self.client.transact_write_items.call_count,
            2,
        )

    def test_atomic_final_commit(self):
        self.persist()

        final_call = (
            self.client.transact_write_items
            .call_args_list[-1]
        )

        actions = final_call.kwargs["TransactItems"]

        self.assertEqual(len(actions), 4)
        self.assertEqual(actions[2]["Put"]["Item"]["SK"], {"S": "VERSION#" + self.run_id})
        self.assertIn("stage_state", actions[3]["Update"]["ConditionExpression"])

        self.assertIn("Put", actions[0])
        self.assertIn("Update", actions[1])

        summary = actions[0]["Put"]["Item"]

        self.assertEqual(
            summary["committed_run_id"],
            {"S": self.run_id},
        )

    def test_failure_prevents_commit(self):
        self.client.transact_write_items.side_effect = (
            RuntimeError("Simulated database failure")
        )

        with self.assertRaises(RuntimeError):
            self.persist()

        self.assertEqual(
            self.client.transact_write_items.call_count,
            1,
        )

    def test_stale_delta_rejected(self):
        self.costs["reconciliation_delta"]["team"] = Decimal("42")
        with self.assertRaisesRegex(ValueError, "metadata"):
            self.persist()
        self.client.transact_write_items.assert_not_called()

    def test_invalid_snapshot_rejected(self):
        for key, value in (("date", "2026-12-16"), ("currency", "AUD"),
                           ("views", {"other": []})):
            with self.subTest(key=key):
                previous = self.costs[key]
                self.costs[key] = value
                with self.assertRaises(ValueError):
                    self.persist()
                self.client.transact_write_items.assert_not_called()
                self.costs[key] = previous

    def test_duplicate_identity_rejected(self):
        rows = self.costs["views"]["team"]
        rows.append({**rows[0], "amount": Decimal("0")})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.persist()
        self.client.transact_write_items.assert_not_called()

    def test_cent_boundary_and_null_forecast(self):
        for delta in (Decimal("-0.01"), Decimal("0.01")):
            self.costs["views"]["owner"][0]["amount"] = Decimal("10.25") + delta
            self.costs["reconciliation_delta"]["owner"] = delta
            self.persist()
            actions = self.client.transact_write_items.call_args.kwargs["TransactItems"]
            summary = actions[0]["Put"]["Item"]
            self.assertEqual(summary["reconciliation_delta"]["M"]["owner"],
                             {"N": str(delta)})
            self.assertEqual(summary["forecast"]["M"]["remaining_month_cost"],
                             {"NULL": True})

    def test_subcent_excess_rejected(self):
        for delta in (Decimal("-0.0101"), Decimal("0.0101")):
            self.costs["views"]["environment"][0]["amount"] = Decimal("10.25") + delta
            self.costs["reconciliation_delta"]["environment"] = delta
            with self.assertRaisesRegex(ValueError, "environment"):
                self.persist()
        self.client.transact_write_items.assert_not_called()

    def add_extra_rows(self):
        for dimension, rows in self.costs["views"].items():
            rows.extend({dimension: str(i), "service": "S3", "amount": Decimal("0")}
                        for i in range(16))

    def test_every_batch_and_commit_require_current_owner(self):
        self.add_extra_rows()
        self.assertEqual(self.persist()["records_written"], 51)
        model = ServiceModel(create_loader().load_service_model("dynamodb", "service-2"))
        shape = model.operation_model("TransactWriteItems").input_shape
        calls = self.client.transact_write_items.call_args_list
        self.assertEqual(len(calls), 4)
        for call, count in zip(calls, [25, 25, 1, 0]):
            validate_parameters(call.kwargs, shape)
            actions = call.kwargs["TransactItems"]
            if count:
                self.assertEqual(len(actions), count + 2)
                condition = actions[0]["ConditionCheck"]
                self.assertIn("stage_state", actions[1]["ConditionCheck"]["ConditionExpression"])
                for action in actions[2:]:
                    self.assertEqual(action["Put"]["Item"]["run_id"], {"S": self.run_id})
            else:
                condition = actions[1]["Update"]
                self.assertIn("REMOVE lease_until", condition["UpdateExpression"])
                self.assertEqual(condition["ExpressionAttributeValues"][":completed"],
                                 {"S": "COMPLETED"})
            self.assertEqual(condition["Key"], serialize_item({
                "PK": f"RUN#{self.date}", "SK": "STATUS",
            }))
            self.assertEqual(condition["ConditionExpression"],
                             "#status = :in_progress AND run_id = :run_id AND lease_until > :now")
            values = condition["ExpressionAttributeValues"]
            self.assertEqual(values[":run_id"], {"S": self.run_id})
            self.assertEqual(values[":in_progress"], {"S": "IN_PROGRESS"})
            self.assertTrue(values[":now"]["N"].isdigit())

    def test_later_failure_prevents_publication(self):
        self.add_extra_rows()
        self.client.transact_write_items.side_effect = [{}, RuntimeError("lease lost")]
        with self.assertRaisesRegex(RuntimeError, "lease lost"):
            self.persist()
        calls = self.client.transact_write_items.call_args_list
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn("ConditionCheck", call.kwargs["TransactItems"][0])


if __name__ == "__main__":
    unittest.main()
