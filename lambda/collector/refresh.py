from dataclasses import dataclass
from uuid import UUID

from idempotency import action, day_key, read, run_key


class RefreshConflict(ValueError):
    """The request cannot replace the current snapshot."""


@dataclass
class Refresh:
    day: str
    expected: str
    request_id: str
    previous: dict | None = None
    started_at: int | None = None

    @classmethod
    def parse(cls, event):
        fields = {"date", "refresh", "expected_run_id", "refresh_request_id"}
        if event.get("refresh", False) is False:
            if "expected_run_id" in event or "refresh_request_id" in event:
                raise ValueError("Refresh identifiers require refresh=true")
            return None
        if event["refresh"] is not True or set(event) != fields:
            raise ValueError("Refresh requires explicit date and both identifiers")
        for field in ("expected_run_id", "refresh_request_id"):
            value = event[field]
            if not isinstance(value, str) or str(UUID(value)) != value:
                raise ValueError("Expected canonical UUID")
        return cls(event["date"], event["expected_run_id"], event["refresh_request_id"])

    @property
    def key(self):
        return run_key(self.day, f"REQUEST#{self.request_id}")

    def completed(self, table):
        receipt = read(table, self.key)
        if not receipt:
            return None
        if receipt.get("expected_run_id") != self.expected:
            raise RefreshConflict("Request ID already bound to another version")
        if receipt["status"] == "IN_PROGRESS":
            return None
        owner = receipt["run_id"]
        version = read(table, day_key(self.day, f"VERSION#{owner}"))
        if (receipt["status"] != "COMPLETED" or version.get("committed_run_id") != owner
                or version.get("refresh_request_id") != self.request_id
                or version.get("previous_run_id") != self.expected):
            raise RefreshConflict("Incomplete refresh evidence")
        return {"status": "ALREADY_COMPLETED", "run_id": owner}

    def check(self, table):
        # Read the receipt last so a concurrent publication can resolve as a replay.
        self.previous = read(table, day_key(self.day))
        duplicate = self.completed(table)
        if duplicate:
            return duplicate
        if self.previous.get("committed_run_id") != self.expected:
            raise RefreshConflict("Missing snapshot or stale expected version")
        return None

    def acquisition(self, name, run_id, now):
        self.started_at = now
        receipt = {**self.key, "expected_run_id": self.expected,
                   "status": "IN_PROGRESS", "run_id": run_id}
        return [
            action("ConditionCheck", name, day_key(self.day),
                   "committed_run_id = :old", {":old": self.expected}),
            action("ConditionCheck", name, run_key(self.day),
                   "#s = :done AND run_id = :old",
                   {":done": "COMPLETED", ":old": self.expected}, {"#s": "status"}),
            action("Put", name, receipt,
                   "attribute_not_exists(PK) OR (#s = :pending AND expected_run_id = :old)",
                   {":pending": "IN_PROGRESS", ":old": self.expected}, {"#s": "status"}),
        ]

    def publication(self, name, run_id, timestamp):
        status = {**run_key(self.day), "run_id": run_id, "collection_date": self.day,
                  "status": "COMPLETED", "started_at": self.started_at, "completed_at": timestamp}
        actions = [
            action("Put", name, status, "#s = :done AND run_id = :old",
                   {":done": "COMPLETED", ":old": self.expected}, {"#s": "status"}),
            action("Update", name, self.key,
                   "#s = :pending AND run_id = :id AND expected_run_id = :old",
                   {":pending": "IN_PROGRESS", ":id": run_id, ":old": self.expected,
                    ":done": "COMPLETED"}, {"#s": "status"}, "SET #s = :done"),
        ]
        # The deployed pre-versioning summary has no immutable copy yet.
        previous_key = day_key(self.day, f"VERSION#{self.expected}")
        if self.previous.get("versioned"):
            actions.append(action("ConditionCheck", name, previous_key,
                                  "committed_run_id = :old", {":old": self.expected}))
        else:
            archive = {**self.previous, **previous_key, "record_type": "VERSION"}
            actions.append(action("Put", name, archive, "attribute_not_exists(PK)"))
        return actions
