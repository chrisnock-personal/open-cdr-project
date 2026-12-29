#!/usr/bin/env python3
"""Validate every reference example against the CDR schema.

Keeps cdr-examples.json and cdr-schema.yaml from drifting apart (issue #1):
run locally (pip install pyyaml jsonschema) and in CI on every change to
either file. Each record is checked against #/components/schemas/CallRecord,
with the `_scenario` label stripped, and the OpenAPI document's internal
`#/components/schemas/...` references resolved within itself. Format
annotations (date-time, uuid, ...) are checked where jsonschema supports them.

Beyond the schema, each record's timestamps must be in order (interaction
start <= call start <= call end <= interaction end) and durationSeconds must
equal callEndTime minus callStartTime (within half a second).

Exit code 0 when every example validates, 1 with one line per error otherwise.
"""
import datetime
import json
import pathlib
import sys

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "cdr-schema.yaml"
EXAMPLES = ROOT / "cdr-examples.json"
# A stable fake base URI for the OpenAPI document, so its internal
# '#/components/schemas/...' references resolve within itself.
BASE = "https://open-cdr.invalid/cdr-schema.yaml"
TIMESTAMP_FIELDS = ("interactionStartTime", "callStartTime", "callEndTime", "interactionEndTime")
DURATION_TOLERANCE_SECONDS = 0.5


def parse_timestamp(value: object) -> datetime.datetime:
    """Parse an ISO 8601 timestamp; a missing timezone is an error."""
    if not isinstance(value, str):
        raise ValueError("not a string")
    parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("missing timezone")
    return parsed


def timing_errors(rec: dict) -> list[str]:
    """Return timestamp-order and duration problems for one record."""
    errors = []
    parsed = {}
    for field in TIMESTAMP_FIELDS:
        if field in rec:
            try:
                parsed[field] = parse_timestamp(rec[field])
            except ValueError as exc:
                errors.append(f"{field}: {exc}")

    def ordered(earlier: str, later: str, message: str) -> None:
        if earlier in parsed and later in parsed and parsed[earlier] > parsed[later]:
            errors.append(message)

    ordered("interactionStartTime", "callStartTime",
            "callStartTime is before interactionStartTime")
    ordered("callStartTime", "callEndTime",
            "callEndTime is before callStartTime")
    ordered("callEndTime", "interactionEndTime",
            "interactionEndTime is before callEndTime")

    duration = rec.get("durationSeconds")
    if (
        "callStartTime" in parsed
        and "callEndTime" in parsed
        and isinstance(duration, (int, float))
        and not isinstance(duration, bool)
    ):
        span = (parsed["callEndTime"] - parsed["callStartTime"]).total_seconds()
        if abs(duration - span) > DURATION_TOLERANCE_SECONDS:
            errors.append(
                f"durationSeconds {duration} does not match callEndTime minus "
                f"callStartTime ({span:g})"
            )
    return errors


def main() -> int:
    doc = yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))
    registry = Registry().with_resource(
        BASE, Resource.from_contents(doc, default_specification=DRAFT202012)
    )
    validator = Draft202012Validator(
        {"$ref": f"{BASE}#/components/schemas/CallRecord"},
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )

    data = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    records = data["examples"]
    failures = 0
    for rec in records:
        label = rec.get("_scenario", "<unnamed example>")
        body = {k: v for k, v in rec.items() if k != "_scenario"}
        for err in sorted(validator.iter_errors(body), key=lambda e: list(e.absolute_path)):
            failures += 1
            path = "/".join(str(p) for p in err.absolute_path) or "<root>"
            print(f"{label}: {path}: {err.message}")
        for message in timing_errors(body):
            failures += 1
            print(f"{label}: timing: {message}")
    if failures:
        print(f"\n{failures} error(s) across {len(records)} example records")
        return 1
    print(f"OK: all {len(records)} example records validate against CallRecord")
    return 0


if __name__ == "__main__":
    sys.exit(main())
