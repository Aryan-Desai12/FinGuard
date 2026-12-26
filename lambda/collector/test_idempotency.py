import unittest

from unittest.mock import Mock
from botocore.exceptions import ClientError


from idempotency import (
    acquire_run,
    release_failed_run,
    LEASE_DURATION_SECONDS,
)


def rejected():
    return ClientError({"Error": {"Code": "TransactionCanceledException"},
                        "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]},
                       "TransactWriteItems")



class ConditionalCheckFailedException(Exception):
    pass


class IdempotencyTests(unittest.TestCase):

    def setUp(self):
        self.table = Mock()
        self.writer = Mock()

        self.table.meta.client.exceptions\
            .ConditionalCheckFailedException = (
                ConditionalCheckFailedException
            )

        self.collection_date = "2026-12-17"
        self.now = 1000

    def test_first_execution(self):
        result = acquire_run(
            self.table, self.writer,
            self.collection_date,
            now=self.now,
        )

        self.assertEqual(result["status"], "ACQUIRED")

        self.assertIsNotNone(result["run_id"])

        self.assertEqual(
            result["lease_until"],
            self.now + LEASE_DURATION_SECONDS,
        )

        self.writer.transact_write_items.assert_called_once()
        tx = self.writer.transact_write_items.call_args.kwargs["TransactItems"]
        self.assertEqual(tx[1]["Put"]["Item"]["SK"], {"S": "STAGING#" + result["run_id"]})
        self.assertEqual(tx[0]["Put"]["Item"]["run_id"], tx[1]["Put"]["Item"]["run_id"])
        self.assertIn("ConditionCheck", tx[2])

    def test_duplicate_completed_execution(self):
        self.writer.transact_write_items.side_effect = rejected()

        self.table.get_item.return_value = {
            "Item": {
                "status": "COMPLETED",
                "run_id": "previous-run",
            }
        }

        result = acquire_run(
            self.table, self.writer,
            self.collection_date,
            now=self.now,
        )

        self.assertEqual(
            result["status"],
            "ALREADY_COMPLETED",
        )

        self.assertEqual(result["run_id"], "previous-run")

        self.table.get_item.assert_called_once()

    def test_concurrent_execution(self):
        self.writer.transact_write_items.side_effect = rejected()

        self.table.get_item.return_value = {
            "Item": {
                "status": "IN_PROGRESS",
                "run_id": "active-run", "lease_until": self.now + 1,
            }
        }

        result = acquire_run(
            self.table, self.writer,
            self.collection_date,
            now=self.now,
        )

        self.assertEqual(result["status"], "BUSY")

    def test_expired_lease_condition(self):
        acquire_run(
            self.table, self.writer,
            self.collection_date,
            now=self.now,
        )

        arguments = self.writer.transact_write_items.call_args.kwargs["TransactItems"][0]["Put"]

        self.assertIn(
            "lease_until <= :now",
            arguments["ConditionExpression"],
        )

        self.assertEqual(
            arguments["ExpressionAttributeValues"][":now"],
            {"N": str(self.now)},
        )

    def test_release_failed_execution(self):
        result = release_failed_run(
            self.table,
            self.collection_date,
            "failed-run",
        )

        self.assertTrue(result)

        self.table.update_item.assert_called_once()

    def test_old_execution_cannot_release_new_lease(self):
        self.table.update_item.side_effect = (
            ConditionalCheckFailedException()
        )

        result = release_failed_run(
            self.table,
            self.collection_date,
            "old-run",
        )

        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
