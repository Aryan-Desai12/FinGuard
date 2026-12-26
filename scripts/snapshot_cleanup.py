"""Manual cleanup of one date's registered, never-published attempts."""
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from decimal import Decimal
from uuid import UUID

from boto3.dynamodb.conditions import Key

from idempotency import action, day_key, read, run_key
from persistence import BATCH_SIZE, DIMENSIONS, cost_key


def query(table, day, prefix):
    params = {
        "KeyConditionExpression": Key("PK").eq(f"DAY#{day}") & Key("SK").begins_with(prefix),
        "ConsistentRead": True,
    }
    while True:
        page = table.query(**params)
        yield from page["Items"]
        if not page.get("LastEvaluatedKey"):
            return
        params["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def valid_uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def valid_row(row, day, rid):
    dimension = row.get("dimension")
    if (row.get("record_type") != "COST" or row.get("date") != day
            or row.get("run_id") != rid or not isinstance(dimension, str) or dimension not in DIMENSIONS
            or not isinstance(row.get(dimension), str) or not isinstance(row.get("service"), str)):
        return False
    return row["SK"] == cost_key(rid, dimension, row[dimension], row["service"])


@dataclass(frozen=True)
class Candidate:
    day: str
    rid: str
    kind: str
    state: str
    expiry: int
    current: str | None
    keys: tuple[str, ...]

    def report(self, table_name, retention):
        # Bind approval to the observed version, lifecycle, retention and exact keys.
        payload = json.dumps([table_name, retention, asdict(self)], sort_keys=True)
        return {"run_id": self.rid, "count": len(self.keys), "state": self.state,
                "review": hashlib.sha256(payload.encode()).hexdigest()}


def inspect(table, day, stage, cutoff):
    rid = stage.get("run_id")
    expiry = stage.get("lease_until")
    kind = stage.get("lease_kind")
    state = stage.get("stage_state")
    if (not valid_uuid(rid) or stage.get("SK") != f"STAGING#{rid}"
            or stage.get("date") != day or stage.get("record_type") != "STAGING"
            or state not in ("STAGING", "FENCED") or kind not in ("STATUS", "REFRESH")
            or not isinstance(expiry, (int, Decimal)) or not 0 < expiry <= cutoff
            or int(expiry) != expiry):
        return None
    summary = read(table, day_key(day))
    current = summary.get("committed_run_id")
    if (kind == "REFRESH" and not summary) or (summary and (not valid_uuid(current) or current == rid)):
        return None
    if read(table, day_key(day, "VERSION#" + rid)):
        return None
    for slot in ("STATUS", "REFRESH"):
        lease = read(table, run_key(day, slot))
        if not lease:
            if slot == kind:
                return None
            continue
        if not valid_uuid(lease.get("run_id")):
            return None
        if lease["run_id"] == rid and (
                slot != kind or lease.get("status") != "IN_PROGRESS"
                or lease.get("lease_until") not in (0, expiry)):
            return None
    keys = []
    for row in query(table, day, f"COST#{rid}#"):
        if not valid_row(row, day, rid):
            return None
        keys.append(row["SK"])
    return Candidate(day, rid, kind, state, int(expiry), current, tuple(keys))


def guards(name, candidate, state, target=None):
    """Recheck safety in the same transaction as every mutation."""
    c = candidate
    values = {":id": c.rid, ":kind": c.kind, ":expiry": c.expiry,
              ":state": state, ":type": "STAGING", ":day": c.day}
    if target:
        values[":next"] = target
    actions = [
        action("Update" if target else "ConditionCheck", name, day_key(c.day, "STAGING#" + c.rid),
               "stage_state = :state AND run_id = :id AND lease_kind = :kind AND "
               "lease_until = :expiry AND record_type = :type AND #d = :day",
               values, {"#d": "date"}, "SET stage_state = :next" if target else None),
        action("ConditionCheck", name, day_key(c.day, "VERSION#" + c.rid),
               "attribute_not_exists(PK)"),
        action("ConditionCheck", name, day_key(c.day),
               "committed_run_id = :current AND committed_run_id <> :id"
               if c.current else "attribute_not_exists(PK)",
               {":current": c.current, ":id": c.rid} if c.current else None),
    ]
    for slot in ("STATUS", "REFRESH"):
        if slot == c.kind:
            actions.append(action(
                "ConditionCheck", name, run_key(c.day, slot),
                "run_id <> :id OR (run_id = :id AND #s = :pending AND "
                "(lease_until = :zero OR lease_until = :expiry))",
                {":id": c.rid, ":pending": "IN_PROGRESS", ":zero": 0, ":expiry": c.expiry},
                {"#s": "status"}))
        else:
            actions.append(action("ConditionCheck", name, run_key(c.day, slot),
                                  "attribute_not_exists(PK) OR run_id <> :id", {":id": c.rid}))
    return actions


def purge(table, writer, candidate):
    c = candidate
    name = table.name
    if c.state == "STAGING":
        # This tombstone is permanent. Even a delayed, previously built transaction
        # with an obsolete :now must fail the collector's STAGING check.
        writer.transact_write_items(TransactItems=guards(name, c, "STAGING", "FENCED"))
    for offset in range(0, len(c.keys), BATCH_SIZE):
        actions = guards(name, c, "FENCED")
        for sk in c.keys[offset:offset + BATCH_SIZE]:
            actions.append(action("Delete", name, day_key(c.day, sk),
                                  "run_id = :id AND record_type = :cost AND #d = :day",
                                  {":id": c.rid, ":cost": "COST", ":day": c.day},
                                  {"#d": "date"}))
        writer.transact_write_items(TransactItems=actions)
    if next(query(table, c.day, f"COST#{c.rid}#"), None) is not None:
        raise RuntimeError("Unexpected remaining rows. Repeat dry-run.")
    writer.transact_write_items(TransactItems=guards(name, c, "FENCED", "CLEANED"))


def cleanup(table, day, retention=7, rid=None, *, writer=None, review=None):
    if type(retention) is not int or retention < 1:
        raise ValueError("Retention must be at least one day")
    if rid is not None and not valid_uuid(rid):
        raise ValueError("Invalid run ID")
    if writer is not None and (not rid or not review):
        raise ValueError("Execution requires a run ID and dry-run review digest")
    cutoff = int(time.time()) - retention * 86400
    stages = ([read(table, day_key(day, "STAGING#" + rid))]
              if rid else query(table, day, "STAGING#"))
    reports = []
    for stage in stages:
        candidate = inspect(table, day, stage, cutoff)
        if candidate is None:
            continue
        report = candidate.report(table.name, retention)
        if writer is not None:
            if report["review"] != review:
                raise ValueError("Candidate changed. Repeat dry-run.")
            purge(table, writer, candidate)
        reports.append(report)
    if writer is not None and not reports:
        raise ValueError("No eligible candidate. Repeat dry-run.")
    return reports
