from unittest.mock import patch

from botocore.exceptions import ClientError, ReadTimeoutError

from fixture import SnapshotCase
from handler import CollectionBusy
from idempotency import acquire_run, day_key, read, release_failed_run, run_key
from persistence import commit_snapshot, write_cost_batches
from refresh import RefreshConflict


class VersionTests(SnapshotCase):
    def test_multiple_versions_delayed_replay(self):
        self.collect()
        req = self.request()
        old = self.current()
        second = self.collect(req)
        third = self.collect(self.request())
        self.ce.reset_mock()
        self.assertEqual(self.collect(req)["run_id"], second["run_id"])
        self.assertEqual(self.collect()["run_id"], third["run_id"])
        self.assertFalse(self.ce.method_calls)
        self.assertEqual(self.current()["previous_run_id"], second["run_id"])
        for rid in (old["committed_run_id"], second["run_id"], third["run_id"]):
            archive = read(self.table, day_key(self.day, "VERSION#" + rid))
            self.assertEqual(archive["committed_run_id"], rid)
            stage = read(self.table, day_key(self.day, "STAGING#" + rid))
            self.assertEqual(stage["stage_state"], "COMMITTED")

    def test_legacy_first_refresh(self):
        self.collect()
        old = self.current()
        old.pop("versioned")
        self.table.put_item(Item=old)
        self.table.delete_item(Key=day_key(self.day, "VERSION#" + old["committed_run_id"]))
        self.collect(self.request())
        archive = read(self.table, day_key(self.day, "VERSION#" + old["committed_run_id"]))
        self.assertEqual(archive, {**old, "record_type": "VERSION",
                                   "SK": "VERSION#" + old["committed_run_id"]})

    def test_active_refresh_excludes_same_and_different_requests(self):
        self.collect()
        original = self.current()
        req = self.request()
        acquire_run(self.table, self.writer, self.day, refresh=req)
        self.ce.reset_mock()
        for contender in (req, self.request()):
            with self.assertRaises(CollectionBusy):
                self.collect(contender)
        self.assertEqual(self.collect()["status"], "ALREADY_COMPLETED")
        self.assertEqual(self.current(), original)
        self.assertFalse(self.ce.method_calls)

    def test_stale_and_conflicting_parameters(self):
        self.collect()
        req, stale = self.request(), self.request()
        self.collect(req)
        conflicting = self.request()
        conflicting.request_id = req.request_id
        self.ce.reset_mock()
        for item in (stale, conflicting):
            with self.assertRaises(RefreshConflict):
                self.collect(item)
        self.assertFalse(self.ce.method_calls)

    def test_changed_pointer_between_check_and_acquisition(self):
        self.collect()
        req = self.request()
        req.check(self.table)
        self.collect(self.request())
        with self.assertRaises(RefreshConflict):
            acquire_run(self.table, self.writer, self.day, refresh=req)
        self.assertFalse(read(self.table, req.key))

    def test_failed_refresh_retries_without_losing_prior_snapshot(self):
        self.collect()
        old, req = self.current(), self.request()
        real = self.writer.transact_write_items
        calls = 0

        def fail_second_batch(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError("batch failed")
            return real(**kwargs)

        with patch("persistence.BATCH_SIZE", 2), patch.object(
                self.writer, "transact_write_items", fail_second_batch):
            with self.assertRaisesRegex(RuntimeError, "batch failed"):
                self.collect(req)
        self.assertEqual(self.current(), old)
        self.assertEqual(self.collect()["run_id"], req.expected)
        failed = read(self.table, req.key)["run_id"]
        replacement = self.collect(req)
        self.assertNotEqual(replacement["run_id"], failed)
        self.assertEqual(self.current()["committed_run_id"], replacement["run_id"])

    def test_expired_owner_cannot_write_commit_or_release(self):
        self.collect()
        req = self.request()
        req.check(self.table)
        old = acquire_run(self.table, self.writer, self.day, now=1, refresh=req)["run_id"]
        acquire_run(self.table, self.writer, self.day, refresh=req)
        self.assertFalse(release_failed_run(self.table, self.day, old, req))
        with self.assertRaises(ClientError):
            write_cost_batches(self.writer, self.table.name, self.day, old,
                               [day_key(self.day, "COST#" + old)], req)
        with self.assertRaises(ClientError):
            commit_snapshot(self.writer, self.table.name, self.day, old,
                            {**self.current(), "views": {}}, {}, req)
        self.assertEqual(self.current()["committed_run_id"], req.expected)

    def test_pointer_change_blocks_publication(self):
        self.collect()
        req = self.request()
        req.check(self.table)
        rid = acquire_run(self.table, self.writer, self.day, refresh=req)["run_id"]
        self.table.put_item(Item={**self.current(), "committed_run_id": "changed"})
        with self.assertRaises(ClientError):
            commit_snapshot(self.writer, self.table.name, self.day, rid,
                            {**self.current(), "views": {}}, {}, req)
        self.assertEqual(read(self.table, req.key)["status"], "IN_PROGRESS")
        self.assertFalse(read(self.table, day_key(self.day, "VERSION#" + rid)))

    def test_lost_response_confirms_only_correct_receipt(self):
        self.collect()
        real = self.writer.transact_write_items

        def lose_response(**kwargs):
            result = real(**kwargs)
            if "Update" in kwargs["TransactItems"][1]:
                raise ReadTimeoutError(endpoint_url="https://example.invalid")
            return result

        with patch.object(self.writer, "transact_write_items", lose_response):
            result = self.collect(self.request())
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(self.current()["committed_run_id"], result["run_id"])

    def test_lost_response_before_commit_does_not_accept_old_owner(self):
        self.collect()
        req = self.request()
        with patch("persistence.commit_snapshot",
                   side_effect=ReadTimeoutError(endpoint_url="https://example.invalid")):
            with self.assertRaises(ReadTimeoutError):
                self.collect(req)
        self.assertEqual(self.current()["committed_run_id"], req.expected)
        self.assertEqual(read(self.table, run_key(self.day, "REFRESH"))["lease_until"], 0)

    def test_acquisition_collision_rolls_back_lease(self):
        from uuid import uuid4
        rid = str(uuid4())
        marker = {**day_key(self.day, "STAGING#" + rid), "stage_state": "CLEANED"}
        self.table.put_item(Item=marker)
        with patch("idempotency.uuid.uuid4", return_value=rid):
            with self.assertRaises(ClientError):
                self.collect()
        self.assertFalse(read(self.table, run_key(self.day)))
        self.assertEqual(read(self.table, day_key(self.day, marker["SK"])), marker)
        self.assertFalse(self.ce.method_calls)

    def test_refresh_changes_amount_and_preserves_old_amount(self):
        from test_cost_explorer import FakeCostExplorer
        self.collect()
        req = self.request()
        before = self.current()

        def adjusted(**kwargs):
            page = FakeCostExplorer().get_cost_and_usage(**kwargs)
            period = page["ResultsByTime"][0]
            if "GroupBy" in kwargs:
                period["Groups"][0]["Metrics"]["UnblendedCost"]["Amount"] = "17.00"
            else:
                period["Total"]["UnblendedCost"]["Amount"] = "20.00"
            return page

        self.ce.get_cost_and_usage.side_effect = adjusted
        self.collect(req)
        self.assertEqual(self.current()["account_total"], 20)
        self.assertEqual(read(self.table, day_key(self.day, "VERSION#" + req.expected))["account_total"],
                         before["account_total"])
