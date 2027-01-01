import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from verification.evidence import (compare_checks, input_digest, read_live, read_saved,
                                   save_results)


class ExampleEvidenceTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.skill = self.root/'skills/a/SKILL.md'
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text('first')
        self.archives = self.root/'logs/examples'
        self.archives.mkdir(parents=True)
        history = self.root/'logs/review-fixes/README.md'
        history.parent.mkdir()
        history.write_text('required by the regression suite')
        self.live = self.root/'output'
        self.live.mkdir()
        self.expected = {'a', 'b'}
        self.summary = {name: {'status': 'pass', 'checks': ['first', 'last']} for name in self.expected}
        for name in self.expected:
            (self.live/f'{name}.log').write_text('command\nASSERT PASS: first\nASSERT PASS: last\n')
            (self.archives/f'{name}.log').write_text('ASSERT PASS: earlier suite\n')
        self.put(self.summary)
        self.digest = input_digest(self.root)

    def put(self, data):
        (self.live/'summary.json').write_text(json.dumps(data))

    def save(self):
        save_results(self.root, self.live, self.expected, self.digest)

    def test_round_trip_and_read_only_check(self):
        self.save()
        saved = read_saved(self.root, self.expected)
        self.assertEqual(saved, self.summary)
        self.assertEqual((self.archives/'a.log').read_text(), 'ASSERT PASS: earlier suite\n')
        self.assertNotIn(str(self.root), (self.archives/'receipt.json').read_text())

    def test_tampering_stale_source_and_missing_historical_log_fail(self):
        self.save()
        p = self.archives/'summary.json'
        original = p.read_bytes()
        for checks in (['placeholder'], ['first'], ['first', 'fake'], ['first', 'last', 'extra']):
            self.summary['a']['checks'] = checks
            p.write_text(json.dumps(self.summary))
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                read_saved(self.root, self.expected)
        p.write_bytes(original)
        self.skill.write_text('second')
        with self.assertRaisesRegex(ValueError, 'stale'):
            read_saved(self.root, self.expected)
        self.skill.write_text('first')
        (self.archives/'a.log').unlink()
        with self.assertRaisesRegex(ValueError, 'a.log'):
            read_saved(self.root, self.expected)

    def test_bad_live_result_never_publishes(self):
        self.save()
        saved = {p: p.read_bytes() for p in self.archives.iterdir()}
        for checks in ([], ['FAIL: oops'], [None], [2], ['  '], ['placeholder'],
                       ['last', 'first'], 'first', ['first', 'last', 'extra']):
            self.summary['a']['checks'] = checks
            self.put(self.summary)
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                self.save()
        self.assertEqual(saved, {p: p.read_bytes() for p in self.archives.iterdir()})

    def test_live_requires_all_and_only_passing_skills_and_matching_logs(self):
        for data in ({}, {'a': self.summary['a']}, dict(self.summary, c=self.summary['b']),
                     dict(self.summary, a=None), dict(self.summary, a={'checks':['first'], 'status':'fail'})):
            self.put(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_live(self.live, self.expected)
        self.put(self.summary)
        (self.live/'a.log').write_text('')
        with self.assertRaisesRegex(ValueError, 'a.log'):
            read_live(self.live, self.expected)

    def test_modified_input_during_run_is_not_published(self):
        self.skill.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.save()
        self.assertFalse((self.archives/'receipt.json').exists())

    def test_fingerprint_follows_inputs_not_generated_or_historical_output(self):
        for name in ('artifacts/bad.py', 'logs/examples/noise.py', 'examples/todo-app/bad.py',
                     'skills/a/scripts/__pycache__/code.pyc'):
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('noise')
        self.assertEqual(input_digest(self.root), self.digest)
        for name in ('scripts/run_examples.py', 'examples/fixtures/inputs.txt', 'research/NOTES.md',
                     'README.md', 'MAPPING.md', 'CHANGELOG.md', 'evals/README.md', 'install.sh', 'logs/review-fixes/README.md'):
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            before = input_digest(self.root)
            path.write_text('new code or data')
            self.assertNotEqual(input_digest(self.root), before, name)

    def test_exact_live_comparison_accounts_only_for_the_filesystem_probe(self):
        saved = {'correct': {'checks': [
            'case aliases of a checkout scan directory/file arguments and adopt tracked baseline keys consistently: []']}}
        live = {'correct': {'checks': ['case-alias regression skips on a case-sensitive filesystem']}}
        compare_checks(saved, live)
        live['correct']['checks'] = ['other']
        with self.assertRaisesRegex(ValueError, 'correct'):
            compare_checks(saved, live)
        with self.assertRaisesRegex(ValueError, 'correct'):
            compare_checks(saved, {'correct': {'checks': saved['correct']['checks'] * 2}})
