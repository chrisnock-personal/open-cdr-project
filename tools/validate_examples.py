#!/usr/bin/env python3
"""Validate every reference example against the CDR schema.

Keeps cdr-examples.json and cdr-schema.yaml from drifting apart (issue #1):
run locally (pip install pyyaml jsonschema) and in CI on every change to
either file. Each record is checked against #/components/schemas/CallRecord,
with the `_scenario` label stripped, and the OpenAPI document's internal
`#/components/schemas/...` references resolved within itself. Format
annotations (date-time, uuid, ...) are checked where jsonschema supports them.

Exit code 0 when every example validates, 1 with one line per error otherwise.
"""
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
    if failures:
        print(f"\n{failures} error(s) across {len(records)} example records")
        return 1
    print(f"OK: all {len(records)} example records validate against CallRecord")
    return 0


if __name__ == "__main__":
    sys.exit(main())
