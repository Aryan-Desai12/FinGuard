import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, ConnectionError as SDKConnectionError, HTTPClientError

from cost_explorer import collect_daily_costs
from forecast import collect_forecast
from idempotency import acquire_run, release_failed_run, run_key
from refresh import Refresh
from persistence import TOLERANCE, persist_snapshot


class CollectionBusy(RuntimeError):
    """Raise so asynchronous delivery can retry an active date."""


def resolve_target_date(event, today):
    if not isinstance(event, dict):
        raise ValueError("Collection event must be an object")
    if "date" not in event:
        return today - timedelta(days=1)

    raw = event["date"]
    try:
        target_date = date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ValueError("Expected date in YYYY-MM-DD format") from None
    if raw != target_date.isoformat():
        raise ValueError("Expected date in YYYY-MM-DD format")

    if target_date >= today:
        raise ValueError("Collection date must be in the past")

    return target_date


def build_preview(client, target_date, today):
    costs = collect_daily_costs(client, target_date)
    forecast = collect_forecast(client, today)

    deltas = costs["reconciliation_delta"]

    reconciliation_passed = all(
        abs(delta) <= TOLERANCE
        for delta in deltas.values()
    )

    return {
        "status": "PREVIEW_COMPLETED",
        "date": costs["date"],
        "currency": costs["currency"],
        "account_total": str(costs["account_total"]),
        "estimated": costs["estimated"],
        "record_counts": {
            dimension: len(records)
            for dimension, records in costs["views"].items()
        },
        "reconciliation": {
            "passed": reconciliation_passed,
            "deltas": {
                dimension: str(delta)
                for dimension, delta in deltas.items()
            },
        },
        "forecast": {
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in forecast.items()
        },
    }


@cache
def clients(region, table_name):
    config = Config(
        retries={"mode": "standard", "total_max_attempts": 3},
        connect_timeout=3,
        read_timeout=10,
    )
    table = boto3.resource("dynamodb", region_name=region, config=config).Table(table_name)
    # The resource client would serialize our typed transaction payloads twice.
    writer = boto3.client("dynamodb", region_name=region, config=config)
    ce = boto3.client("ce", region_name="us-east-1", config=config)
    return table, writer, ce


def log_event(event, day, **fields):
    print(json.dumps({"event": event, "date": day, **fields}))


def committed_owner(table, day):
    run = table.get_item(Key=run_key(day), ConsistentRead=True).get("Item", {})
    if run.get("status") != "COMPLETED" or not run.get("run_id"):
        return None
    summary = table.get_item(
        Key={"PK": f"DAY#{day}", "SK": "SUMMARY"}, ConsistentRead=True
    ).get("Item", {})
    if summary.get("committed_run_id") == run["run_id"]:
        return run["run_id"]
    return None


def publish(table, writer, day, run_id, costs, forecast, refresh=None):
    try:
        return persist_snapshot(writer, table.name, day, run_id, costs, forecast, refresh)
    except (HTTPClientError, SDKConnectionError, ClientError) as error:
        # A lost acknowledgement or a retry after commit can look like failure.
        if isinstance(error, ClientError):
            code = error.response["Error"]["Code"]
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
            if status < 500 and code not in ("TransactionCanceledException", "RequestTimeout"):
                raise
        try:
            if refresh:
                receipt = refresh.completed(table)
                owner = receipt["run_id"] if receipt else None
            else:
                owner = committed_owner(table, day)
        except Exception as check_error:
            log_event("commit_check_failed", day, error=type(check_error).__name__)
            owner = None
        if not owner:
            raise
        if owner != run_id:
            return {"status": "ALREADY_COMPLETED", "date": day, "run_id": owner}
        log_event("commit_confirmed", day, run_id=run_id)
        return {
            "status": "COMPLETED",
            "run_id": run_id,
            "records_written": sum(len(rows) for rows in costs["views"].values()),
        }


def collect_snapshot(table, writer, ce, target_date, today, refresh=None):
    day = target_date.isoformat()
    if refresh:
        if refresh.day != day:
            raise ValueError("Refresh date mismatch")
        duplicate = refresh.check(table)
        if duplicate:
            return {**duplicate, "date": day}
    lease = acquire_run(table, writer, day, refresh=refresh)
    run_id = lease["run_id"]
    if lease["status"] == "ALREADY_COMPLETED":
        return {**lease, "date": day}
    if lease["status"] != "ACQUIRED":
        raise CollectionBusy(f"Collection already running for {day}")

    try:
        costs = collect_daily_costs(ce, target_date)
        forecast = collect_forecast(ce, today)
        counts = {name: len(rows) for name, rows in costs["views"].items()}
        result = publish(table, writer, day, run_id, costs, forecast, refresh)
    except Exception:
        try:
            release_failed_run(table, day, run_id, refresh)
        except Exception as release_error:
            log_event("lease_release_failed", day, error=type(release_error).__name__)
        raise

    return {
        **result,
        "date": day,
        "currency": costs["currency"],
        "estimated": costs["estimated"],
        "record_counts": counts,
        "forecast_status": forecast["status"],
    }


def lambda_handler(event, context):
    today = datetime.now(timezone.utc).date()
    target_date = resolve_target_date(event, today)
    refresh = Refresh.parse(event)
    try:
        table, writer, ce = clients(os.environ["AWS_REGION"], os.environ["COST_TABLE_NAME"])
        result = collect_snapshot(table, writer, ce, target_date, today, refresh)
    except Exception as error:
        log_event("cost_collection_failed", target_date.isoformat(), error=type(error).__name__)
        raise
    print(json.dumps({"event": "cost_collection", **result}))
    return result
