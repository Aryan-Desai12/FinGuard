import json

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from cost_explorer import collect_daily_costs
from forecast import collect_forecast


RECONCILIATION_TOLERANCE = Decimal("0.01")


def resolve_target_date(event, today):
    if "date" not in event:
        return today - timedelta(days=1)

    target_date = date.fromisoformat(event["date"])

    if target_date >= today:
        raise ValueError("Collection date must be in the past")

    return target_date


def build_preview(client, target_date, today):
    costs = collect_daily_costs(client, target_date)
    forecast = collect_forecast(client, today)

    deltas = costs["reconciliation_delta"]

    reconciliation_passed = all(
        abs(delta) <= RECONCILIATION_TOLERANCE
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


def lambda_handler(event, context):
    import boto3
    from botocore.config import Config

    today = datetime.now(timezone.utc).date()

    target_date = resolve_target_date(event, today)

    client = boto3.client(
        "ce",
        region_name="us-east-1",
        config=Config(
            retries={
                "mode": "standard",
                "total_max_attempts": 3,
            },
            connect_timeout=3,
            read_timeout=10,
        ),
    )

    result = build_preview(client, target_date, today)

    print(json.dumps({
        "event": "cost_collection_preview",
        "date": result["date"],
        "status": result["status"],
        "record_counts": result["record_counts"],
        "reconciliation_passed": result["reconciliation"]["passed"],
        "forecast_status": result["forecast"]["status"],
    }))

    return result