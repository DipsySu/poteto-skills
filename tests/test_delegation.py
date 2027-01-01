"""Exercise replay's public CSV, JSON and exit-code contracts in scratch directories."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPLAY = Path(__file__).resolve().parents[1] / "skills/design-principles/scripts/replay.py"
HEADER = "after_case,kind,event\n"
EMPTY = dict(cases=0, correct=0, wrong=0, abstained=0, kept=0)


def question(n, kind="save", choice="A", expected="A", source="human"):
    return f"Q{n}", kind, choice, expected, source


def call(n, expected="kept", kind="save", source="human"):
    return f"L{n}", kind, "kept", expected, source


class DelegationTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.predictions = self.root / "predictions.csv"
        self.labels = self.root / "labels.csv"
        self.events = self.root / "delegation.csv"

    def write_cases(self, *cases, legacy=False):
        with self.predictions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["case", "choice", "rule"])
            # Prediction order must never change the event timeline.
            for case, _, choice, _, _ in reversed(cases):
                writer.writerow([case, choice, "P1"])
        with self.labels.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["case", "kind", "choice"] + ([] if legacy else ["source"]))
            for case, kind, _, expected, source in cases:
                writer.writerow([case, kind, expected] + ([] if legacy else [source]))

    def replay(self, *options, code=0, error=None):
        result = subprocess.run([sys.executable, "-B", REPLAY, self.predictions, self.labels, *options],
                                cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn(error, result.stderr)
            return
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_noncanonical_decisions_cannot_claim_a_verdict_or_invalid_choice(self):
        for case, choice, expected, reason in [
            ("L1", "overruled", "overruled", "predict kept"),
            ("L1", "A", "A", "predict kept"),
            ("L1", "?", "kept", "predict kept"),
            ("L1", "？", "kept", "predict kept"),
            ("L1", "kept", "B", "kept or overruled"),
            ("Q1", "A", "C", "A or B"),
            ("Q1", "C", "A", "A or B"),
            ("Q1", "?", "B", "A or B"),
            ("Q1", "A", "？", "keep unlabelled cases outside the evaluation"),
            ("Q1", "kept", "kept", "A or B"),
            ("save-01", "kept", "kept", "reserved for L"),
            ("other", "overruled", "A", "reserved for L"),
            ("L0", "A", "overruled", "reserved for L"),
        ]:
            with self.subTest(case=case, choice=choice, expected=expected):
                self.write_cases((case, "save", choice, expected, "human"))
                self.replay(code=2, error=reason)

    def test_only_forward_human_cases_count_and_history_is_preserved(self):
        self.write_cases(question(1), question(2, choice="B"), call(1), call(2, "overruled"),
                         question(3, source="history"), question(4, source="draft"),
                         question(5, source="unspecified"), call(3, "overruled", source="history"),
                         ("legacy", "save", "？", "B", "human"),
                         ("manual", "save", "yes", "yes", "human"),
                         *[(case, "save", "A", "A", "human") for case in ("Q0", "Q01", "q1", "Q１")])
        report = self.replay(code=1)
        self.assertEqual(report["human_confirmed"], dict(cases=10, correct=6, wrong=2, abstained=1, kept=1))
        self.assertEqual(report["by_kind"]["save"], dict(cases=14, correct=9, wrong=3, abstained=1, kept=1))
        self.assertEqual([item["case"] for item in report["misses"]], ["Q2", "L2", "L3", "legacy"])
        entry = report["delegation"]["by_kind"]["save"]
        self.assertEqual(entry["counts"], dict(cases=4, correct=1, wrong=2, abstained=0, kept=1))
        self.assertIsNone(entry["last_reset"])
        self.assertEqual(entry["status"], "unrecorded")
        self.assertFalse(entry["eligible_to_ask"])
        self.assertEqual(set(entry["reasons"]), {"insufficient_correct", "too_many_wrong"})

    def test_missing_provenance_is_not_human(self):
        self.write_cases(question(1), call(1), legacy=True)
        report = self.replay("--min-correct", "1")
        self.assertIsNone(report["human_confirmed"])
        self.assertEqual(report["by_source"]["unspecified"]["total"]["cases"], 2)
        entry = report["delegation"]["by_kind"]["save"]
        self.assertEqual(entry["counts"], EMPTY)
        self.assertFalse(entry["eligible_to_ask"])

    def test_empty_label_set_still_has_no_verdict(self):
        self.write_cases(question(1))
        self.events.write_text(HEADER + "START,save,granted\n", encoding="utf-8")
        self.labels.write_text("case,kind,choice,source\n", encoding="utf-8")
        self.replay(code=2, error="supply at least one case")

    def test_default_thresholds_are_inclusive_and_per_kind(self):
        self.write_cases(*(question(i) for i in range(1, 11)), question(11, expected="B"),
                         *(question(i, "sync") for i in range(12, 21)), call(1, kind="sync"))
        report = self.replay(code=1)["delegation"]
        self.assertEqual((report["min_correct"], report["max_wrong"]), (10, 1))
        save, sync = report["by_kind"]["save"], report["by_kind"]["sync"]
        self.assertTrue(save["eligible_to_ask"])
        self.assertEqual(save["reasons"], ["threshold_met"])
        self.assertEqual(save["status"], "unrecorded")
        self.assertFalse(sync["eligible_to_ask"])
        self.assertEqual(sync["reasons"], ["insufficient_correct"])
        strict = self.replay("--min-correct", "9", "--max-wrong", "0", code=1)["delegation"]["by_kind"]
        self.assertFalse(strict["save"]["eligible_to_ask"])
        self.assertEqual(strict["save"]["reasons"], ["too_many_wrong"])
        self.assertTrue(strict["sync"]["eligible_to_ask"])

    def test_invalid_thresholds(self):
        self.write_cases(question(1))
        for option, value in [("--min-correct", "0"), ("--min-correct", "-2"),
                              ("--max-wrong", "-1"), ("--max-wrong", "1.2")]:
            with self.subTest(option=option, value=value):
                self.replay(option, value, code=2, error=option)

    def test_management_answer_needs_explicit_target_and_does_not_encode_consent(self):
        self.write_cases(question(1), question(2, "delegation"), question(3, "sync"))
        for text in (None, HEADER, HEADER + "Q1,save,granted\n"):
            if text is not None:
                self.events.write_text(text, encoding="utf-8")
            self.replay(code=2, error="Q2")
        for event in ("granted", "declined"):
            with self.subTest(event=event):
                self.events.write_text(HEADER + f"Q2,save,{event}\n", encoding="utf-8")
                kinds = self.replay("--min-correct", "1")["delegation"]["by_kind"]
                self.assertFalse(kinds["delegation"]["eligible_to_ask"])
                self.assertEqual(kinds["delegation"]["reasons"], ["reserved_kind"])
                self.assertEqual(kinds["save"]["status"], event)
                self.assertFalse(kinds["save"]["eligible_to_ask"])
                self.assertTrue(kinds["sync"]["eligible_to_ask"])
        self.events.write_text(HEADER + "Q2,save,granted\nQ2,sync,granted\n", encoding="utf-8")
        self.replay(code=2, error="one target")

    def test_immediate_reversal_does_not_invent_an_intervening_choice(self):
        self.write_cases(question(1), question(2, "delegation"), question(3))
        self.events.write_text("after_case,kind,event,sequence\n"
                               "START,shipping,granted,0\nSTART,shipping,revoked,1\n"
                               "Q2,save,granted,0\nQ2,save,revoked,1\nQ2,sync,granted,2\n",
                               encoding="utf-8")
        report = self.replay("--min-correct", "2")
        kinds = report["delegation"]["by_kind"]
        self.assertEqual(kinds["save"]["counts"], dict(EMPTY, correct=1, cases=1))
        self.assertFalse(kinds["save"]["eligible_to_ask"])
        self.assertEqual(kinds["save"]["last_reset"], {"after_case": "Q2", "event": "revoked", "sequence": 1})
        self.assertEqual(kinds["shipping"]["status"], "revoked")
        self.assertEqual(kinds["sync"]["status"], "granted")
        self.assertEqual(report["human_confirmed"]["cases"], 3)

    def test_bad_event_order_does_not_mask_a_missing_or_ambiguous_grant(self):
        self.write_cases(question(1, "delegation"))
        for rows, reason in [
            ("Q1,save,granted,1", "sequence"),
            ("Q1,save,declined,0\nQ1,save,granted,2", "sequence"),
            ("Q1,save,declined,0\nQ1,sync,granted,1\nQ1,save,granted,0", "sequence"),
            ("Q1,save,granted,0\nQ1,save,revoked,0", "duplicate"),
            ("Q1,save,granted,0\nQ1,sync,granted,0", "one target"),
            ("Q1,save,declined,-1", "sequence"),
        ]:
            with self.subTest(rows=rows):
                self.events.write_text("after_case,kind,event,sequence\n" + rows + "\n", encoding="utf-8")
                self.replay(code=2, error=reason)

    def test_unconfirmed_management_cases_are_ordinary_history(self):
        self.write_cases(question(1, "delegation", source="history"),
                         question(2, "delegation", source="draft"),
                         ("review-03", "delegation", "A", "A", "human"))
        report = self.replay("--min-correct", "1")
        self.assertEqual(report["by_kind"]["delegation"]["correct"], 3)
        group = report["delegation"]["by_kind"]["delegation"]
        self.assertEqual(group["counts"], EMPTY)
        self.assertFalse(group["eligible_to_ask"])
        self.assertEqual(group["status"], "unrecorded")

    def test_management_kind_is_reserved_regardless_of_case(self):
        for kind in ("Delegation", "DELEGATION", "Ｄｅｌｅｇａｔｉｏｎ"):
            with self.subTest(kind=kind):
                self.write_cases(question(1, kind))
                self.events.write_text(HEADER)
                self.replay("--min-correct", "1", code=2, error="one target")
                self.events.write_text(HEADER + f"Q1,{kind},granted\n")
                self.replay(code=2, error="delegation cannot be a target")
                self.events.write_text(HEADER + "Q1,save,granted\n")
                kinds = self.replay("--min-correct", "1")["delegation"]["by_kind"]
                self.assertEqual(kinds["delegation"]["reasons"], ["reserved_kind"])
                self.assertEqual(kinds["save"]["status"], "granted")
                self.events.write_text(HEADER)
                self.write_cases(("legacy", kind, "A", "A", "history"))
                self.assertEqual(self.replay()["by_kind"]["delegation"]["correct"], 1)

    def test_revocation_requires_a_current_grant_for_the_same_kind(self):
        self.write_cases(question(1), question(2), call(1, "overruled"))
        for rows in (
            "START,save,granted,0\nSTART,pickup,revoked,1",
            "Q1,save,revoked,0",
            "Q1,save,declined,0\nQ2,save,revoked,0",
            "Q1,save,granted,0\nQ1,save,revoked,1\nQ2,save,revoked,0",
            "START,save,granted,0\nL1,save,revoked,0",
        ):
            with self.subTest(rows=rows):
                self.events.write_text("after_case,kind,event,sequence\n" + rows + "\n")
                self.replay(code=2, error="without an active grant")

    def test_only_a_human_logged_overrule_ends_a_grant(self):
        self.write_cases(("legacy", "save", "A", "A", "human"), question(1, expected="B"),
                         call(1, "overruled", source="history"), call(2), call(3, "overruled", kind="sync"))
        self.events.write_text(HEADER + "legacy,save,granted\n", encoding="utf-8")
        kinds = self.replay(code=1)["delegation"]["by_kind"]
        self.assertEqual(kinds["save"]["status"], "granted")
        self.assertIsNone(kinds["save"]["last_reset"])
        self.assertEqual(kinds["save"]["counts"], dict(EMPTY, cases=2, wrong=1, kept=1))
        self.assertEqual(kinds["sync"]["status"], "unrecorded")
        self.assertEqual(kinds["sync"]["counts"], dict(EMPTY, cases=1, wrong=1))

    def test_start_is_reserved_only_when_anchoring_a_voluntary_grant(self):
        self.write_cases(("START", "save", "A", "A", "human"))
        self.assertEqual(self.replay()["human_confirmed"]["correct"], 1)
        self.events.write_text(HEADER + "START,save,granted\n", encoding="utf-8")
        self.replay(code=2, error="ambiguous START")

    def test_explicit_regrant_after_overrule_is_applied_last(self):
        self.write_cases(question(1), call(1, "overruled"))
        self.events.write_text(HEADER + "START,save,granted\nL1,save,granted\n", encoding="utf-8")
        entry = self.replay(code=1)["delegation"]["by_kind"]["save"]
        self.assertEqual(entry["status"], "granted")
        self.assertEqual(entry["last_reset"], {"after_case": "L1", "event": "overruled"})
        self.assertEqual(entry["counts"], EMPTY)
        self.assertFalse(entry["eligible_to_ask"])

    def test_repeated_resets_use_label_order_and_only_new_evidence(self):
        self.write_cases(question(98), question(2, "delegation", expected="B"), question(99),
                         question(3), question(4, "delegation"), question(1), question(5, "sync"))
        self.events.write_text(HEADER + "Q2,save,declined\nQ99,save,granted\nQ3,save,revoked\nQ4,save,declined\n",
                               encoding="utf-8")
        report = self.replay("--min-correct", "2", code=1)
        self.assertEqual(report["by_kind"]["save"]["correct"], 4)
        save = report["delegation"]["by_kind"]["save"]
        self.assertEqual(save["last_reset"], {"after_case": "Q4", "event": "declined"})
        self.assertEqual(save["counts"], dict(EMPTY, cases=1, correct=1))
        self.assertFalse(save["eligible_to_ask"])
        renewed = self.replay("--min-correct", "1", code=1)["delegation"]["by_kind"]["save"]
        self.assertTrue(renewed["eligible_to_ask"])
        self.assertEqual(renewed["status"], "declined")

    def test_voluntary_grants_and_overrules_have_separate_timelines(self):
        self.write_cases(question(3), call(1), call(2, "overruled", source="draft"),
                         question(1, "sync"), call(3, "overruled"), question(2), call(4, "overruled"))
        self.events.write_text(HEADER + "START,save,granted\nQ1,sync,granted\nQ1,export,granted\n",
                               encoding="utf-8")
        before = {path.name: path.read_bytes() for path in self.root.iterdir()}
        report = self.replay("--min-correct", "1", code=1)
        self.assertEqual({path.name: path.read_bytes() for path in self.root.iterdir()}, before)
        self.assertEqual(report["human_confirmed"], dict(cases=6, correct=3, wrong=2, abstained=0, kept=1))
        kinds = report["delegation"]["by_kind"]
        self.assertEqual(kinds["save"]["last_reset"], {"after_case": "L3", "event": "overruled"})
        self.assertEqual(kinds["save"]["status"], "overruled")
        self.assertEqual(kinds["save"]["counts"], dict(EMPTY, cases=2, correct=1, wrong=1))
        self.assertTrue(kinds["save"]["eligible_to_ask"])
        for kind in ("sync", "export"):
            self.assertEqual(kinds[kind]["status"], "granted")
            self.assertFalse(kinds[kind]["eligible_to_ask"])
            self.assertEqual(kinds[kind]["reasons"], ["already_granted"])

    def test_revoke_and_grant_again(self):
        self.write_cases(question(4), question(1), question(3), call(1), call(2, "overruled"))
        self.events.write_text(HEADER + "START,save,granted\nQ4,save,revoked\n", encoding="utf-8")
        save = self.replay("--min-correct", "2", code=1)["delegation"]["by_kind"]["save"]
        self.assertEqual(save["last_reset"], {"after_case": "Q4", "event": "revoked"})
        self.assertEqual(save["status"], "revoked")
        self.assertTrue(save["eligible_to_ask"])
        with self.events.open("a", encoding="utf-8") as stream:
            stream.write("Q3,save,granted\n")
        save = self.replay("--min-correct", "2", code=1)["delegation"]["by_kind"]["save"]
        self.assertEqual(save["last_reset"], {"after_case": "L2", "event": "overruled"})
        self.assertEqual(save["counts"], EMPTY)
        self.assertFalse(save["eligible_to_ask"])

    def test_events_discovery_is_local_to_the_standard_pair_and_can_be_overridden(self):
        self.write_cases(question(1))
        self.events.write_text(HEADER + "START,save,granted\n", encoding="utf-8")
        explicit = self.root / "other.csv"
        explicit.write_text(HEADER + "Q1,save,declined\n", encoding="utf-8-sig")

        def status(*options):
            return self.replay(*options)["delegation"]["by_kind"]["save"]["status"]

        self.assertEqual(status(), "granted")
        self.assertEqual(status("--events", explicit), "declined")
        self.replay("--events", self.root / "missing.csv", code=2, error="missing.csv")
        self.predictions = self.predictions.rename(self.root / "baseline.csv")
        self.replay(code=2, error="--events")
        self.assertEqual(status("--events", self.events), "granted")
        separate = self.root / "separate"
        separate.mkdir()
        self.predictions = self.predictions.rename(separate / "predictions.csv")
        self.replay(code=2, error="--events")
        self.predictions = self.predictions.rename(self.root / "predictions.csv")
        self.labels = self.labels.rename(self.root / "external.csv")
        self.replay(code=2, error="--events")
        self.events.write_text(HEADER + "START,save,granted\nQ1,save,revoked\n")
        self.replay("--min-correct", "1", code=2, error="--events")
        entry = self.replay("--events", self.events, "--min-correct", "1")["delegation"]["by_kind"]["save"]
        self.assertEqual(entry["status"], "revoked")
        self.assertFalse(entry["eligible_to_ask"])
        self.labels = self.labels.rename(separate / "external.csv")
        self.replay(code=2, error="--events")
        self.events.unlink()
        self.assertEqual(status(), "unrecorded")

    def test_reject_malformed_events_without_emitting_a_partial_report(self):
        self.write_cases(question(20), question(1), question(2, source="draft"))
        for rows, reason in [
            ("case,kind,event\n", "expected after_case,kind,event"),
            (HEADER + "Q1,save,\n", "supply all 3 fields"),
            (HEADER + "Q1, ,granted\n", "supply all 3 fields"),
            (HEADER + ",save,granted\n", "supply all 3 fields"),
            (HEADER + "Q1,save,granted,extra\n", "supply all 3 fields"),
            (HEADER + "Q1,save,yes\n", "granted, declined or revoked"),
            (HEADER + "START,save,revoked\n", "START only accepts granted"),
            (HEADER + "START,save,declined\n", "START only accepts granted"),
            (HEADER + "Q1,delegation,granted\n", "delegation cannot be a target"),
            (HEADER + "Q2,save,granted\n", "human"),
            (HEADER + "Q99,save,revoked\n", "Q99"),
            (HEADER + "Q1,save,granted\nQ1,save,granted\n", "duplicate"),
            (HEADER + "Q1,save,granted\nQ1,save,revoked\n", "duplicate"),
            (HEADER + "Q1,save,granted\nQ20,sync,declined\n", "label order"),
            (HEADER + "Q1,save,granted\nSTART,sync,granted\n", "label order"),
            (HEADER + 'Q1,save,"granted\n', "unexpected end of data"),
        ]:
            with self.subTest(rows=rows):
                self.events.write_text(rows, encoding="utf-8")
                self.replay(code=2, error=reason)


if __name__ == "__main__":
    unittest.main()
