#!/usr/bin/env python3
"""Replay frozen decisions and report when a kind qualifies for a delegation question."""
import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path


def fields(path, header, *, optional=None):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        columns = next(reader, None)
        if columns != header and not (optional and columns == header + [optional]):
            suffix = f" with optional final column {optional}" if optional else ""
            raise ValueError(f"{path}: expected {','.join(header)}{suffix}")
        for row in reader:
            if not row:
                continue
            if len(row) != len(columns) or not all(cell.strip() for cell in row):
                raise ValueError(f"{path}:{reader.line_num}: supply all {len(columns)} fields")
            yield [cell.strip() for cell in row]


def management_kind(kind):
    return unicodedata.normalize("NFKC", kind).casefold() == "delegation"


def rows(path, header, *, labels=False):
    result = {}
    for case, *data in fields(path, header, optional="source" if labels else None):
        choice = 1 if labels else 0
        if unicodedata.normalize("NFKC", data[choice]) == "?":
            data[choice] = "?"
        if case in result:
            raise ValueError(f"{path}: duplicate case {case}")
        if labels:
            if management_kind(data[0]):
                data[0] = "delegation"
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


def check_choices(case, choice, expected):
    """Return the forward case type, or None for a free-form historical ID."""
    if re.fullmatch(r"Q[1-9][0-9]*", case):
        if choice not in {"A", "B"} or expected not in {"A", "B"}:
            raise ValueError(f"{case}: predict and label questions with A or B")
        return "question"
    if re.fullmatch(r"L[1-9][0-9]*", case):
        if choice != "kept":
            raise ValueError(f"{case}: predict kept for logged calls")
        if expected not in {"kept", "overruled"}:
            raise ValueError(f"{case}: label logged calls kept or overruled")
        return "call"
    if {choice, expected} & {"kept", "overruled"}:
        raise ValueError(f"{case}: kept and overruled are reserved for L<n> calls")
    return None


def adjacent_events(predictions, labels):
    standard = (predictions.name == "predictions.csv" and labels.name == "labels.csv"
                and predictions.parent.samefile(labels.parent))
    for directory in (labels.parent, predictions.parent):
        path = directory / "delegation.csv"
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        if not standard:
            raise ValueError(f"found {path} beside nonstandard inputs; specify --events PATH")
        return path
    return None


def read_events(path, labels):
    events = {}
    positions = {case: i for i, case in enumerate(labels)}
    previous = -1
    for case, kind, event, *extra in fields(path, ["after_case", "kind", "event"], optional="sequence"):
        if extra and not re.fullmatch(r"0|[1-9][0-9]*", extra[0]):
            raise ValueError(f"{case}: sequence must be a nonnegative integer")
        sequence = int(extra[0]) if extra else 0
        if event not in {"granted", "declined", "revoked"}:
            raise ValueError(f"{case}: use granted, declined or revoked for event")
        if management_kind(kind):
            raise ValueError(f"{case}: delegation cannot be a target")
        if case == "START":
            if case in labels:
                raise ValueError(f"{path}: ambiguous START case ID and event anchor")
            if sequence == 0 and event != "granted":
                raise ValueError(f"{path}: START only accepts granted as the initial event")
            position = -1
        else:
            if case not in labels or labels[case][2] != "human":
                raise ValueError(f"{case}: anchor the event to a human label")
            position = positions[case]
        if position < previous:
            raise ValueError(f"{case}: supply events in label order")
        previous = position
        # Sequence zero is the original three-column convention. A later
        # explicit change can occur before there is another labelled choice.
        batches = events.setdefault(case, [])
        if sequence not in (len(batches) - 1, len(batches)):
            raise ValueError(f"{case}: sequence must start at 0 and advance without gaps")
        if sequence == len(batches):
            batches.append({})
        targets = batches[sequence]
        if kind in targets:
            raise ValueError(f"{case}: duplicate or conflicting event for {kind}")
        targets[kind] = event
    return events


def apply_event(state, case, event, sequence=0):
    state["status"] = event
    if event != "granted":
        state["last_reset"] = dict(after_case=case, event=event)
        if sequence:
            state["last_reset"]["sequence"] = sequence
        state["counts"] = counts()


def apply_events(states, case, batches):
    for sequence, targets in enumerate(batches):
        for target, event in targets.items():
            if event == "revoked" and states[target]["status"] != "granted":
                raise ValueError(f"{case}: cannot revoke {target} without an active grant")
            apply_event(states[target], case, event, sequence)


