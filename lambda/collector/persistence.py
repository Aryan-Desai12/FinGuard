import hashlib
import json
import time

from decimal import Decimal

from boto3.dynamodb.types import TypeSerializer

from idempotency import run_key


BATCH_SIZE = 25

DIMENSIONS = {
    "team": "TEAM",
    "owner": "OWNER",
    "environment": "ENV",
}

TOLERANCE = Decimal("0.01")

serializer = TypeSerializer()


def serialize_item(item):
    return {
        key: serializer.serialize(value)
        for key, value in item.items()
    }


def build_cost_items(collection_date, run_id, costs):
    if costs["date"] != collection_date:
        raise ValueError("Collection date mismatch")

    if costs["currency"] != "USD":
        raise ValueError("Unsupported currency")

    if costs["views"].keys() != DIMENSIONS.keys():
        raise ValueError("Unexpected cost dimensions")

    deltas = {}
    items = []
    seen_keys = set()

    for dimension, prefix in DIMENSIONS.items():

        records = costs["views"][dimension]

        total = sum(
            (record["amount"] for record in records),
            Decimal("0"),
        )

        deltas[dimension] = total - costs["account_total"]
        if abs(deltas[dimension]) > TOLERANCE:
            raise ValueError(
                f"Reconciliation failed for {dimension}"
            )

        for record in records:
            value = record[dimension]
            service = record["service"]

            identity = json.dumps(
                [dimension, value, service],
                ensure_ascii=False,
                separators=(",", ":"),
            )

            digest = hashlib.sha256(
                identity.encode("utf-8")
            ).hexdigest()

            sort_key = f"COST#{run_id}#{prefix}#{digest}"

            if sort_key in seen_keys:
                raise ValueError("Duplicate cost record")

            seen_keys.add(sort_key)

            item = {
                "PK": f"DAY#{collection_date}",
                "SK": sort_key,
                "record_type": "COST",
                "date": collection_date,
                "run_id": run_id,
                "dimension": dimension,
                dimension: value,
                "service": service,
                "amount": record["amount"],
                "currency": costs["currency"],
                "estimated": costs["estimated"],
            }

            items.append(item)

    if deltas != costs["reconciliation_delta"]:
        raise ValueError("Inconsistent reconciliation metadata")

    return items


def lease_condition(run_id):
    return {
        "ConditionExpression": (
            "#status = :in_progress AND "
            "run_id = :run_id AND "
            "lease_until > :now"
        ),
        "ExpressionAttributeNames": {
            "#status": "status",
        },
        "ExpressionAttributeValues": serialize_item({
            ":in_progress": "IN_PROGRESS",
            ":run_id": run_id,
            ":now": int(time.time()),
        }),
    }


def write_cost_batches(
    client,
    table_name,
    collection_date,
    run_id,
    items,
):
    for offset in range(0, len(items), BATCH_SIZE):

        batch = items[offset:offset + BATCH_SIZE]

        actions = [
            {
                "ConditionCheck": {
                    "TableName": table_name,
                    "Key": serialize_item(
                        run_key(collection_date)
                    ),
                    **lease_condition(run_id),
                }
            }
        ]

        for item in batch:
            actions.append({
                "Put": {
                    "TableName": table_name,
                    "Item": serialize_item(item),
                }
            })

        client.transact_write_items(
            TransactItems=actions
        )


def commit_snapshot(
    client,
    table_name,
    collection_date,
    run_id,
    costs,
    forecast,
):
    summary = {
        "PK": f"DAY#{collection_date}",
        "SK": "SUMMARY",
        "record_type": "SUMMARY",
        "date": collection_date,
        "committed_run_id": run_id,
        "account_total": costs["account_total"],
        "currency": costs["currency"],
        "estimated": costs["estimated"],
        "record_counts": {
            dimension: len(records)
            for dimension, records in costs["views"].items()
        },
        "reconciliation_delta": costs["reconciliation_delta"],
        "forecast": forecast,
        "committed_at": int(time.time()),
    }

    condition = lease_condition(run_id)

    condition["ExpressionAttributeValues"].update(
        serialize_item({
            ":completed": "COMPLETED",
            ":completed_at": int(time.time()),
        })
    )

    client.transact_write_items(
        TransactItems=[
            {
                "Put": {
                    "TableName": table_name,
                    "Item": serialize_item(summary),
                }
            },
            {
                "Update": {
                    "TableName": table_name,
                    "Key": serialize_item(
                        run_key(collection_date)
                    ),
                    "UpdateExpression": (
                        "SET #status = :completed, "
                        "completed_at = :completed_at "
                        "REMOVE lease_until"
                    ),
                    **condition,
                }
            },
        ]
    )


def persist_snapshot(
    client,
    table_name,
    collection_date,
    run_id,
    costs,
    forecast,
):
    items = build_cost_items(
        collection_date,
        run_id,
        costs,
    )

    write_cost_batches(
        client,
        table_name,
        collection_date,
        run_id,
        items,
    )

    commit_snapshot(
        client,
        table_name,
        collection_date,
        run_id,
        costs,
        forecast,
    )

    return {
        "status": "COMPLETED",
        "run_id": run_id,
        "records_written": len(items),
    }
