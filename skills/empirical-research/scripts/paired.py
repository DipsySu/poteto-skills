#!/usr/bin/env python3
"""Screen matched trials against a predeclared gain and a bound on paired measurement error."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import json
import math
import statistics
import sys
from pathlib import Path


def finite(value):
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"expected a number, got {value!r}") from error
    if not number.is_finite() or not math.isfinite(float(number)) or (number and float(number) == 0):
        raise ValueError(f"expected a finite number, got {str(value)!r}")
    return number


def compare(args):
    gains = {}
    with args.runs.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != ["pair", "baseline", "candidate"]:
            raise ValueError("expected header pair,baseline,candidate")
        for row in reader:
            if not row:
                continue
            if len(row) != 3 or not row[0].strip():
                raise ValueError(f"line {reader.line_num}: need a pair ID and both observations")
            pair, before, after = (field.strip() for field in row)
            if pair in gains:
                raise ValueError(f"duplicate pair {pair}")
            try:
                delta = finite(finite(after) - finite(before))
            except ValueError as error:
                raise ValueError(f"line {reader.line_num}: {error}") from None
            gains[pair] = delta if args.direction == "higher" else -delta
    if len(gains) != args.pairs:
        raise ValueError(f"planned {args.pairs} pairs, observed {len(gains)}")
    values = list(gains.values())
    low = finite(min(values) - args.noise)
    high = finite(max(values) + args.noise)
    verdict = "inconclusive"
    if low >= args.min_gain:
        verdict = "supported"
    elif high < args.min_gain:
        verdict = "below_target"
    return dict(verdict=verdict, direction=args.direction, min_gain=args.min_gain,
                noise=args.noise, pairs=len(values), median_gain=finite(statistics.median(values)),
                gain_range=[min(values), max(values)], bounds=[low, high], gains=gains)


def emit(report, **options):
    text = json.dumps(report, ensure_ascii=False, indent=2, **options)
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(report, indent=2, **options)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Use one unit throughout. Every pair must clear the threshold after subtracting noise "
        "to support the claim. If even the best pair plus noise falls short, the effect is below "
        "target. Otherwise the trials are inconclusive. "
        "bounds lists the two values compared with --min-gain: the worst gain minus noise and the best "
        "gain plus noise. supported covers only the measured pairs and is not a significance test: more "
        "pairs can only move it toward inconclusive, so fix --pairs before measuring. --noise is taken on "
        "trust; use 0 only for exact counts. "
        "Exit 0 supported, 1 otherwise, 2 invalid."))
    parser.add_argument("runs", type=Path, help="CSV with pair,baseline,candidate")
    parser.add_argument("--pairs", type=int, required=True, help="planned number of matched trials (at least two)")
    parser.add_argument("--direction", choices=("lower", "higher"), required=True, help="better direction")
    parser.add_argument("--min-gain", type=finite, required=True, help="minimum useful absolute gain")
    parser.add_argument("--noise", type=finite, required=True, help="nonnegative error bound for each difference")
    args = parser.parse_args()
    if args.pairs < 2 or args.min_gain <= 0 or args.noise < 0:
        parser.error("use at least two pairs, a positive gain and nonnegative noise")
    args.noise = abs(args.noise)
    try:
        result = compare(args)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    emit(result, default=float, allow_nan=False)
    return int(result["verdict"] != "supported")


if __name__ == "__main__":
    sys.exit(main())
