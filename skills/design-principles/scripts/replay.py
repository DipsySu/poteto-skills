#!/usr/bin/env python3
"""Compare frozen choices with held-out decisions by kind and evidence source."""
import argparse
import csv
import json
import sys
import unicodedata
from pathlib import Path


def rows(path, header, *, labels=False):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        columns = next(reader, None)
        if columns != header and not (labels and columns == header + ["source"]):
            suffix = " with optional final column source" if labels else ""
            raise ValueError(f"{path}: expected {','.join(header)}{suffix}")
        for row in reader:
            if not row:
                continue
            if len(row) != len(columns) or not all(cell.strip() for cell in row):
                raise ValueError(f"{path}:{reader.line_num}: supply all {len(columns)} fields")
            case, *data = (cell.strip() for cell in row)
            choice = 1 if labels else 0
            if unicodedata.normalize("NFKC", data[choice]) == "?":
                data[choice] = "?"
            if case in result:
                raise ValueError(f"{path}: duplicate case {case}")
            if labels:
                if len(data) == 2:
                    data.append("unspecified")
                if data[2] not in {"human", "history", "draft", "unspecified"}:
                    raise ValueError(f"{case}: use human, history, draft or unspecified for source")
                if data[1] == "?":
                    raise ValueError(f"{case}: keep unlabelled cases outside the evaluation")
            result[case] = data
    if not result:
        raise ValueError(f"{path}: supply at least one case")
    return result


def counts():
    return dict(cases=0, correct=0, wrong=0, abstained=0, kept=0)


def score(predictions, labels):
    if predictions.keys() != labels.keys():
        raise ValueError(f"unmatched case IDs: {sorted(predictions.keys() ^ labels.keys())}")
    groups, sources, misses = {}, {}, []
    for case, (kind, expected, source) in labels.items():
        choice, rule = predictions[case]
        outcome = ("abstained" if choice == "?" else "wrong" if choice != expected
                   else "kept" if expected == "kept" else "correct")
        evidence = sources.setdefault(source, dict(total=counts(), by_kind={}))
        for group in (groups.setdefault(kind, counts()), evidence["total"],
                      evidence["by_kind"].setdefault(kind, counts())):
            group["cases"] += 1
            group[outcome] += 1
        if outcome not in {"correct", "kept"}:
            misses.append(dict(case=case, outcome=outcome, kind=kind, source=source, rule=rule,
                               predicted=choice, expected=expected))
    return dict(by_kind=groups, by_source=sources, human_confirmed=sources.get("human", {}).get("total"),
                misses=misses)


def emit(report, **options):
    text = json.dumps(report, ensure_ascii=False, indent=2, **options)
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(report, indent=2, **options)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Use disjoint training and evaluation cases. "
        "'?' or its full-width form means abstain in predictions and is rejected in labels. Other choices "
        "compare exactly, including letter case. "
        "A logged call the user kept counts as kept, not as correct. An overruled one is wrong. "
        "Only explicit human choices count toward human_confirmed (null when absent). "
        "Exit 0 for full agreement across all sources, 1 for disagreement or abstention, 2 for invalid data. "
        "Agreement cannot authorize action."))
    parser.add_argument("predictions", type=Path, help="CSV with case,choice,rule")
    parser.add_argument("labels", type=Path, help=(
        "CSV with case,kind,choice[,source]. Use human for a confirmed choice, history for recorded "
        "behavior, draft for a proposal. Missing source column defaults to unspecified."))
    args = parser.parse_args()
    try:
        predictions = rows(args.predictions, ["case", "choice", "rule"])
        labels = rows(args.labels, ["case", "kind", "choice"], labels=True)
        result = score(predictions, labels)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    emit(result)
    return int(bool(result["misses"]))


if __name__ == "__main__":
    sys.exit(main())
