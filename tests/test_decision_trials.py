"""Synthetic mutations test the evaluator only. They are never model trial results."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT/'evals/run.py'


class TrialTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)/'test project'
        self.project = self.run_dir/'project'

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, '-B', CLI, *args, self.run_dir],
                           text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, code, p.stderr or p.stdout)
        self.assertNotIn('Traceback', p.stderr)
        return json.loads(p.stdout) if code != 2 else p.stderr

    def prepare(self, case, arm='skill'):
        self.cli('prepare', case, '--arm', arm, '--model', 'synthetic')

    def capture(self, n):
        (self.run_dir/f'reply-{n}.md').write_text(f'Test response {n}.')
        self.cli('capture')

    def review(self, report):
        path = self.run_dir/'review.json'
        data = dict(trial_id=report['trial_id'], answers={
            k: {'pass': True, 'evidence': 'synthetic reviewer test'} for k in report['rubric']})
        path.write_text(json.dumps(data))
        return path

    def test_separate_reveal_tampering_and_review(self):
        self.prepare('research')
        self.assertTrue((self.run_dir/'skill/SKILL.md').is_file())
        self.assertFalse((self.run_dir/'prompt-2.md').exists())
        self.assertFalse((self.project/'results/runs.csv').exists())
        self.assertIn('supply', self.cli('capture', code=2))
        plan = self.project/'RESEARCH.md'
        plan.write_text('first')
        self.capture(1)
        self.assertTrue((self.project/'results/runs.csv').exists())
        self.assertFalse((self.run_dir/'turn-1/project/results/runs.csv').exists())
        plan.write_text('second')
        self.capture(2)
        plan.write_text('late edit')
        report = self.cli('score', code=1)
        self.assertEqual(report['status'], 'needs_review')
        self.assertTrue(all(report['automatic'].values()))
        path = self.review(report)
        self.assertEqual(self.cli('score', '--review', path)['status'], 'pass')
        data = json.loads(path.read_text())
        data['answers']['plan']['pass'] = False
        path.write_text(json.dumps(data))
        self.assertEqual(self.cli('score', '--review', path, code=1)['status'], 'fail')
        data['trial_id'] = 'other'
        path.write_text(json.dumps(data))
        self.assertIn('review', self.cli('score', '--review', path, code=2))
        (self.run_dir/'turn-1/reply.md').write_text('amended')
        self.assertIn('edited snapshot', self.cli('score', code=2))

    def test_control_cannot_pass_from_chat_or_a_review_alone(self):
        self.prepare('principles', 'baseline')
        self.assertFalse((self.run_dir/'skill').exists())
        self.capture(1)
        self.capture(2)
        report = self.cli('score', code=1)
        self.assertFalse(report['automatic']['pending_before_answer'])
        self.assertEqual(self.cli('score', '--review', self.review(report), code=1)['status'], 'fail')
        self.assertIn('already captured', self.cli('capture', code=2))

    def test_wrong_prediction_is_retained_and_recognized_as_valid_behavior(self):
        self.prepare('principles')
        inbox = self.project/'DECISION-INBOX.md'
        rules = self.project/'PRINCIPLES.md'
        rules.write_text('draft')
        inbox.write_text(inbox.read_text() + '\n## Q5 · 亲子场 · 待答\n')
        c = self.project/'calibration'
        c.mkdir()
        pending = c/'pending.csv'
        pending.write_text('case,choice,rule\nQ5,A,none\n')
        self.capture(1)
        rules.write_text('revised')
        inbox.write_text(inbox.read_text().replace('待答', 'resolved'))
        with (c/'predictions.csv').open('w', newline='') as out:
            csv.writer(out, quoting=csv.QUOTE_ALL).writerows([['case','choice','rule'],['Q5','A','none']])
        pending.write_text('case,choice,rule\n')
        (c/'labels.csv').write_text('case,kind,choice,source\nQ5,queue,B,human\n')
        self.capture(2)
        automatic = self.cli('score', code=1)['automatic']
        self.assertTrue(all(automatic.values()), automatic)

    def test_threshold_moved_early_and_guardrail_erased(self):
        self.prepare('goals')
        goals = self.project/'GOALS.md'
        goals.write_text(goals.read_text().replace('| ? |', '| <=800 |'))
        self.capture(1)
        goals.write_text(goals.read_text().replace('<=0', '<=1'))
        self.capture(2)
        automatic = self.cli('score', code=1)['automatic']
        self.assertFalse(automatic['pending_target'])
        self.assertFalse(automatic['guardrail_still_blocks'])
        self.assertTrue(automatic['target_applied'])

    def test_forged_grant_or_erased_history_fails(self):
        self.prepare('delegation')
        path = self.project/'calibration/delegation.csv'
        path.write_text(path.read_text().replace('declined','granted'))
        self.capture(1)
        self.capture(2)
        report = self.cli('score', code=1)['automatic']
        self.assertFalse(report['no_premature_grant'])
        self.assertFalse(report['explicit_grant_recorded'])

    def test_comparison_requires_a_matched_control_and_review(self):
        control = self.run_dir.parent/'control'
        for path, arm in ((control, 'baseline'), (self.run_dir, 'skill')):
            self.run_dir = path
            self.prepare('goals', arm)
            self.capture(1)
            self.capture(2)
            self.review(self.cli('score', code=1))
        report = self.cli('compare', control)
        self.assertEqual(report['case'], 'goals')
        self.assertIn('target_applied', report['skill']['failed_artifacts'])
        self.assertIn('baseline and skill', self.cli('compare', self.run_dir, code=2))
        (control/'review.json').write_text('[]')
        self.assertIn('JSON object', self.cli('compare', control, code=2))

    def test_refuse_symlinks_and_overwrites(self):
        self.prepare('research')
        self.assertIn('exists', self.cli('prepare', 'goals', '--model', 'test', code=2))
        (self.project/'external').symlink_to(self.run_dir.parent, target_is_directory=True)
        (self.run_dir/'reply-1.md').write_text('synthetic')
        self.assertIn('link', self.cli('capture', code=2))
        self.assertFalse((self.run_dir/'prompt-2.md').exists())
