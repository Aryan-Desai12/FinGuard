import time
import uuid

from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError


LEASE_DURATION_SECONDS = 240
serializer = TypeSerializer()


def serialize_item(item):
    return {key: serializer.serialize(value) for key, value in item.items()}


def run_key(day, kind="STATUS"):
    return {"PK": f"RUN#{day}", "SK": kind}


def day_key(day, kind="SUMMARY"):
    return {"PK": f"DAY#{day}", "SK": kind}


def read(table, key):
    return table.get_item(Key=key, ConsistentRead=True).get("Item", {})


def action(operation, name, item, condition, values=None, names=None, update=None):
    """Build a low-level DynamoDB transaction action with a mandatory guard."""
    body = {
        "TableName": name,
        "Item" if operation == "Put" else "Key": serialize_item(item),
        "ConditionExpression": condition,
    }
    if values:
        body["ExpressionAttributeValues"] = serialize_item(values)
    if names:
        body["ExpressionAttributeNames"] = names
    if update:
        body["UpdateExpression"] = update
    return {operation: body}


def acquire_run(table, writer, collection_date, now=None, refresh=None):
    now = int(time.time()) if now is None else now
    run_id = str(uuid.uuid4())
    kind = "REFRESH" if refresh else "STATUS"
    key = run_key(collection_date, kind)
    lease = {
        **key, "collection_date": collection_date, "run_id": run_id,
        "status": "IN_PROGRESS", "started_at": now,
        "lease_until": now + LEASE_DURATION_SECONDS,
    }
    stage = {
        **day_key(collection_date, f"STAGING#{run_id}"),
        "record_type": "STAGING", "date": collection_date, "run_id": run_id,
        "lease_kind": kind, "lease_until": lease["lease_until"],
        "stage_state": "STAGING",
    }
    guard = "attribute_not_exists(PK) OR (#status = :in_progress AND lease_until <= :now)"
    values = {":in_progress": "IN_PROGRESS", ":now": now}
    if refresh:
        guard += " OR #status = :completed"
        values[":completed"] = "COMPLETED"
    actions = [
        action("Put", table.name, lease, guard, values, {"#status": "status"}),
        action("Put", table.name, stage, "attribute_not_exists(PK)"),
    ]
    if refresh:
        actions.extend(refresh.acquisition(table.name, run_id, now))
    else:
        actions.append(action("ConditionCheck", table.name, day_key(collection_date),
                              "attribute_not_exists(PK)"))
    try:
        writer.transact_write_items(TransactItems=actions)
    except ClientError as error:
        if error.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        reasons = error.response.get("CancellationReasons", [])
        if any(r.get("Code") not in (None, "None", "ConditionalCheckFailed", "TransactionConflict")
               for r in reasons):
            raise
        if refresh:
            duplicate = refresh.check(table)
            if duplicate:
                return duplicate
        existing = read(table, key)
        if not refresh and existing.get("status") == "COMPLETED":
            return {"status": "ALREADY_COMPLETED", "run_id": existing["run_id"]}
        if existing.get("status") == "IN_PROGRESS" and existing["lease_until"] > now:
            return {"status": "BUSY", "run_id": existing["run_id"]}
        raise
    return {"status": "ACQUIRED", "run_id": run_id, "lease_until": lease["lease_until"]}


def release_failed_run(table, collection_date, run_id, refresh=None):
    try:
        table.update_item(
            Key=run_key(collection_date, "REFRESH" if refresh else "STATUS"),
            UpdateExpression="SET lease_until = :expired",
            ConditionExpression="#status = :in_progress AND run_id = :run_id",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":expired": 0, ":in_progress": "IN_PROGRESS", ":run_id": run_id,
            },
        )
        return True
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return False