def delegation_report(states, min_correct, max_wrong):
    for kind, state in states.items():
        reasons = []
        if kind == "delegation":
            reasons.append("reserved_kind")
        elif state["status"] == "granted":
            reasons.append("already_granted")
        else:
            if state["counts"]["correct"] < min_correct:
                reasons.append("insufficient_correct")
            if state["counts"]["wrong"] > max_wrong:
                reasons.append("too_many_wrong")
        state.update(eligible_to_ask=not reasons, reasons=reasons or ["threshold_met"])
    return dict(min_correct=min_correct, max_wrong=max_wrong, by_kind=states)


def score(predictions, labels, events=None, *, min_correct=10, max_wrong=1):
    if predictions.keys() != labels.keys():
        raise ValueError(f"unmatched case IDs: {sorted(predictions.keys() ^ labels.keys())}")
    groups, sources, misses = {}, {}, []
    states = defaultdict(lambda: dict(counts=counts(), last_reset=None, status="unrecorded"))
    events = events or {}
    apply_events(states, "START", events.get("START", []))
    for case, (kind, expected, source) in labels.items():
        choice, rule = predictions[case]
        case_type = check_choices(case, choice, expected)
        batches = events.get(case, [])
        if source == "human" and case_type == "question" and kind == "delegation":
            if not batches or len(batches[0]) != 1:
                raise ValueError(f"{case}: a delegation question requires exactly one target event")
        outcome = ("abstained" if choice == "?" else "wrong" if choice != expected
                   else "kept" if expected == "kept" else "correct")
        evidence = sources.setdefault(source, dict(total=counts(), by_kind={}))
        totals = [groups.setdefault(kind, counts()), evidence["total"],
                  evidence["by_kind"].setdefault(kind, counts())]
        state = states[kind]
        if source == "human" and case_type:
            if expected == "overruled" and state["status"] == "granted":
                # The overrule stays in the full history. New evidence starts after it.
                apply_event(state, case, "overruled")
            else:
                totals.append(state["counts"])
        for group in totals:
            group["cases"] += 1
            group[outcome] += 1
        if outcome not in {"correct", "kept"}:
            misses.append(dict(case=case, outcome=outcome, kind=kind, source=source, rule=rule,
                               predicted=choice, expected=expected))
        apply_events(states, case, batches)
    return dict(by_kind=groups, by_source=sources, human_confirmed=sources.get("human", {}).get("total"),
                misses=misses, delegation=delegation_report(states, min_correct, max_wrong))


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
        "Q<n> questions use A or B. L<n> calls predict kept and are labelled kept or overruled. "
        "A kept call counts separately. An overrule is wrong and ends an active grant. "
        "Historical IDs allow '?' or its full-width form to abstain in predictions only. "
        "Only human Q<n> and L<n> records affect delegation counts. "
        "Only explicit human choices count toward human_confirmed (null when absent). "
        "Exit 0 for full agreement across all sources, 1 for disagreement or abstention, 2 for invalid data. "
        "Agreement cannot authorize action."))
    parser.add_argument("predictions", type=Path, help="CSV with case,choice,rule")
    parser.add_argument("labels", type=Path, help=(
        "CSV with case,kind,choice[,source]. Use human for a confirmed choice, history for recorded "
        "behavior, draft for a proposal. Missing source column defaults to unspecified."))
    parser.add_argument("--events", type=Path, help=(
        "CSV with after_case,kind,event[,sequence] in label order. A human case anchors granted, declined or "
        "revoked. START allows an initial grant. For successive changes after the same case, number batches "
        "0, 1, 2, ... (default 0). Defaults to delegation.csv if present beside "
        "predictions.csv and labels.csv in the same directory. With other input paths, select a nearby "
        "event file explicitly. Only an active grant can be revoked."))
    parser.add_argument("--min-correct", type=int, default=10, help="minimum correct questions (default 10)")
    parser.add_argument("--max-wrong", type=int, default=1, help="maximum wrong decisions (default 1)")
    args = parser.parse_args()
    if args.min_correct < 1:
        parser.error("--min-correct must be at least 1")
    if args.max_wrong < 0:
        parser.error("--max-wrong must be at least 0")
    try:
        predictions = rows(args.predictions, ["case", "choice", "rule"])
        labels = rows(args.labels, ["case", "kind", "choice"], labels=True)
        path = args.events or adjacent_events(args.predictions, args.labels)
        events = read_events(path, labels) if path else {}
        result = score(predictions, labels, events, min_correct=args.min_correct, max_wrong=args.max_wrong)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    emit(result)
    return int(bool(result["misses"]))


if __name__ == "__main__":
    sys.exit(main())
