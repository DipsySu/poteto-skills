#!/usr/bin/env python3
"""Score the marked GOALS.md table against a single snapshot. Never execute measurement text."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys


def number(text, where):
    try:
        value = Decimal(text)
        if value.is_finite():
            return value
    except InvalidOperation:
        pass
    raise ValueError(f"{where}: expected a finite number, got {text!r}")


def clean(cell):
    """Trim a cell and read a full-width question mark as '?'."""
    cell = cell.strip()
    return "?" if cell == "\uff1f" else cell


def parse_target(target, key):
    """Compare the operator and exact value while preserving the original cell in reports."""
    if target == "?":
        return None
    if target[:2] not in {"<=", ">="}:
        raise ValueError(f"{key}: write the target as ?, <=N or >=N, got {target!r}")
    return target[:2], number(target[2:], f"{key} Target")


def goals(path):
    return parse_goals(path.read_text(encoding="utf-8"))


def parse_goals(text):
    start, end = "<!-- goals -->", "<!-- /goals -->"
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
        raise ValueError("put one table between <!-- goals --> and <!-- /goals -->")
    table = []
    for line in text.split(start)[1].split(end)[0].strip().splitlines():
        cells = [clean(part).replace("\\|", "|") for part in re.split(r"(?<!\\)\|", line.strip())]
        if len(cells) != 10 or cells[0] or cells[-1] or not all(cells[1:-1]):
            raise ValueError(f"expected eight nonempty pipe-delimited cells (write a literal pipe as \\|): {line}")
        table.append(cells[1:-1])
    if (len(table) < 3 or table[0] != "ID Role Parent Metric Unit Baseline Target Measure".split()
            or not all(re.fullmatch(r":?-{3,}:?", v) for v in table[1])):
        raise ValueError("use the header and separator from references/GOALS.md with at least one row")
    result = {}
    for key, role, parent, metric, unit, baseline, target, measure in table[2:]:
        if key in result or key == "-":
            raise ValueError(f"give every metric a unique ID: {key}")
        if role not in {"outcome", "driver", "guardrail"}:
            raise ValueError(f"{key}: use outcome, driver or guardrail")
        if baseline != "?":
            number(baseline, f"{key} Baseline")
        parse_target(target, key)
        result[key] = dict(role=role, parent=parent, metric=metric, unit=unit,
                           baseline=baseline, target=target, measure=measure)
    for key, row in result.items():
        parent = row["parent"]
        if row["role"] == "outcome":
            if parent != "-":
                raise ValueError(f"{key}: use - for the parent of a project outcome")
        elif result.get(parent, {}).get("role") != "outcome":
            raise ValueError(f"{key}: link {parent} directly to an existing outcome")
    return result


def group_by_outcome(contract):
    groups = {
        key: dict(status=row["status"], missed_drivers=[], unknown_drivers=[],
                  has_guardrail=False, breaches=[], unknown_guardrails=[])
        for key, row in contract.items() if row["role"] == "outcome"
    }
    for key, row in contract.items():
        if row["role"] == "outcome":
            continue
        group = groups[row["parent"]]
        if row["role"] == "guardrail":
            group["has_guardrail"] = True
            if row["status"] == "missed":
                group["breaches"].append(key)
            elif row["status"] == "unknown":
                group["unknown_guardrails"].append(key)
        elif row["status"] == "missed":
            group["missed_drivers"].append(key)
        elif row["status"] == "unknown":
            group["unknown_drivers"].append(key)
    return groups


def evaluate(contract, path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != ["id", "value", "unit"]:
            raise ValueError("expected header id,value,unit")
        for row in reader:
            if not row:
                continue
            if len(row) != 3:
                raise ValueError(f"line {reader.line_num}: expected three columns")
            key, value, unit = (clean(cell) for cell in row)
            if key not in contract or "value" in contract[key]:
                raise ValueError(f"unknown or duplicate metric: {key}")
            if unit != contract[key]["unit"]:
                raise ValueError(f"{key}: expected unit {contract[key]['unit']}, got {unit}")
            if value != "?":
                number(value, f"observations line {reader.line_num} ({key})")
            contract[key]["value"] = value
    missing = dict(baseline=[], target=[], measure=[], observation=[])
    for key, row in contract.items():
        actual, target = row.setdefault("value", "?"), row["target"]
        row["missing"] = [field for field in ("baseline", "target", "measure") if row[field] == "?"]
        if actual == "?":
            row["missing"].append("observation")
        for field in row["missing"]:
            missing[field].append(key)
        row["status"] = "unknown"
        if "?" not in (actual, target):
            operator, limit = parse_target(target, key)
            observed = number(actual, key)
            passed = observed <= limit if operator == "<=" else observed >= limit
            if not passed:
                row["status"] = "missed"
            elif not row["missing"]:
                row["status"] = "met"
    breaches = [k for k, r in contract.items() if r["role"] == "guardrail" and r["status"] == "missed"]
    unknown = [k for k, r in contract.items() if r["status"] == "unknown"]
    missed = [k for k, r in contract.items() if r["status"] == "missed"]
    status = "guardrail_breach" if breaches else "missed" if missed else "incomplete" if unknown else "met"
    return dict(status=status, breaches=breaches, missed=missed, unknown=unknown,
                missing=missing, by_outcome=group_by_outcome(contract), metrics=contract)


def emit(report, **options):
    text = json.dumps(report, ensure_ascii=False, indent=2, **options)
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(report, indent=2, **options)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Target is '?', '<=N' or '>=N' with a bare number; the unit belongs in the Unit column. Write a "
        "literal pipe inside a cell as '\\|'. Outcomes take '-' as Parent; drivers and guardrails take the "
        "ID of an outcome. "
        "Use '?' for unmeasured values. Missing observations stay unknown. "
        "Baseline is recorded for context and never compared: with target '?' a metric stays unknown "
        "whether its value improved or regressed. For a no-regression rule, put the accepted baseline "
        "plus any tolerance after <=, or minus it after >=. "
        "Exit 0 when every declared target is met, 1 for a miss or incomplete evidence, 2 for malformed input."))
    parser.add_argument("goals", type=Path, help="Markdown with one marked table as in references/GOALS.md")
    parser.add_argument("observations", type=Path, help="CSV with id,value,unit in matching units")
    args = parser.parse_args()
    try:
        result = evaluate(goals(args.goals), args.observations)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    emit(result)
    return int(result["status"] != "met")


if __name__ == "__main__":
    sys.exit(main())
