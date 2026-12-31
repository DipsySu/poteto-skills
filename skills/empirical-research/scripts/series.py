#!/usr/bin/env python3
"""Describe repeated latency sequences, keeping every run and its per-event upper limits."""
import argparse
from bisect import bisect_right
import csv
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
from statistics import median
import sys


def duration(value):
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = Decimal("NaN")
    if not number.is_finite() or number < 0 or not math.isfinite(float(number)) or (number and not float(number)):
        raise ValueError(f"expected a finite nonnegative duration, got {value!r}")
    return number


def read_runs(args):
    columns = ["run", "ordinal", args.value, args.limit]
    runs = {}
    with args.csv.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if (len(set(columns)) != 4 or not set(columns) <= set(header)
                or len(set(header)) != len(header) or "" in header):
            raise ValueError(f"use distinct column names including {', '.join(columns)}")
        indexes = [header.index(name) for name in columns]
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"line {reader.line_num}: wrong column count")
            run, ordinal, value, limit = (row[i].strip() for i in indexes)
            if not run or not ordinal.isdecimal() or int(ordinal) < 1:
                raise ValueError(f"line {reader.line_num}: expected a run ID and a positive integer ordinal")
            events = runs.setdefault(run, {})
            key = int(ordinal)
            if key in events:
                raise ValueError(f"run {run}: duplicate ordinal {ordinal}")
            try:
                events[key] = duration(value), duration(limit)
            except ValueError as error:
                raise ValueError(f"line {reader.line_num}: {error}") from None
    if len(runs) < 2:
        raise ValueError("supply at least two runs")
    if args.runs is not None and args.runs != len(runs):
        raise ValueError(f"expected {args.runs} runs, observed {len(runs)}")
    for run, events in runs.items():
        if max(events) != len(events):
            raise ValueError(f"run {run}: supply consecutive ordinals starting at 1")
    return runs


def index95(n):
    # Zero-based nearest rank, ceil(0.95 * n) - 1.
    return n - 1 - n // 20


def summary(events):
    values = []
    late = 0
    for value, limit in events:
        values.append(value)
        late += value > limit
    values.sort()
    return dict(events=len(values), over_limit=late, median=median(values) if values else None,
                p95=values[index95(len(values))] if values else None)


def sensitivity(runs):
    # For each removed row, count how many retained values would precede it.
    # This lets us select each leave-one-run-out rank without sorting N times.
    ordered = sorted((v, run) for run, rows in runs.items() for v, _ in rows.values())
    before = {run: [] for run in runs}
    for i, (_, run) in enumerate(ordered):
        before[run].append(i - len(before[run]))
    result = {}
    for run, ranks in before.items():
        k = index95(len(ordered) - len(ranks))
        result[run] = ordered[k + bisect_right(ranks, k)][0]
    return result


def describe(runs, unit):
    per_run = {run: summary(rows.values()) for run, rows in runs.items()}
    full = summary(event for rows in runs.values() for event in rows.values())
    first = summary(rows[1] for rows in runs.values())
    later = summary(event for rows in runs.values() for n, event in rows.items() if n > 1)
    return dict(unit=unit, runs=len(runs), pooled=full, first=first, later=later,
                median_run_p95=median(row["p95"] for row in per_run.values()),
                by_run=per_run, p95_without_run=sensitivity(runs))


def emit(report, **options):
    text = json.dumps(report, ensure_ascii=False, indent=2, **options)
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(report, indent=2, **options)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "One workload and time origin per file. Over limit means value > limit. "
        "P95 uses nearest rank. The first event has ordinal 1. Check capture completeness separately. "
        "Leave-one-run-out results describe sensitivity only. Exit 0 for a valid report, 2 for invalid input."))
    parser.add_argument("csv", type=Path, help="CSV with run,ordinal,value,limit. Extra named columns are allowed.")
    parser.add_argument("--value", default="value", help="observed duration column")
    parser.add_argument("--limit", default="limit", help="per-event upper bound column in the same unit")
    parser.add_argument("--unit", required=True, help="common time unit, e.g. ms")
    parser.add_argument("--runs", type=int, help="expected number of complete runs")
    args = parser.parse_args()
    if not args.unit.strip():
        parser.error("specify a time unit")
    try:
        report = describe(read_runs(args), args.unit)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    emit(report, default=float, allow_nan=False)


if __name__ == "__main__":
    main()
