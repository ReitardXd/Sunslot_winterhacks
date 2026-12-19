"""Plan versions: DynamoDB when SUNSLOT_TABLE is set (Lambda), in-memory otherwise (local/tests).
Table: pk = "PLAN#<date>", sk = "v000001"... (access pattern: latest version / history per date).

Each version also records the households it was solved for and the version it was derived from
(parent), so a reschedule can rebuild the same problem and the history forms a real lineage."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    kind = "memory"

    def __init__(self) -> None:
        self._d: dict[str, list[dict]] = {}

    def latest(self, day: str):
        items = self._d.get(day)
        if not items:
            return None
        it = items[-1]
        return it["version"], it["assignments"]

    def get(self, day: str, version: int) -> dict | None:
        items = self._d.get(day, [])
        return dict(items[version - 1]) if 1 <= version <= len(items) else None

    def save(self, day: str, assignments: dict, note: str = "", households: list | None = None, parent: int | None = None) -> int:
        items = self._d.setdefault(day, [])
        v = len(items) + 1
        items.append(
            {"version": v, "created": _now(), "note": note, "assignments": assignments, "households": households, "parent": parent}
        )
        return v

    def history(self, day: str, limit: int = 10) -> list[dict]:
        rows = [
            {
                "version": i["version"],
                "created": i["created"],
                "note": i["note"],
                "assigned": len(i["assignments"]),
                "parent": i["parent"],
            }
            for i in reversed(self._d.get(day, []))
        ]
        return rows[:limit]


class DynamoStore:
    kind = "dynamodb"

    def __init__(self, table_name: str) -> None:
        import boto3

        self._t = boto3.resource("dynamodb").Table(table_name)

    @staticmethod
    def _pk(day: str) -> str:
        return f"PLAN#{day}"

    def _query(self, day: str, limit: int) -> list[dict]:
        from boto3.dynamodb.conditions import Key

        r = self._t.query(KeyConditionExpression=Key("pk").eq(self._pk(day)), ScanIndexForward=False, Limit=limit)
        return r["Items"]

    def latest(self, day: str):
        items = self._query(day, 1)
        if not items:
            return None
        it = items[0]
        return int(it["version"]), json.loads(it["assignments"])

    def get(self, day: str, version: int) -> dict | None:
        it = self._t.get_item(Key={"pk": self._pk(day), "sk": f"v{version:06d}"}).get("Item")
        if not it:
            return None
        hh = it.get("households")
        return {
            "version": int(it["version"]),
            "created": it["created"],
            "note": it.get("note", ""),
            "assignments": json.loads(it["assignments"]),
            "households": json.loads(hh) if hh else None,  # older items have none
            "parent": int(it["parent"]) if it.get("parent") is not None else None,
        }

    def save(self, day: str, assignments: dict, note: str = "", households: list | None = None, parent: int | None = None) -> int:
        from botocore.exceptions import ClientError

        for _ in range(3):
            items = self._query(day, 1)
            v = (int(items[0]["version"]) if items else 0) + 1
            try:
                self._t.put_item(
                    Item={
                        "pk": self._pk(day),
                        "sk": f"v{v:06d}",
                        "version": v,
                        "created": _now(),
                        "note": note,
                        "assignments": json.dumps(assignments),
                        **({"households": json.dumps(households)} if households is not None else {}),
                        **({"parent": parent} if parent is not None else {}),
                    },
                    ConditionExpression="attribute_not_exists(sk)",
                )
                return v
            except ClientError as e:
                if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
        raise RuntimeError("could not save plan version")

    def history(self, day: str, limit: int = 10) -> list[dict]:
        return [
            {
                "version": int(i["version"]),
                "created": i["created"],
                "note": i.get("note", ""),
                "assigned": len(json.loads(i["assignments"])),
                "parent": int(i["parent"]) if i.get("parent") is not None else None,
            }
            for i in self._query(day, limit)
        ]


def make_store():
    table = os.environ.get("SUNSLOT_TABLE")
    if table:
        try:
            return DynamoStore(table)
        except Exception as e:  # never let persistence stop the API from starting
            print(f"DynamoDB store unavailable ({e}); using in-memory store")
    return MemoryStore()
