import time
import uuid


LEASE_DURATION_SECONDS = 240


def run_key(collection_date):
    return {
        "PK": f"RUN#{collection_date}",
        "SK": "STATUS",
    }


def acquire_run(table, collection_date, now=None):
    now = int(time.time()) if now is None else now

    run_id = str(uuid.uuid4())

    key = run_key(collection_date)

    item = {
        **key,
        "collection_date": collection_date,
        "run_id": run_id,
        "status": "IN_PROGRESS",
        "started_at": now,
        "lease_until": now + LEASE_DURATION_SECONDS,
    }

    try:
        table.put_item(
            Item=item,
            ConditionExpression=(
                "attribute_not_exists(#pk) OR "
                "(#status = :in_progress AND "
                "lease_until <= :now)"
            ),
            ExpressionAttributeNames={
                "#pk": "PK",
                "#status": "status",
            },
            ExpressionAttributeValues={
                ":in_progress": "IN_PROGRESS",
                ":now": now,
            },
        )

        return {
            "status": "ACQUIRED",
            "run_id": run_id,
            "lease_until": item["lease_until"],
        }

    except table.meta.client.exceptions.ConditionalCheckFailedException:
        response = table.get_item(
            Key=key,
            ConsistentRead=True,
        )

        existing = response.get("Item", {})

        if existing.get("status") == "COMPLETED":
            return {
                "status": "ALREADY_COMPLETED",
                "run_id": existing.get("run_id"),
            }

        return {
            "status": "BUSY",
            "run_id": existing.get("run_id"),
        }


def release_failed_run(table, collection_date, run_id):
    try:
        table.update_item(
            Key=run_key(collection_date),
            UpdateExpression="SET lease_until = :expired",
            ConditionExpression=(
                "#status = :in_progress AND "
                "run_id = :run_id"
            ),
            ExpressionAttributeNames={
                "#status": "status",
            },
            ExpressionAttributeValues={
                ":expired": 0,
                ":in_progress": "IN_PROGRESS",
                ":run_id": run_id,
            },
        )

        return True

    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return False