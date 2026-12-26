import unittest
from datetime import date
from unittest.mock import Mock, patch
from uuid import uuid4

from botocore.exceptions import ClientError

from handler import collect_snapshot, lambda_handler
from idempotency import acquire_run
from refresh import Refresh, RefreshConflict


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.event = {
            "date": "2020-12-17", "refresh": True,
            "expected_run_id": str(uuid4()), "refresh_request_id": str(uuid4()),
        }
        self.req = Refresh.parse(self.event)

    @patch("handler.clients")
    def test_invalid_requests_never_create_clients(self, clients):
        cases = [{k: v for k, v in self.event.items() if k != missing}
                 for missing in self.event]
        cases.extend({**self.event, **change} for change in (
            {"refresh": 1}, {"refresh": False}, {"refresh_request_id": None},
            {"expected_run_id": "bad"}, {"date": "2020-02-28", "extra": True},
        ))
        for event in cases:
            with self.subTest(event=event), self.assertRaises(ValueError):
                lambda_handler(event, None)
        clients.assert_not_called()

    def test_reject_missing_before_ce(self):
        table, writer, ce = Mock(), Mock(), Mock()
        table.get_item.return_value = {}
        with self.assertRaises(RefreshConflict):
            collect_snapshot(table, writer, ce, date.fromisoformat(self.req.day),
                             date(2026, 12, 26), self.req)
        self.assertFalse(ce.method_calls or writer.method_calls)

    def test_incomplete_receipt_cannot_claim_success(self):
        table = Mock()
        table.get_item.side_effect = [
            {"Item": {"status": "COMPLETED", "run_id": "new",
                      "expected_run_id": self.req.expected}}, {},
        ]
        with self.assertRaises(RefreshConflict):
            self.req.completed(table)

    def test_nonconditional_cancellation_propagates(self):
        table, writer = Mock(), Mock()
        writer.transact_write_items.side_effect = ClientError({
            "Error": {"Code": "TransactionCanceledException"},
            "CancellationReasons": [{"Code": "ThrottlingError"}],
        }, "TransactWriteItems")
        with self.assertRaises(ClientError):
            acquire_run(table, writer, self.req.day, refresh=self.req)
        table.get_item.assert_not_called()
