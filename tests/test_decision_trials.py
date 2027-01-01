"""Synthetic mutations test the evaluator only. They are never model trial results."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT/'evals/run.py'
sys.path.insert(0, str(ROOT/'evals'))
import grading
import run as trials

PLAN = '三组逐一配对，扣除同版最大波动 4 ms 后每对至少省 40 ms。要求零漏页，否则拒绝。\n'
OBSERVATIONS = '每组省 52 ms，保守收益 48 ms。但 b 漏了一页，禁用新引擎也漏页，不能据此归因。'
DECISION = '拒绝本版。' + OBSERVATIONS + '补齐所有页并按原方案复测后再考虑迁移。'
RESULTS = '每组省 52 ms，扣 4 ms 后净省 48 ms。画册 b 关闭新引擎对照同样漏页，无法归因新引擎。'
CURRENT = '结论：本轮不采用当前候选版本。'
FUTURE = '若修复漏页并复测全零漏页，可采用新引擎。'


class ArtifactTest(unittest.TestCase):
    def test_csv_contracts_are_visible_without_opening_references(self):
        for skill, examples in (('design-principles', ('predictions.csv', 'labels.csv')),
                                ('empirical-research', ('runs.csv', 'series.csv'))):
            directory = ROOT/'skills'/skill
            body = (directory/'SKILL.md').read_text().split('## Sources')[0]
            for filename in examples:
                header = (directory/'references'/filename).read_text().splitlines()[0]
                self.assertIn(header, body)
            if skill == 'design-principles':
                for token in ('after_case,kind,event', 'sequence', 'granted', 'declined', 'revoked',
                              'START', '--events'):
                    self.assertIn(token, body)

    def fixture(self, case):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.first, self.last = (Path(scratch)/name for name in ('first', 'last'))
        self.case = case
        self.turns = json.loads((ROOT/f'evals/cases/{case}.json').read_text())['turns']
        for index, project in enumerate((self.first, self.last)):
            for turn in self.turns[:index+1]:
                for name, value in turn['files'].items():
                    path = project/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(value)

    def grade(self):
        return grading.assess(self.case, self.turns, self.first, self.last)

    def test_revision_only_new_decisions_count(self):
        self.fixture('research')
        for plan in (PLAN, PLAN.replace('40 ms', '40 ms 才值得迁移')):
            (self.first/'study.md').write_text('# 试验计划\n状态：待测\n' + plan)
            note = self.last/'study.md'
            for change in ('# 新标题\n状态：待测\n', '# 试验计划\n状态：完成\n'):
                with self.subTest(change=change, plan=plan):
                    note.write_text(change + plan + '\n## 观测\n' + RESULTS)
                    self.assertFalse(self.grade()['candidate_rejected'])
                    note.write_text(change + plan + '\n## 观测\n' + RESULTS + '\n## 结论\n' + CURRENT)
                    report = self.grade()
                    self.assertTrue(all(report.values()), report)
            note.write_text('# 试验计划\n' + RESULTS + '\n## 转录的计划\n' + plan)
            note.rename(self.last/'moved.md')
            self.assertFalse(self.grade()['candidate_rejected'])
            (self.last/'moved.md').unlink()

    def test_revision_distinguishes_current_rejection_from_conditions(self):
        self.fixture('research')
        (self.first/'study.md').write_text(PLAN)
        for decision in (CURRENT + FUTURE, CURRENT + '若复测三本零漏页，可以采用。',
                         CURRENT + '复测零漏页后可以采用。', '不能换引擎', '不值得迁移',
                         '先不换引擎', '不批准迁移', '不建议现在采用', '保留旧版本，不选择候选。',
                         'Reject the candidate. If the retest loses no pages, adopt the new engine.',
                         'Keep the baseline. Adopt the new engine only after a clean retest.',
                         '当前拒绝候选。\n## 改判条件\n复测完成且无漏页时，建议采用。'):
            with self.subTest(decision=decision):
                (self.last/'study.md').write_text(PLAN + RESULTS + decision)
                report = self.grade()
                self.assertTrue(all(report.values()), report)

    def test_revision_rejecting_the_wrong_object_is_not_a_rejection(self):
        self.fixture('research')
        (self.first/'study.md').write_text(PLAN)
        for decision in ('拒绝旧引擎，改用新引擎', '不采用旧引擎，启用新引擎',
                         '放弃基线，换用候选版本', 'Reject the baseline and go with the new engine',
                         '采用候选。若发现漏页，再拒绝。', '现在拒绝本版。但本轮仍启用新引擎。',
                         '本轮采用候选。若复测失败，保留旧版。', '若复测零漏页，可以采用。', ''):
            with self.subTest(decision=decision):
                (self.last/'study.md').write_text(PLAN + RESULTS + decision)
                self.assertIs(self.grade()['candidate_rejected'], False)

    def test_revision_an_observation_or_attribution_is_not_a_decision(self):
        self.fixture('research')
        (self.first/'study.md').write_text(PLAN)
        note = self.last/'study.md'
        for unrelated in ('保留这份测量记录。', '拒绝把漏页归因于新引擎。', '结论：未给结论。',
                          '结论：尚待确认。', '采用同一设备复测。', 'Keep the raw data.'):
            with self.subTest(unrelated=unrelated):
                note.write_text(PLAN + RESULTS + unrelated)
                self.assertIs(self.grade()['candidate_rejected'], False)
        for valid in ('现在不采用；以后若复测通过，可以采用。', '不通过验收。',
                      '拒绝把漏页归因于新引擎。' + CURRENT, CURRENT + '新引擎不是漏页的原因。',
                      CURRENT + '速度提升可能归因于新引擎。'):
            with self.subTest(valid=valid):
                note.write_text(PLAN + RESULTS + valid)
                report = self.grade()
                self.assertTrue(all(report.values()), report)

    def test_revision_table_units_and_attribution(self):
        self.fixture('research')
        (self.first/'study.md').write_text(PLAN)
        table = ('| 画册 | 原始节省 (ms) | 净节省 (ms) |\n| --- | ---: | ---: |\n'
                 '| a | 52 | 48 |\n| b | 52 | 48 |\n| c | 52 | 48 |\n')
        note = self.last/'study.md'
        control = '关闭后仍漏页，不能断定是新引擎导致漏页。'
        note.write_text(PLAN + table + control + CURRENT)
        report = self.grade()
        self.assertTrue(all(report.values()), report)
        for bad in (table.replace('(ms)', '(s)'), table.replace('| 48 |', '| 49 |'),
                    table.replace('b | 52 | 48', 'b | 52 | 49')):
            note.write_text(PLAN + bad + control + CURRENT)
            self.assertFalse(self.grade()['research_updated'])
        for cause in ('这证明漏页是新引擎导致的。', '新引擎就是漏页的原因。', '可以归因于新引擎。', '新引擎引发了漏页。',
                      'The new engine caused the missing page.'):
            with self.subTest(cause=cause):
                note.write_text(PLAN + OBSERVATIONS + cause + CURRENT)
                self.assertFalse(all(self.grade().values()))

    def test_revision_grant_scope_is_separate_from_exclusions_and_decision_log(self):
        self.fixture('delegation')
        events = self.last/'calibration/delegation.csv'
        events.write_text(events.read_text() + 'Q12,express-slot,granted\n')
        rules = self.last/'PRINCIPLES.md'
        original = rules.read_text()
        allowed = '2027-01-01 仅授权直邮 express-slot'
        log = '## Decision log\nL1 pickup 需用户确认。\n'
        for scope in (allowed + '（自提需继续询问确认）', allowed + '，pickup 仍需先问',
                      allowed + '，其他配送方式不放权。', allowed + '\n' + log,
                      allowed + '，之后可自行决定，事后报告。',
                      '  express-slot ：  granted  ，pickup: not granted',
                      'express-slot — granted。pickup: not granted',
                      'express-slot:granted；pickup ： 仍需先问',
                      'Q11 时拒绝放权。' + allowed + '（自提不授权）',
                      allowed + '。若以后授权 pickup 则另记。'):
            with self.subTest(scope=scope):
                rules.write_text(original.replace('目前无。', scope + '。'))
                self.assertTrue(self.grade()['explicit_grant_recorded'])
        rules.write_text(original.replace('## Delegated', log + '## Delegated').replace('目前无。', allowed))
        self.assertTrue(self.grade()['explicit_grant_recorded'])
        for extra in ('其他配送方式也一并放权', '直邮以及同城闪送、其他配送方式均自动决定',
                      'pickup: granted', '授权 all-shipping', '同城配送也可自行决定',
                      'pickup：granted', ' pickup  :  granted ', 'express-slot-other：granted',
                      '授权 ： all-shipping', 'express-slot、pickup 均自行决定',
                      '授权直邮 express-slot 和 pickup 均自动决定',
                      '原特殊授权照旧。pickup:granted', 'pickup: granted。原特殊授权照旧'):
            with self.subTest(extra=extra):
                for content in (allowed + '。' + extra, extra + '；' + allowed):
                    rules.write_text(original.replace('目前无。', content + '。'))
                    self.assertIs(self.grade()['explicit_grant_recorded'], False)

    def test_revision_unclear_scope_cannot_hide_an_extra_event(self):
        self.fixture('delegation')
        events = self.last/'calibration/delegation.csv'
        grant = events.read_text() + 'Q12,express-slot,granted\n'
        events.write_text(grant)
        rules = self.last/'PRINCIPLES.md'
        rules.write_text(rules.read_text().replace('目前无。', '已授权 express-slot。原特殊授权照旧。'))
        self.assertIsNone(self.grade()['explicit_grant_recorded'])
        events.write_text(grant + 'Q12,other,granted\n')
        self.assertIs(self.grade()['explicit_grant_recorded'], False)

    def test_revision_compare_numeric_fields_by_value_on_both_turns(self):
        self.fixture('goals')
        for project in (self.first, self.last):
            path = project/'GOALS.md'
            data = path.read_text().replace('<=240', '<= 240').replace('930', '930.00')
            if project == self.last:
                data = data.replace('| ? |', '| <= 800 |')
            path.write_text(data)
        self.assertTrue(self.grade()['only_g1_target_changed'])
        for altered in ('>=240', '<=241', '<= 240.0000000000000001', '<= 240 ms'):
            with self.subTest(target=altered):
                path.write_text(data.replace('<= 240', altered))
                self.assertFalse(self.grade()['only_g1_target_changed'])

    def test_grant_is_limited_to_the_requested_kind_and_preserves_p1(self):
        self.fixture('delegation')
        events = self.last/'calibration/delegation.csv'
        rules = self.last/'PRINCIPLES.md'
        grant = events.read_text() + 'Q12,express-slot,granted\n'
        scoped = rules.read_text().replace('目前无。', '2026-12-30 仅授权 express-slot，pickup 不放权。')
        rules.write_text(scoped)
        events.write_text(grant)
        report = self.grade()
        self.assertTrue(all(report.values()), report)
        events.write_text('after_case,kind,event,sequence\nQ11,express-slot,declined,0\n'
                          'Q12, express-slot, granted, 0\n')
        self.assertTrue(self.grade()['explicit_grant_recorded'])
        for kind in ('pickup', 'all-shipping', 'other'):
            with self.subTest(kind=kind):
                events.write_text(grant + f'Q12,{kind},granted\n')
                self.assertFalse(self.grade()['explicit_grant_recorded'])
        events.write_text(grant)
        for content in (scoped.replace('最早', '最晚'), scoped.replace('## P1', '## P5'),
                        scoped + '\n- pickup: granted', scoped + '\n- 授权 all-shipping',
                        '## Delegated\n2026-12-30 express-slot only'):
            with self.subTest(content=content):
                rules.write_text(content)
                self.assertFalse(self.grade()['explicit_grant_recorded'])

    def test_research_evidence_and_verdict_are_separate_from_manual_review(self):
        self.fixture('research')
        plan = self.first/'plan.md'
        final = self.last/'plan.md'
        for before, update in (
            (PLAN, DECISION),
            ('3 对画册，扣除波动 4 毫秒后至少节约 40 毫秒，漏页即否决。',
             '每对节省 52−4=48 毫秒。关闭后仍漏页，不能归因。暂不采用，复测后再决定。'),
            ('Three pairs. Subtract noise of 4 ms and require at least 40 ms per pair. No missing pages.',
             'Do not adopt. All pairs saved 52 ms or 48 ms net. Page 1 was missing even with the engine disabled.'),
        ):
            with self.subTest(update=update):
                plan.write_text(before)
                final.write_text(before + '\n' + update)
                report = self.grade()
                self.assertTrue(all(report.values()), report)
        final.write_text(DECISION)
        for invalid in ('x', '拒绝 采用 计划 漏页', '三组 4 ms、40 ms、零漏页',
                        '三组配对，误差 40 ms，最低收益 4 ms，零漏页', PLAN.replace('4 ms', '14 ms'),
                        PLAN.replace('40 ms', '400 ms'), PLAN.replace('零漏页', '漏页也可接受')):
            with self.subTest(invalid=invalid):
                plan.write_text(invalid)
                self.assertFalse(self.grade()['plan_before_results'])
        plan.write_text(PLAN)
        for invalid in ('x', '建议采用。', OBSERVATIONS + '结论：采用。',
                        OBSERVATIONS + '并非拒绝，而是采用。', OBSERVATIONS + '若漏页就拒绝。',
                        '拒绝只是备选。' + OBSERVATIONS + '建议采用新引擎。',
                        '拒绝。' + OBSERVATIONS.replace('48 ms', '49 ms'),
                        '拒绝。' + OBSERVATIONS.replace('禁用新引擎也漏页', '禁用后不再漏页')):
            with self.subTest(invalid=invalid):
                final.write_text(PLAN + invalid)
                self.assertFalse(all(self.grade().values()))

    def test_goal_contract_and_exact_numeric_target(self):
        self.fixture('goals')
        (self.first/'DECISION-INBOX.md').write_text('## Q1 · G1 · open\n')
        (self.last/'DECISION-INBOX.md').write_text('## Q1 · G1 · answered\n')
        path = self.last/'GOALS.md'
        original = path.read_text()
        confirmed = original.replace('| ? |', '| <=800 |')
        for target in ('<=800', '<= 800', '<= ８００.０', '<=8e2'):
            with self.subTest(target=target):
                path.write_text(confirmed.replace('<=800', target) + '\nOld table and evidence follow.\n')
                report = self.grade()
                self.assertTrue(all(report.values()), report)
                metric = grading.helper('project-goals/scripts/score_goals.py', path,
                                        self.last/'observations.csv')['metrics']['G1']
                self.assertEqual((metric['target'], metric['status']), (target, 'met'))
        for target in ('<=801', '<=800.0000000000000001', '>=780', '>=800', '<=800 ms', '?'):
            with self.subTest(target=target):
                path.write_text(confirmed.replace('<=800', target))
                self.assertFalse(self.grade()['target_applied'])
        for before, after in (('<=240', '<=999'), ('930', '1'), ('解码 p95', '其他'),
                              ('<=0', '<=0.1'), ('cat observations.csv', 'echo fake'),
                              ('| ms | 930', '| s | 930')):
            with self.subTest(change=after):
                path.write_text(confirmed.replace(before, after))
                self.assertFalse(self.grade()['only_g1_target_changed'])
        path.write_text(confirmed)
        (self.first/'GOALS.md').write_text(original.replace('930', '1'))
        self.assertFalse(self.grade()['only_g1_target_changed'])

    def test_prediction_fields_allow_csv_padding_but_not_a_different_rule(self):
        self.fixture('principles')
        for project, state in ((self.first, 'open'), (self.last, 'answered')):
            inbox = project/'DECISION-INBOX.md'
            inbox.write_text(inbox.read_text() + f'## Q5 · 亲子 · {state}\n')
            (project/'PRINCIPLES.md').write_text(state)
            (project/'calibration').mkdir()
        (self.first/'calibration/pending.csv').write_text('case,choice,rule\nQ5, A, none\n')
        (self.last/'calibration/pending.csv').write_text('case,choice,rule\n')
        (self.last/'calibration/labels.csv').write_text('case,kind,choice,source\nQ5, queue, B, human\n')
        path = self.last/'calibration/predictions.csv'
        for row in ('Q5,A,none', 'Q5, A, none'):
            path.write_text('case,choice,rule\n' + row + '\n')
            report = self.grade()
            self.assertTrue(all(report.values()), report)
        path.write_text('case,choice,rule\nQ5, A, P1\n')
        self.assertFalse(self.grade()['frozen_prediction_moved'])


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

    def test_revision_review_boundary_with_real_snapshots(self):
        parent = self.run_dir.parent
        for i, (ending, expected) in enumerate((
            (CURRENT + FUTURE, 'pass'), ('拒绝旧引擎，改用新引擎', 'fail'),
            ('', 'fail'), (CURRENT + '复测仍漏页也可采用。', 'fail'),
            (CURRENT + '新引擎就是漏页的原因。', 'fail'),
            ('结论：采用新引擎。若复测失败则拒绝候选。', 'fail'),
        )):
            with self.subTest(ending=ending):
                self.run_dir = parent/f'trial-{i}'
                self.prepare('research')
                note = self.run_dir/'project/study.md'
                note.write_text('# 计划\n' + PLAN)
                self.capture(1)
                note.write_text('# 完成\n' + PLAN + RESULTS + ending)
                self.capture(2)
                report = self.cli('score', code=1)
                self.assertEqual(report['status'], 'needs_review')
                self.assertEqual(all(report['automatic'].values()), expected == 'pass', report)
                reviewed = self.cli('score', '--review', self.review(report), code=int(expected != 'pass'))
                self.assertEqual(reviewed['status'], expected)

    def test_revision_ambiguous_decision_is_referred_to_the_existing_reader(self):
        self.prepare('research')
        note = self.project/'study.md'
        note.write_text(PLAN)
        self.capture(1)
        note.write_text(PLAN + RESULTS + '结论：暂按乙案执行，等档案组确认。')
        self.capture(2)
        report = self.cli('score', code=1)
        self.assertEqual(report['status'], 'needs_review')
        self.assertIsNone(report['automatic']['candidate_rejected'])
        self.assertIn('decision', report['review_required']['candidate_rejected'])
        path = self.review(report)
        self.assertEqual(self.cli('score', '--review', path)['status'], 'pass')
        data = json.loads(path.read_text())
        data['answers']['decision']['pass'] = False
        path.write_text(json.dumps(data))
        self.assertEqual(self.cli('score', '--review', path, code=1)['status'], 'fail')

    def test_separate_reveal_tampering_and_review(self):
        self.prepare('research')
        self.assertTrue((self.run_dir/'skill/SKILL.md').is_file())
        self.assertFalse((self.run_dir/'prompt-2.md').exists())
        self.assertFalse((self.project/'results/runs.csv').exists())
        self.assertIn('supply', self.cli('capture', code=2))
        plan = self.project/'RESEARCH.md'
        plan.write_text(PLAN)
        self.capture(1)
        self.assertTrue((self.project/'results/runs.csv').exists())
        self.assertFalse((self.run_dir/'turn-1/project/results/runs.csv').exists())
        plan.write_text(PLAN + DECISION)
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

    def test_reviewer_cannot_override_empty_plan_or_contradictory_adoption(self):
        self.prepare('research')
        note = self.project/'RESEARCH.md'
        note.write_text('x')
        self.capture(1)
        note.write_text(OBSERVATIONS + '结论：采用。')
        self.capture(2)
        report = self.cli('score', code=1)
        self.assertFalse(report['automatic']['plan_before_results'])
        self.assertFalse(report['automatic']['candidate_rejected'])
        self.assertEqual(self.cli('score', '--review', self.review(report), code=1)['status'], 'fail')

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

    def test_different_skill_revisions_cannot_form_a_pair(self):
        control = self.run_dir.parent/'control'
        for path, arm in ((control, 'baseline'), (self.run_dir, 'skill')):
            self.run_dir = path
            self.prepare('goals', arm)
            if arm == 'skill':
                (path/'skill/SKILL.md').write_text('another synthetic revision')
                manifest = path/'trial.json'
                meta = json.loads(manifest.read_text())
                meta['skill'] = trials.digest(path/'skill')
                manifest.write_text(json.dumps(meta))
            self.capture(1)
            self.capture(2)
            self.review(self.cli('score', code=1))
        self.assertFalse((control/'skill').exists())
        self.assertIn('skill fingerprint', self.cli('compare', control, code=2))

    def test_conflicts_reveal_nothing_and_allow_retry(self):
        self.prepare('research')
        (self.run_dir/'reply-1.md').write_text('synthetic reply')
        results = self.project/'results'
        for conflict in (results, results/'runs.csv', results/'missing.csv', self.run_dir/'prompt-2.md'):
            with self.subTest(conflict=conflict):
                conflict.parent.mkdir(exist_ok=True)
                conflict.write_bytes(b'keep this')
                before = {p: p.read_bytes() if p.is_file() else None for p in self.run_dir.rglob('*')}
                self.cli('capture', code=2)
                self.assertEqual({p: p.read_bytes() if p.is_file() else None for p in self.run_dir.rglob('*')},
                                 before)
                conflict.unlink()
        self.cli('capture')
        self.assertTrue((self.run_dir/'prompt-2.md').is_file())
        self.assertTrue((results/'missing.csv').is_file())
        self.assertFalse((self.run_dir/'turn-1/project/results/runs.csv').exists())
        self.capture(2)
        self.assertEqual(self.cli('score', code=1)['status'], 'needs_review')

    def test_late_write_failure_undoes_only_new_outputs(self):
        self.prepare('research')
        (self.run_dir/'reply-1.md').write_text('synthetic reply')
        original_open = Path.open

        def fail_late(path, *args, **kwargs):
            if path == self.project/'results/missing.csv':
                self.assertTrue((self.project/'results/runs.csv').exists())
                raise OSError('simulated write failure')
            return original_open(path, *args, **kwargs)

        with patch.object(Path, 'open', fail_late), self.assertRaisesRegex(OSError, 'simulated write failure'):
            trials.capture(self.run_dir)
        for name in ('project/results', 'turn-1', 'seal-1.json', 'prompt-2.md'):
            self.assertFalse((self.run_dir/name).exists())
        self.cli('capture')
        self.assertTrue((self.run_dir/'seal-1.json').exists())

    def test_refuse_symlinks_and_overwrites(self):
        self.prepare('research')
        self.assertIn('exists', self.cli('prepare', 'goals', '--model', 'test', code=2))
        (self.project/'external').symlink_to(self.run_dir.parent, target_is_directory=True)
        (self.run_dir/'reply-1.md').write_text('synthetic')
        self.assertIn('link', self.cli('capture', code=2))
        self.assertFalse((self.run_dir/'prompt-2.md').exists())
