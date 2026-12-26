import hashlib
import json
from unittest.mock import patch

from botocore.exceptions import ClientError

from fixture import SnapshotCase
from idempotency import acquire_run, day_key, read, run_key
from persistence import write_cost_batches
from snapshot_cleanup import cleanup, query


NOW = 1800000000
WEEK = 7 * 86400


class CleanupTests(SnapshotCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("snapshot_cleanup.time.time", return_value=NOW))

    def abandon(self, count=2, age=WEEK, refresh=None):
        lease = acquire_run(self.table, self.writer, self.day,
                            now=NOW - age - 240, refresh=refresh)
        rid = lease["run_id"]
        rows = []
        for i in range(count):
            tag = f"private-{i}"
            identity = json.dumps(["team", tag, "S3"], separators=(",", ":"))
            digest = hashlib.sha256(identity.encode()).hexdigest()
            rows.append({**day_key(self.day, f"COST#{rid}#TEAM#{digest}"),
                         "date": self.day, "run_id": rid, "record_type": "COST",
                         "service": "S3", "team": tag, "dimension": "team", "amount": i})
        with patch("persistence.time.time", return_value=lease["lease_until"] - 1):
            write_cost_batches(self.writer, self.table.name, self.day, rid, rows, refresh)
        return rid

    def stage(self, rid):
        return read(self.table, day_key(self.day, "STAGING#" + rid))

    def rows(self, rid):
        return list(query(self.table, self.day, "COST#" + rid + "#"))

    def review(self, rid):
        return cleanup(self.table, self.day, rid=rid)[0]["review"]

    def execute(self, rid, token):
        return cleanup(self.table, self.day, rid=rid, writer=self.writer, review=token)

    def test_default_dry_run_and_boundary(self):
        rid = self.abandon(age=WEEK - 1)
        self.assertEqual(cleanup(self.table, self.day), [])
        before = self.stage(rid)
        with patch("snapshot_cleanup.time.time", return_value=NOW + 1):
            report = cleanup(self.table, self.day)
        self.assertEqual(report[0]["count"], 2)
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(self.stage(rid), before)
        self.assertEqual(len(self.rows(rid)), 2)
        self.assertTrue(cleanup(self.table, self.day, retention=6))
        with self.assertRaises(ValueError):
            cleanup(self.table, self.day, retention=0)

    def test_active_and_unknown_records_protected(self):
        rid = self.abandon(age=-60)
        self.assertFalse(cleanup(self.table, self.day))
        self.table.delete_item(Key=day_key(self.day, "STAGING#" + rid))
        with patch("snapshot_cleanup.time.time", return_value=NOW + 2 * WEEK):
            self.assertFalse(cleanup(self.table, self.day))
        self.assertEqual(len(self.rows(rid)), 2)

    def test_current_and_historical_versions_protected(self):
        first = self.collect()["run_id"]
        second = self.collect(self.request())["run_id"]
        for rid in (first, second):
            # Even inconsistent STAGING metadata cannot override version evidence.
            self.table.put_item(Item={**self.stage(rid), "stage_state": "STAGING",
                                     "lease_until": NOW - WEEK})
        self.assertEqual(cleanup(self.table, self.day), [])
        self.assertEqual(len(self.rows(first)), 6)
        self.assertEqual(len(self.rows(second)), 6)

    def test_legacy_current_pointer_protected(self):
        rid = self.abandon()
        self.table.put_item(Item={**day_key(self.day), "committed_run_id": rid})
        self.assertEqual(cleanup(self.table, self.day), [])

    def test_invalid_row_identity_blocks_run(self):
        rid = self.abandon()
        self.table.put_item(Item={**self.rows(rid)[0], "team": "other"})
        self.assertEqual(cleanup(self.table, self.day), [])

    def test_execute_requires_specific_review(self):
        rid = self.abandon()
        for scope, review in ((None, "x"), (rid, None), (rid, "changed")):
            with self.assertRaises(ValueError):
                cleanup(self.table, self.day, rid=scope, writer=self.writer, review=review)
        self.assertEqual(self.stage(rid)["stage_state"], "STAGING")

    def test_renewed_execution_blocks_fencing(self):
        rid = self.abandon()
        token = self.review(rid)
        real = self.writer.transact_write_items

        def renew(**kwargs):
            self.table.put_item(Item={**read(self.table, run_key(self.day)),
                                     "lease_until": NOW + 60})
            return real(**kwargs)

        with patch.object(self.writer, "transact_write_items", renew):
            with self.assertRaises(ClientError):
                self.execute(rid, token)
        self.assertEqual(self.stage(rid)["stage_state"], "STAGING")
        self.assertEqual(len(self.rows(rid)), 2)

    def test_publication_race_stops_deletes(self):
        rid = self.abandon()
        token = self.review(rid)
        real = self.writer.transact_write_items

        def race(**kwargs):
            if "Delete" in kwargs["TransactItems"][-1]:
                self.table.put_item(Item={**day_key(self.day), "committed_run_id": rid})
            return real(**kwargs)

        with patch.object(self.writer, "transact_write_items", race):
            with self.assertRaises(ClientError):
                self.execute(rid, token)
        self.assertEqual(self.stage(rid)["stage_state"], "FENCED")
        self.assertEqual(len(self.rows(rid)), 2)

    def test_partial_cleanup_resumes_with_new_review(self):
        rid = self.abandon(26)
        old = self.review(rid)
        real = self.writer.transact_write_items
        count = 0

        def fail_later(**kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise RuntimeError("interrupted")
            return real(**kwargs)

        with patch.object(self.writer, "transact_write_items", fail_later):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.execute(rid, old)
        self.assertEqual(len(self.rows(rid)), 1)
        self.assertEqual(self.stage(rid)["stage_state"], "FENCED")
        with self.assertRaises(ValueError):
            self.execute(rid, old)
        self.execute(rid, self.review(rid))
        self.assertEqual(self.stage(rid)["stage_state"], "CLEANED")
        self.assertFalse(self.rows(rid))
        self.assertFalse(cleanup(self.table, self.day))

    def test_cleanup_fences_delayed_writes_permanently(self):
        rid = self.abandon()
        old_rows = self.rows(rid)
        self.execute(rid, self.review(rid))
        with patch("persistence.time.time", return_value=NOW - WEEK - 1):
            with self.assertRaises(ClientError):
                write_cost_batches(self.writer, self.table.name, self.day, rid, old_rows)
        self.assertFalse(self.rows(rid))
        self.assertEqual(self.collect()["status"], "COMPLETED")

    def test_cleanup_refresh_after_another_refresh(self):
        first = self.collect()["run_id"]
        abandoned = self.abandon(refresh=self.request())
        second = self.collect(self.request())["run_id"]
        self.execute(abandoned, self.review(abandoned))
        self.assertEqual(self.current()["committed_run_id"], second)
        self.assertEqual(len(self.rows(first)), 6)
        self.assertEqual(len(self.rows(second)), 6)
        self.assertFalse(self.rows(abandoned))

    def test_paginated_query_does_not_scan(self):
        original = self.table.query
        with patch.object(self.table, "query", side_effect=lambda **kw: original(Limit=1, **kw)):
            self.abandon(3)
            self.assertEqual(cleanup(self.table, self.day)[0]["count"], 3)

    def test_delayed_commit_cannot_publish_after_cleanup(self):
        from persistence import commit_snapshot
        rid = self.abandon()
        self.execute(rid, self.review(rid))
        costs = {"account_total": 0, "currency": "USD", "estimated": True,
                 "views": {}, "reconciliation_delta": {}}
        with patch("persistence.time.time", return_value=NOW - WEEK - 1):
            with self.assertRaises(ClientError):
                commit_snapshot(self.writer, self.table.name, self.day, rid, costs, {})
        self.assertFalse(self.current())
        self.assertFalse(read(self.table, day_key(self.day, "VERSION#" + rid)))

    def test_changed_review_scope_is_rejected(self):
        rid = self.abandon()
        review = self.review(rid)
        with self.assertRaises(ValueError):
            cleanup(self.table, self.day, retention=1, rid=rid, writer=self.writer, review=review)
        self.assertEqual(self.stage(rid)["stage_state"], "STAGING")
