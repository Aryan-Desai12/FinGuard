import hashlib
import json
import time

from decimal import Decimal

from idempotency import action, day_key, run_key, serialize_item


BATCH_SIZE = 25

DIMENSIONS = {
    "team": "TEAM",
    "owner": "OWNER",
    "environment": "ENV",
}

TOLERANCE = Decimal("0.01")


def cost_key(run_id, dimension, value, service):
    identity = json.dumps([dimension, value, service], ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"COST#{run_id}#{DIMENSIONS[dimension]}#{digest}"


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

    for dimension in DIMENSIONS:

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

            sort_key = cost_key(run_id, dimension, value, service)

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


def stage_guard(table_name, day, run_id, commit=False):
    values = {":pending": "STAGING", ":id": run_id}
    if commit:
        values[":done"] = "COMMITTED"
    return action(
        "Update" if commit else "ConditionCheck", table_name,
        day_key(day, f"STAGING#{run_id}"),
        "stage_state = :pending AND run_id = :id", values,
        update="SET stage_state = :done" if commit else None,
    )


def write_cost_batches(
    client,
    table_name,
    collection_date,
    run_id,
    items,
    refresh=None,
):
    for offset in range(0, len(items), BATCH_SIZE):

        batch = items[offset:offset + BATCH_SIZE]

        actions = [
            {
                "ConditionCheck": {
                    "TableName": table_name,
                    "Key": serialize_item(
                        run_key(collection_date, "REFRESH" if refresh else "STATUS")
                    ),
                    **lease_condition(run_id),
                }
            }
        ]

        actions.append(stage_guard(table_name, collection_date, run_id))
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
    refresh=None,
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
            ":completed_at": summary["committed_at"],
        })
    )

    summary["versioned"] = True
    if refresh:
        summary["refresh_request_id"] = refresh.request_id
        summary["previous_run_id"] = refresh.expected
    version = {**summary, "SK": f"VERSION#{run_id}", "record_type": "VERSION"}
    actions = [
        action("Put", table_name, summary,
               "committed_run_id = :old" if refresh else "attribute_not_exists(PK)",
               {":old": refresh.expected} if refresh else None),
        {"Update": {
            "TableName": table_name,
            "Key": serialize_item(run_key(collection_date, "REFRESH" if refresh else "STATUS")),
            "UpdateExpression": (
                "SET #status = :completed, completed_at = :completed_at REMOVE lease_until"
            ),
            **condition,
        }},
        action("Put", table_name, version, "attribute_not_exists(PK)"),
        stage_guard(table_name, collection_date, run_id, commit=True),
    ]
    if refresh:
        actions.extend(refresh.publication(table_name, run_id, summary["committed_at"]))
    client.transact_write_items(TransactItems=actions)


def persist_snapshot(
    client,
    table_name,
    collection_date,
    run_id,
    costs,
    forecast,
    refresh=None,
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
        refresh,
    )

    commit_snapshot(
        client,
        table_name,
        collection_date,
        run_id,
        costs,
        forecast,
        refresh,
    )

    return {
        "status": "COMPLETED",
        "run_id": run_id,
        "records_written": len(items),
    }
