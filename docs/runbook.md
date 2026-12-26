# Collector maintenance

## Versioned refresh (2.4.4, local only)

Deploy through the reviewed PR and merged-plan workflow before using these features. Obtain separate authorization for live calls. Verify the workload account against trusted configuration and read the daily SUMMARY consistently. Use its committed_run_id and a fresh UUID for a new request. Synthetic example:

```json
{
  "date": "2026-12-17",
  "refresh": true,
  "expected_run_id": "11111111-1111-4111-8111-111111111111",
  "refresh_request_id": "22222222-2222-4222-8222-222222222222"
}
```

Keep this exact payload for retries. IDs are scoped to the collection date. For BUSY wait for completion or lease expiry. For a stale version, read the current summary and review whether a new refresh is appropriate. Never silently replace the expected ID. A duplicate returns ALREADY_COMPLETED with the original result ID even after further refreshes. Read SUMMARY for the current version. Normal date-only collection still skips completed dates.

After a timeout check the request receipt and matching immutable VERSION using consistent reads. A failed attempt can incur CE charges again on retry. Leave old snapshots intact. Check grouped counts, all three deltas and current UTC forecast metadata without logging amounts.

## Offline tests

Run the normal collector unittest suite in the local venv. For the additional in-memory transaction tests install `tests/requirements.txt` into a separate test environment and run from the repository root:

```bash
PYTHONPATH=lambda/collector:scripts python -m unittest discover -s tests -v
```

Moto is test-only. These checks do not prove live IAM permissions or AWS transaction behavior.

## Abandoned staging cleanup (2.4.5, local only)

This utility runs outside Lambda. It has no schedule. The default retention is seven full days after the originally registered lease expiry, even if the lease was released early. Set `--retention-days` to a reviewed positive integer for a different interval. No registered marker means the run is excluded. Use a correctly synchronized UTC clock.

1. Obtain authorization before live access. Use a local virtual environment with `python -m pip install -r scripts/requirements.txt` for the browser-based login provider. Use the finops profile and set EXPECTED_ACCOUNT_ID from independent trusted workload configuration. The CLI checks STS before accessing the Sydney dev table.
2. Review one past date with a consistent read. The first example is a dry run even without the flag.

```bash
python scripts/cleanup_snapshots.py --date "$DAY" --dry-run
```

3. Inspect each eligible run ID, lifecycle state, count and review digest privately. Check abandonment against operational history. Obtain explicit approval for the exact date, run, retention and count before deletion. The digest detects scope changes and conveys no authorization.
4. Only after approval, supply the same retention, one run and the matching digest. This operation permanently prevents further writes by that execution. It deletes only eligible staging cost rows.

```bash
python scripts/cleanup_snapshots.py --date "$DAY" --run-id "$RUN_ID" --execute --review "$REVIEW"
```

5. Verify the run prefix is empty, the marker is CLEANED and current and historical versions are intact. On interruption, inspect before retrying. A FENCED run remains blocked. Repeat the dry run to review the remaining keys and obtain renewed approval. Never remove or reset a permanent marker. No TTL or automated garbage collection is configured.

This maintenance path requires operator access to the table for GetItem and Query, plus UpdateItem, ConditionCheckItem and DeleteItem for approved execution. No role changes are bundled. Dry runs consume read capacity. The tool queries one date with pagination and holds each candidate's keys in memory for review. It never scans the table or prints financial amounts.
