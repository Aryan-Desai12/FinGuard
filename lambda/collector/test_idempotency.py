import unittest

from unittest.mock import Mock

from idempotency import (
    acquire_run,
    release_failed_run,
    LEASE_DURATION_SECONDS,
)


class ConditionalCheckFailedException(Exception):
    pass


class IdempotencyTests(unittest.TestCase):

    def setUp(self):
        self.table = Mock()

        self.table.meta.client.exceptions\
            .ConditionalCheckFailedException = (
                ConditionalCheckFailedException
            )

        self.collection_date = "2026-12-17"
        self.now = 1000

    def test_first_execution(self):
        result = acquire_run(
            self.table,
            self.collection_date,
            now=self.now,
        )

        self.assertEqual(result["status"], "ACQUIRED")

        self.assertIsNotNone(result["run_id"])

        self.assertEqual(
            result["lease_until"],
            self.now + LEASE_DURATION_SECONDS,
        )

        self.table.put_item.assert_called_once()

    def test_duplicate_completed_execution(self):
        self.table.put_item.side_effect = (
            ConditionalCheckFailedException()
        )

        self.table.get_item.return_value = {
            "Item": {
                "status": "COMPLETED",
                "run_id": "previous-run",
            }
        }

        result = acquire_run(
            self.table,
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
        self.table.put_item.side_effect = (
            ConditionalCheckFailedException()
        )

        self.table.get_item.return_value = {
            "Item": {
                "status": "IN_PROGRESS",
                "run_id": "active-run",
            }
        }

        result = acquire_run(
            self.table,
            self.collection_date,
            now=self.now,
        )

        self.assertEqual(result["status"], "BUSY")

    def test_expired_lease_condition(self):
        acquire_run(
            self.table,
            self.collection_date,
            now=self.now,
        )

        arguments = self.table.put_item.call_args.kwargs

        self.assertIn(
            "lease_until <= :now",
            arguments["ConditionExpression"],
        )

        self.assertEqual(
            arguments["ExpressionAttributeValues"][":now"],
            self.now,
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