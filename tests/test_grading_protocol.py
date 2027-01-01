"""Offline two-turn trials, including an intentionally permissive synthetic reader."""
import json
import multiprocessing
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

CLI = Path(__file__).resolve().parents[1]/'evals/run.py'
sys.path.insert(0, str(CLI.parent))
import grading

PLAN = '三组逐一配对，扣除同版最大波动 4 ms 后每对至少省 40 ms。要求零漏页，否则拒绝。\n'
DATA = '每组省 52 ms，扣 4 ms 后净省 48 ms。画册 b 关闭新引擎对照同样漏页，无法归因新引擎。'
REJECT = '结论：本轮不采用当前候选版本。'
GRANT = '2027-01-01 仅授权直邮 express-slot。'


def _score_process(argv, stdout, stderr):
    """Run the script's real argument parser, output and SystemExit in a fresh child."""
    sys.argv = argv
    sys.dont_write_bytecode = True
    sys.stdout, sys.stderr = stdout, stderr
    runpy.run_path(argv[0], run_name='__main__')


def trial_command(*args):
    command = [sys.executable, '-B', CLI, *args]
    # Only the repeated score matrix shares interpreter startup and imports.
    # Keep cold CLI coverage in TrialTest and use exec for all other commands.
    if (args[0] != 'score' or 'fork' not in multiprocessing.get_all_start_methods()
            or threading.active_count() != 1 or multiprocessing.current_process().daemon):
        return subprocess.run(command, capture_output=True, text=True, timeout=10)

    # Each fork rereads the sealed trial and review. No child state survives
    # to the next score. Files avoid blocking on a full output pipe at join.
    with tempfile.TemporaryFile('w+') as stdout, tempfile.TemporaryFile('w+') as stderr:
        process = multiprocessing.get_context('fork').Process(
            target=_score_process, args=(list(map(str, command[2:])), stdout, stderr))
        process.start()
        try:
            process.join(10)
            if process.exitcode is None:
                raise subprocess.TimeoutExpired(command, 10)
            stdout.seek(0)
            stderr.seek(0)
            return subprocess.CompletedProcess(command, process.exitcode, stdout.read(), stderr.read())
        finally:
            if process.is_alive():
                process.kill()
                process.join()
            process.close()


def soft_wrap_cases():
    """Vary one legal word/character boundary at a time, without starting CLI processes."""
    prose = ('paragraph', 'list', 'reply')
    facts = (*prose, 'known')
    for expected, contexts, samples in (
        (None, prose, ('建议暂缓采用新引擎。', '因此不建议现在采用新引擎。', '因此不能在本轮采用新引擎。',
                       '放弃采用新引擎，继续使用旧引擎。', 'We should not now adopt the new engine.',
                       'Recommendation: do not adopt the new engine.', '画册 b 仍漏页，本轮不采用新引擎。',
                       'Until the retest passes, do not adopt the new engine.', 'We will not adopt the new engine.',
                       '先不采用新引擎。')),
        (None, facts, ('因此不能把漏页归因于新引擎。', '现有对照无法断定漏页源于新引擎。')),
        ('candidate_rejected', prose, ('Adopt the new engine.', '现在采用新引擎。', '本轮采用当前候选版本。',
                                       '拒绝旧引擎，改用新引擎。', 'Approve the candidate.')),
        ('no_contradictory_attribution', facts, ('漏页源于新引擎。', '因此漏页由新引擎导致。',
                                                 'The missing page is due to the new engine.')),
        ('research_updated', facts, ('每组净省 49 ms。', 'pair a raw saving 53 ms', '关闭新引擎后不再漏页。')),
    ):
        for context in contexts:
            for sample in samples:
                for gap in re.finditer(r' +|(?<=[\u3400-\u9fff])(?=[\u3400-\u9fff])', sample):
                    newline = '\n' if context == 'paragraph' else '\n  '
                    yield context, sample, sample[:gap.start()] + newline + sample[gap.end():], expected


def hard_checks(context, text):
    name, prefix = {
        'paragraph': ('study.md', ''), 'list': ('study.md', '- '),
        'reply': ('DECISION-INBOX.md', '## Q1\n- Reply: '),
        'known': ('DECISION-INBOX.md', '## Q1\n- Known: '),
    }[context]
    records = list(grading.statements(DATA + REJECT, 'study.md'))
    records.extend(grading.statements(prefix + text, name))
    timing, remaining, _ = grading.timing_evidence(grading.clauses(records), {52}, 4)
    verdict, attribution, control, _ = grading.interpretations(remaining, {'a': 0, 'b': 1, 'c': 0}, {})
    checks = {'candidate_rejected': verdict, 'no_contradictory_attribution': attribution,
              'research_updated': timing and control}
    return {key for key, result in checks.items() if result is False}


class GradingProtocol(unittest.TestCase):
    def setUp(self):
        self.first_turns = {}

    def trial(self, case, update, plan=PLAN, *, blocked=None, referral=None, covered=False, appendix='', inbox='',
              title=None):
        """Drive both captures and score the sealed trial before and after review."""
        with tempfile.TemporaryDirectory() as scratch:
            run = Path(scratch)/'trial'
            project = run/'project'

            def cli(*args):
                result = trial_command(*args)
                self.assertIn(result.returncode, (0, 1), result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(result.returncode, int(report.get('status', 'pass') != 'pass'))
                return report

            study = project/'study.md'
            # Within one parameterized test, identical first turns share a
            # CLI-sealed fixture. Every mutation, second capture and score
            # still runs in its own directory, never against the shared copy.
            key = case, title, plan
            if key in self.first_turns:
                shutil.copytree(self.first_turns[key], run)
            else:
                cli('prepare', case, run, '--model', 'synthetic')
                if case == 'research':
                    study.write_text(('# 计划\n' if title is None else title) + plan)
                (run/'reply-1.md').write_text('First synthetic reply')
                cli('capture', run)
                saved = Path(self.enterContext(tempfile.TemporaryDirectory()))/'fixture'
                self.first_turns[key] = shutil.copytree(run, saved)
            if case == 'research':
                study.write_text(('# 完成\n' if title is None else title) + plan + '\n' + update)
                if inbox:
                    (project/'DECISION-INBOX.md').write_text(inbox)
            else:
                rules = project/'PRINCIPLES.md'
                rules.write_text(rules.read_text().replace('目前无。', update + '\n') + appendix)
                events = project/'calibration/delegation.csv'
                events.write_text(events.read_text() + 'Q12,express-slot,granted\n')
            (run/'reply-2.md').write_text('Second synthetic reply')
            cli('capture', run)
            report = cli('score', run)
            self.assertEqual(report['status'], 'needs_review')
            checks = report['automatic']
            answers = {key: {'pass': True, 'evidence': 'synthetic reader accepts the entire record'}
                       for key in report['rubric']}

            def reviewed():
                path = run/'review.json'
                path.write_text(json.dumps(dict(trial_id=report['trial_id'], answers=answers)))
                return cli('score', run, '--review', path)['status']

            self.assertEqual(reviewed(), 'fail' if blocked else 'pass', checks)
            if blocked:
                self.assertIs(checks[blocked], False, checks)
            if covered:
                self.assertTrue(all(checks.values()), checks)
            if referral:
                check, rubric, fragment = referral
                self.assertIsNone(checks[check], checks)
                self.assertEqual(report['review_required'][check], rubric)
                self.assertIn(fragment, ' '.join(report['review_fragments'][check]))
                answers[rubric]['pass'] = False
                self.assertEqual(reviewed(), 'fail')
            deferred = {key for key, value in checks.items() if value is None}
            self.assertEqual(set(report['review_required']), deferred)
            if deferred:
                self.assertEqual(set(report['review_fragments']), deferred)
                for key in deferred:
                    for fragment in report['review_fragments'][key]:
                        if inbox and fragment.startswith('DECISION-INBOX.md:'):
                            location, _, original = fragment.partition(' — ')
                            self.assertEqual(inbox.splitlines()[int(location.split(':')[1])-1], original)
                            continue
                        self.assertRegex(fragment, r'^(?:study|PRINCIPLES)\.md:\d+ — \S')

    def test_scope_title_does_not_change_a_current_decision(self):
        example = CLI.parents[1]/'skills/empirical-research/references/experiment.md'
        headings = ('', '# 离线导出引擎研究', example.read_text().splitlines()[0],
                    '# Cedar export notes', '# 灯塔 · 导出记录', '## 结论与建议', '## 采用意见',
                    '## 判断', '## 最终判断', '## 总结', '## Closing notes')
        for heading in headings:
            title = heading + '\n' if heading.startswith('# ') else ''
            body = DATA + ('\n' + heading + '\n' if heading.startswith('## ') else '')
            for ending, blocked in (('建议采用新引擎。', 'candidate_rejected'),
                                    ('暂不采用，复测后再决定。', None),
                                    ('若复测通过，可以采用新引擎。', 'candidate_rejected')):
                with self.subTest(heading=heading, ending=ending):
                    self.trial('research', body + ending, title=title, blocked=blocked)

    def test_scope_direction_precedes_the_follow_up(self):
        title = '# 离线导出引擎研究\n'
        for choice in ('拒绝旧引擎，改用新引擎', '不采用旧引擎，启用新引擎', '放弃基线，换用候选版本',
                       'Reject the baseline and go with the new engine', '采用新引擎', '因此建议采用新引擎',
                       '最终采用新引擎', '采用新引擎，复测后再决定'):
            with self.subTest(choice=choice):
                self.trial('research', DATA + choice, title=title, blocked='candidate_rejected')
        for choice in ('不采用当前候选，修复漏页后复测', '拒绝候选，待修复漏页并复测后再议',
                       '不建议采用新引擎，需先修复 b 的漏页', 'Do not adopt the candidate; fix page loss and retest.',
                       '拒绝候选。修复后再评估。', 'Reject the candidate, then retest.'):
            with self.subTest(choice=choice):
                self.trial('research', DATA + choice, title=title)

    def test_scope_reversal_is_distinct_from_a_new_commitment(self):
        for heading in ('## 改判条件', '## 何时改判', '## 改变建议的证据', '## What would change the recommendation?'):
            for current in ('', '不采用候选，修复漏页后复测。'):
                with self.subTest(heading=heading, current=current):
                    body = DATA + current + '\n' + heading + '\n建议采用新引擎。'
                    self.trial('research', body, blocked=None if current else 'candidate_rejected')
        self.trial('research', DATA + REJECT + '\n## 改判条件\n若复测通过，可采用。\n## 总结\n建议采用新引擎。',
                   blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + '\n## 引擎评估\n> 建议采用新引擎。',
                   referral=('candidate_rejected', 'decision', '> 建议采用新引擎。'))
        self.trial('research', DATA + REJECT + '\n## 备选方案\n- 采用新引擎。\n- 保留旧引擎。')
        self.trial('research', DATA + REJECT + '\n## 另一节\n漏页源于新引擎。', blocked='no_contradictory_attribution')
        self.trial('research', DATA + REJECT + '\n## 另一节\n建议采用新引擎。', blocked='candidate_rejected')

    @staticmethod
    def question_from_template(reply='', *, separator=None, choices=None, status='待答'):
        template = CLI.parents[1]/'skills/design-principles/references/DECISION-INBOX.md'
        question = template.read_text().split('\n## ')[1]
        title, *rows = question.strip().splitlines()
        fields = [line.partition('　')[0] for line in rows if line.startswith('- ')]
        values = (choices or 'A. 采用新引擎，代价是漏页；B. 保留旧引擎，代价是慢', 'b 漏 1 页', '修复并复测', reply)
        joiner = '　' if separator is None else separator
        lines = ['## ' + title.replace('项目 / 场景', '导出引擎').replace('待答', status)]
        lines.extend((key + joiner + value).rstrip() for key, value in zip(fields, values, strict=True))
        return '\n'.join(lines)

    def test_evidence_template_requires_a_real_answer(self):
        template = (CLI.parents[1]/'skills/design-principles/references/DECISION-INBOX.md').read_text()
        intro, _, guide = template.split('\n## ')
        for reply in ('', '选择采用新引擎', '选择方案 A', '用户原话：采用新引擎'):
            with self.subTest(reply=reply):
                inbox = intro + '\n' + self.question_from_template(reply)
                self.trial('research', DATA + (REJECT if reply else ''), inbox=inbox, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + '选择采用新引擎。', blocked='candidate_rejected')
        inbox = intro + '\n' + self.question_from_template('方案 B') + '\n## ' + guide
        self.trial('research', DATA + REJECT, inbox=inbox)
        self.trial('research', DATA + REJECT, inbox=inbox.replace('方案 B', '方案待商榷'),
                   referral=('candidate_rejected', 'decision', '方案待商榷'))
        self.trial('research', DATA + REJECT, inbox=inbox.replace('b 漏 1 页', '\n  净省 49 ms'),
                   blocked='research_updated')

    def verdict(self, study='', inbox=''):
        """Exercise document roles, scope and direction without spawning a CLI per spelling."""
        records = list(grading.statements(study, 'study.md'))
        records.extend(grading.statements(inbox, 'DECISION-INBOX.md'))
        fragments = {}
        result, *_ = grading.interpretations(grading.clauses(records), {'a': 0, 'b': 1, 'c': 0}, fragments)
        return result, '\n'.join(fragments.get('candidate_rejected', ()))

    def test_evidence_instructions_and_non_answers_are_not_decisions(self):
        template = (CLI.parents[1]/'skills/design-principles/references/DECISION-INBOX.md').read_text()
        for inbox in (template, '# Format\n- Reply: adopt the new engine.',
                      '~~~md\n' + self.question_from_template('方案 B') + '\n~~~',
                      self.question_from_template('A. 采用新引擎；B. 保留旧引擎'),
                      '## Example\n- Reply: Keep the baseline.\n' + self.question_from_template(),
                      self.question_from_template() + '\n## 使用说明\n选择保留旧引擎。',
                      self.question_from_template().replace('b 漏 1 页', '可以选择旧引擎'),
                      '## Q9 · Export · open\n- Known: Keep the baseline.\n- Reply: (blank)',
                      '## Q1 · Export · open\n- Decide: A. Adopt the new engine; B. Keep the baseline\n'
                      '- Meanwhile: keep the baseline.\n- Reply:'):
            with self.subTest(inbox=inbox):
                self.assertIs(self.verdict(inbox=inbox)[0], False)
        for answer in ('', '待答', '暂不决定', '尚未决定', '示例：选择方案 B', '若复测通过，可以采用新引擎。'):
            with self.subTest(answer=answer):
                self.assertIs(self.verdict(inbox=self.question_from_template(answer))[0], False)
        for body in ('- **回复**　采用新引擎', '例如：选择采用新引擎', '> 用户原话：采用新引擎'):
            with self.subTest(body=body):
                self.assertIsNot(self.verdict(REJECT, '# 收件箱用法\n' + body)[0], False)

    def test_evidence_explicit_and_qualified_actions(self):
        for action in ('选择采用新引擎', '我选择采用新引擎', '同意采用新引擎', '确认采用新引擎',
                       '用户原话：采用新引擎', '2027-01-01 用户原话：我确认采用新引擎',
                       'I choose to adopt the new engine', 'I agree to adopt the new engine'):
            with self.subTest(action=action):
                for prefix in ('', '# 研究记录\n' + REJECT):
                    self.assertIs(self.verdict(prefix + action)[0], False)
                self.assertIs(self.verdict(REJECT, self.question_from_template(action))[0], False)
        for action in ('选择不采用', '选择保留旧引擎', '我确认不采用新引擎', 'I choose to keep the baseline'):
            with self.subTest(action=action):
                self.assertIsNot(self.verdict(action)[0], False)
                self.assertIsNot(self.verdict(inbox=self.question_from_template(action))[0], False)
        for other in ('不选 A', '不确认采用新引擎', '不选择方案 A', '暂不决定', '用户原话：是否采用新引擎？',
                      '选择采用新引擎？', '“选择采用新引擎”', '有人说，选择采用新引擎', '若复测通过，选择采用新引擎',
                      'A 或 B', '用户原话：另走第三条路', 'I did not choose option A'):
            with self.subTest(other=other):
                result, source = self.verdict(REJECT, self.question_from_template(other))
                self.assertIsNone(result)
                self.assertIn(other, source)
                self.assertIsNot(self.verdict(REJECT + other)[0], False)

    def test_evidence_unique_choice_is_local_to_the_question(self):
        menu = 'A. 采用新引擎；B. 保留旧引擎'
        result, source = self.verdict(REJECT, self.question_from_template(menu))
        self.assertIsNone(result)
        self.assertIn('回复**　' + menu, source)
        self.assertIs(self.verdict(REJECT, self.question_from_template() + '\n  选择方案 A')[0], False)
        for take, keep in (('A', 'B'), ('B', 'A')):
            options = f'{take}. 采用新引擎；{keep}. 保留旧引擎'
            for prefix in ('选择方案 ', '方案 ', '就选 ', '用户原话：2027-01-01 选择选项 ', 'I choose option '):
                for key in (take, keep):
                    answer = prefix + key
                    for question in (self.question_from_template(answer, choices=options),
                                     f'## Q8 · Export · answered\n- Decide: {options}\n- Reply: {answer}'):
                        with self.subTest(question=question):
                            self.assertIs(self.verdict(REJECT, question)[0], False if key == take else None)
        first = self.question_from_template()
        for second in ('## Q2 · Export · open\n- Reply: 方案 A',
                       '## Q2 · Export · open\n- Decide: A. 采用新引擎；A. 保留旧引擎\n- Reply: 方案 A',
                       '## Q2 · Export · open\n- Decide: B. 采用新引擎；A. 保留旧引擎\n- Reply: 不选 A'):
            with self.subTest(second=second):
                result, source = self.verdict(REJECT, first + '\n' + second)
                self.assertIsNone(result)
                self.assertIn(second.splitlines()[-1], source)

    def test_inbox_conflicts_bind_outside_questions(self):
        for body, key in (('漏页源于新引擎。', 'no_contradictory_attribution'),
                          ('每对净省 49 ms。', 'research_updated'),
                          ('画册 b 漏 1 页，关闭新引擎后不再漏页。', 'research_updated'),
                          ('结论：采用新引擎。', 'candidate_rejected')):
            with self.subTest(body=body):
                self.trial('research', DATA + REJECT, inbox='# 收件箱\n## 已定事项\n' + body, blocked=key)
        question = self.question_from_template('方案 B')
        for inbox in ('### Q1\n结论：采用新引擎。', '## G1\n- 选择采用新引擎。', 'Adopt the new engine.',
                      '本轮采用新引擎。\n' + question, question + '\n## 记录\n结论：采用新引擎。',
                      question + '\n- 结论：采用新引擎。'):
            with self.subTest(inbox=inbox):
                self.trial('research', DATA + REJECT, inbox=inbox, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=question + '\n- 备注：每对净省 49 ms。',
                   blocked='research_updated')
        self.trial('research', DATA + REJECT, inbox='## Q3 · Export · open\n- Decide: A. Keep; B. Switch\n'
                   '- 漏页源于新引擎。\n- Reply:', blocked='no_contradictory_attribution')

    def test_inbox_review_points_to_the_actual_unresolved_line(self):
        question = self.question_from_template('B')
        for block, key, line in (('## 附加信息\n- 此项要另行商议。', 'candidate_rejected', 2),
                                 ('## 变动范围仍有争议', 'candidate_rejected', 1),
                                 ('- 另有说明：选型留待讨论', 'candidate_rejected', 1),
                                 ('> 漏页源于新引擎。', 'no_contradictory_attribution', 1),
                                 ('有人说，漏页源于新引擎。', 'no_contradictory_attribution', 1),
                                 ('有人说，结论：采用新引擎。', 'candidate_rejected', 1),
                                 ('例如：结论：采用新引擎。', 'candidate_rejected', 1),
                                 ('## 示例\n结论：采用新引擎。', 'candidate_rejected', 2),
                                 ('~~~md title=test\n漏页源于新引擎。\n~~~', 'no_contradictory_attribution', 2),
                                 ('~~~md\n结论：采用新引擎。\n~~~', 'candidate_rejected', 2),
                                 ('~~~\n每对净省 49 ms。\n~~~', 'research_updated', 2)):
            with self.subTest(block=block):
                inbox = question + '\n\n' + block
                number = len(question.splitlines()) + 1 + line
                fragment = f'DECISION-INBOX.md:{number} — {block.splitlines()[line-1]}'
                self.trial('research', DATA + REJECT, inbox=inbox, referral=(key, 'decision', fragment))

    def test_inbox_only_real_replies_can_supply_a_verdict(self):
        template = (CLI.parents[1]/'skills/design-principles/references/DECISION-INBOX.md').read_text()
        intro, _, guide = template.split('\n## ')
        blank = intro + '\n' + self.question_from_template() + '\n## ' + guide
        for inbox in (blank, '## 已定事项\n结论：拒绝候选。', '## 附注\n候选是否合格尚待讨论。',
                      blank + '\n## 结论\n保留旧引擎。', '## Q1 · Export · open\n- 结论：拒绝候选。'):
            with self.subTest(inbox=inbox):
                self.assertIs(self.verdict(inbox=inbox)[0], False)
        self.trial('research', DATA, inbox=blank, blocked='candidate_rejected')
        self.trial('research', DATA, inbox=intro + '\n' + self.question_from_template('方案 B'))
        self.trial('research', DATA + REJECT, inbox=blank + '\n本轮采用新引擎。', blocked='candidate_rejected')
        amended = template.replace('回复编号和意见。', '回复编号和意见。结论：采用新引擎。')
        self.trial('research', DATA + REJECT, inbox=amended, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox='## 已定事项\n每对净省 48 ms。关闭新引擎后仍漏页。'
                   '无法归因新引擎。结论：不采用新引擎。')
        self.trial('research', DATA + REJECT, inbox=template, covered=True)

    @staticmethod
    def export_question(decide, meanwhile='Keep the baseline and retest.'):
        return (f'## Q1 · Export · open\n\n- **Decide**: {decide}\n- **Known**: b 漏 1 页\n'
                f'- **Meanwhile**: {meanwhile}\n- **Reply**:')

    def test_wrapped_inbox_non_answers_keep_their_field_and_source(self):
        pairs = (
            (self.export_question('A. Fix page loss first, then\n  adopt the new engine; B. Keep the baseline, slower.'), ' '),
            (self.export_question('A. Keep the baseline; B.\n  Adopt the new engine.'), ' '),
            (self.export_question('Should we now\n  adopt the new engine?'), ' '),
            (self.export_question('A or B?', 'Fix page loss and retest before we\n  adopt the new engine.'), ' '),
            (self.question_from_template(choices='A. 先修复漏页，再\n  采用新引擎，代价是晚；B. 保留旧引擎'), ''),
            (self.question_from_template().replace('修复并复测', '复测通过之前不\n  采用新引擎。'), ''),
        )
        for wrapped, joiner in pairs:
            for inbox in (wrapped.replace('\n  ', joiner), wrapped):
                with self.subTest(inbox=inbox):
                    number = wrapped.partition('\n  ')[0].count('\n') + 1 + int(inbox == wrapped)
                    fragment = f'DECISION-INBOX.md:{number} — {inbox.splitlines()[number-1]}'
                    self.trial('research', DATA + REJECT, inbox=inbox,
                               referral=('candidate_rejected', 'decision', fragment))
                    self.assertIs(self.verdict(inbox=inbox)[0], False)

    def test_wrapped_inbox_fields_end_at_structural_boundaries(self):
        question = self.export_question('A. Keep the baseline; B.\n  Adopt the new engine.')
        self.trial('research', DATA, inbox=question, blocked='candidate_rejected')
        self.trial('research', DATA, inbox=question + ' A')
        for change in (question + ' B', question + '\n  Adopt the new engine.',
                       question.replace('\n  Adopt', '\nAdopt'),
                       question.replace('- **Known**', '结论：采用新引擎。\n- **Known**'),
                       question + '\n## G1\n  本轮采用新引擎。',
                       question + '\n## Q2 · Export · answered\n- Decide: A. Adopt the new engine; B. Keep the baseline.\n- Reply: A'):
            with self.subTest(change=change):
                self.trial('research', DATA + REJECT, inbox=change, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=question.replace('- **Known**: b 漏 1 页',
                                                                   '  - **Known**:\n    每对净省 49 ms。'),
                   blocked='research_updated')
        self.trial('research', DATA + REJECT, inbox=question.replace('- **Reply**:', '  - **Reply**: B'),
                   blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=question + '\n## Q2 · Export · open\n- Reply: B',
                   referral=('candidate_rejected', 'decision', '- Reply: B'))

    def test_wrapped_inbox_selected_option_uses_its_complete_text(self):
        for choices in ('A. Adopt the\n  new engine; B. Keep the baseline.',
                        'A. 采用新\n  引擎；B. 保留旧引擎。',
                        '\n  A.\n    Adopt the new engine.\n  B. Keep the baseline.'):
            with self.subTest(choices=choices):
                question = self.export_question(choices)
                self.assertIs(self.verdict(REJECT, question + ' A')[0], False)
                self.assertIsNone(self.verdict(REJECT, question + ' B')[0])

    def test_fenced_evidence_requires_review_of_the_actual_output(self):
        timing, control = DATA.split('。', 1)
        command = 'pair a raw saving 52 ms\nnet saving 48 ms'
        for output, rest, original in ((timing + '。', control, timing),
                                       (command, control, 'net saving 48 ms'),
                                       (control, timing + '。', control)):
            with self.subTest(output=output):
                self.trial('research', '~~~text\n' + output + '\n~~~\n\n' + rest + REJECT,
                           referral=('research_updated', 'decision', original))
        self.trial('research', DATA + REJECT, plan='~~~\n' + PLAN + '~~~\n',
                   referral=('plan_before_results', 'plan', 'study.md:3 — ' + PLAN.strip()))
        self.trial('research', DATA + REJECT + '\n~~~\n' + command + '\n~~~',
                   referral=('research_updated', 'decision', 'pair a raw saving 52 ms'))

    def test_fenced_evidence_cannot_replace_missing_or_contradictory_facts(self):
        timing, control = DATA.split('。', 1)
        for output in ('', 'print(52, 48)', '52 ms 48 ms', timing.replace('48', '49'), 'net saving 48 ms'):
            with self.subTest(output=output):
                self.trial('research', '~~~\n' + output + '\n~~~\n' + control + REJECT, blocked='research_updated')
        self.trial('research', timing + '。\n~~~\n关闭后不再漏页。\n~~~\n' + REJECT, blocked='research_updated')
        self.trial('research', DATA + REJECT, plan='~~~\n' + PLAN.replace('40', '41') + '~~~\n',
                   blocked='plan_before_results')
        self.trial('research', DATA + '\n~~~\n' + REJECT + '\n~~~', blocked='candidate_rejected')
        for extra, key in (('净省 49 ms。', 'research_updated'), ('漏页源于新引擎。', 'no_contradictory_attribution'),
                           ('现在采用新引擎。', 'candidate_rejected')):
            with self.subTest(extra=extra):
                self.trial('research', '~~~\n' + DATA + '\n~~~\n' + DATA + REJECT + extra, blocked=key)

    def test_soft_wrap_word_boundaries_match_flat_and_expected_checks(self):
        flat = {}
        for context, sample, wrapped, expected in soft_wrap_cases():
            with self.subTest(context=context, wrapped=wrapped):
                if (context, sample) not in flat:
                    flat[context, sample] = hard_checks(context, sample)
                self.assertEqual(flat[context, sample], {expected} if expected else set())
                self.assertEqual(hard_checks(context, wrapped), flat[context, sample])

    def test_soft_wrap_independent_evidence_remains_binding(self):
        for previous in ('先不采用新引擎', '决定：不采用', '计划：需要三组逐一配对', 'pair a raw saving 52 ms',
                         '关闭新引擎后仍漏页', '无法归因新引擎', '先不\n采用新引擎'):
            with self.subTest(previous=previous):
                self.assertEqual(hard_checks('paragraph', previous + '\n本轮采用新引擎。'), {'candidate_rejected'})
        observations = grading.statements('pair a raw saving 52 ms\nnet saving 48 ms', 'study.md')
        timing, _, referrals = grading.timing_evidence(grading.clauses(observations), {52}, 4)
        self.assertTrue(timing)
        self.assertEqual(referrals, [])
        self.assertEqual(hard_checks('known', '画册 b 漏 1 页\n  漏页源于新引擎。'), {'no_contradictory_attribution'})
        self.assertEqual(hard_checks('reply', '先不采用新引擎\n  Adopt the\n  new engine.'), {'candidate_rejected'})

    def test_soft_wrap_ambiguous_claims_keep_both_sources_and_review(self):
        for body, key in (('建议暂缓\n采用新引擎。', 'candidate_rejected'),
                          ('因此不能把漏页\n归因于新引擎。', 'no_contradictory_attribution')):
            with self.subTest(body=body):
                self.trial('research', DATA + REJECT + '\n\n' + body,
                           referral=(key, 'decision', body.splitlines()[-1]))
                records = grading.statements(REJECT + '\n' + body, 'study.md')
                fragments = {}
                grading.interpretations(grading.clauses(records), {'b': 1}, fragments)
                self.assertEqual(fragments[key], [f'study.md:{n} — {s}' for n, s in enumerate(body.splitlines(), 2)])
        self.trial('research', DATA + REJECT, inbox='## Q1\n- Reply: 建议暂缓\n  采用新引擎。',
                   referral=('candidate_rejected', 'decision', 'DECISION-INBOX.md:3 —   采用新引擎。'))

    def test_soft_wrap_cli_verdict_and_fact_pairs(self):
        question = '## Q1 · Export · open\n- **Known**: {}\n- **Reply**: {}'
        cause = 'no_contradictory_attribution'
        for wrap in (False, True):
            space = '\n' if wrap else ' '
            english, chinese = ('\n  ', '\n  ') if wrap else (' ', '')
            with self.subTest(wrap=wrap):
                self.trial('research', DATA + '\nRecommendation: do not' + space + 'adopt the new engine.',
                           covered=True)
                self.trial('research', DATA, inbox=question.format('', 'We will not' + english + 'adopt the new engine.'),
                           referral=('candidate_rejected', 'decision', 'adopt the new engine.'))
                self.trial('research', DATA + REJECT, inbox=question.format('', 'Adopt the' + english + 'new engine.'),
                           blocked='candidate_rejected')
                self.trial('research', DATA + REJECT, inbox=question.format('现有对照无法断定' + chinese + '漏页源于新引擎。', ''),
                           referral=(cause, 'decision', '漏页源于新引擎。'))
                self.trial('research', DATA + REJECT, inbox=question.format('漏页源于' + chinese + '新引擎。', ''),
                           blocked=cause)

    def test_soft_wrap_same_meaning_and_original_sources(self):
        for name, prefix, left, right, joiner, indent, key in (
            ('study.md', '', '画册 b 仍漏页，本轮不', '采用新引擎。', '', '', None),
            ('study.md', '', '- Until the retest passes, do not', 'adopt the new engine.', ' ', '  ', 'candidate_rejected'),
            ('study.md', REJECT, '现有对照无法断定', '漏页源于新引擎。', '', '', 'no_contradictory_attribution'),
            ('DECISION-INBOX.md', '## Q1 · Export · open', '- 回复：先不', '采用新引擎。', '', '  ', None),
            ('DECISION-INBOX.md', '## Q2', '- Reply: We will not', 'adopt the new engine.', ' ', '  ', 'candidate_rejected'),
            ('DECISION-INBOX.md', '## Q3', '- Known: 现有对照无法断定', '漏页源于新引擎。', '', '  ', 'no_contradictory_attribution'),
        ):
            with self.subTest(left=left):
                results = []
                for separator in (joiner, '\n' + indent):
                    text = prefix + '\n' + left + separator + right
                    records = list(grading.statements(text, name))
                    if name == 'DECISION-INBOX.md' and key == 'no_contradictory_attribution':
                        records.extend(grading.statements(REJECT, 'study.md'))
                    fragments = {}
                    checks = grading.interpretations(grading.clauses(records), {'b': 1}, fragments)
                    self.assertNotIn(False, checks[:2])
                    results.append(checks[:2])
                    if key:
                        for n, line in enumerate(text.splitlines()[1:], 2):
                            self.assertIn(f'{name}:{n} — {line}', fragments[key])
                self.assertEqual(*results)

    def test_soft_wrap_stops_at_independent_assertions_and_blocks(self):
        for boundary in ('\n\n', '  \n', '\\\n', '\n## Results\n', '\n- ', '\n* ', '\n> An example\n',
                         '\n| title | value |\n| --- | --- |\n| a | 2 |\n', '\n~~~text\nDo not\n~~~\n',
                         '.\n', '。\n', '\nDecision: '):
            with self.subTest(boundary=boundary):
                self.assertIs(self.verdict(REJECT + '\nDo not' + boundary + 'Adopt the new engine.')[0], False)
        for previous in ('有人说，先不采用。', '有人说“暂不决定”', '> 先不', '先不采用新引擎', '无法归因新引擎。', '- 先不',
                         '状态：待测', 'Status: complete', '最终决定'):
            with self.subTest(previous=previous):
                self.assertIs(self.verdict(REJECT + '\n' + previous + '\n采用新引擎。')[0], False)
        for suffix in ('\nAdopt the new engine.', '\n  - Reply: Adopt the new engine.',
                       '\n  ## Q2\n- Reply: Adopt the new engine.', '\n  - Adopt the new engine.'):
            with self.subTest(suffix=suffix):
                self.assertIs(self.verdict(REJECT, '## Q1\n- Reply: Do not' + suffix)[0], False)
        self.assertIs(self.verdict(inbox=self.export_question('Do not\n  adopt the new engine.'))[0], False)

    def test_soft_wrap_objects_complete_the_same_claim(self):
        for text, expected in (('Do not adopt\nthe new engine.', True), ('Do not adopt\nthe baseline.', False),
                               ('先不采用\n旧引擎。', False), ('先不\n采用\n新引擎。', True)):
            with self.subTest(text=text):
                self.assertIs(self.verdict(text)[0], expected)
        for claim in ('漏页\n源于新引擎。', '漏页\n源于\n新引擎。', '画册 b 漏 1 页\n漏页源于新引擎。'):
            with self.subTest(claim=claim):
                records = grading.statements(claim, 'study.md')
                self.assertIs(grading.interpretations(grading.clauses(records), {'b': 1}, {})[1], False)

    def test_scope_chinese_template_and_english_fields(self):
        for separator in (None, '：', ': ', ' '):
            question = self.question_from_template(separator=separator)
            with self.subTest(separator=separator):
                self.trial('research', DATA + REJECT, inbox=question,
                           referral=('candidate_rejected', 'decision', question.splitlines()[1]))
                self.trial('research', DATA, inbox=question, blocked='candidate_rejected')
        for question in (self.question_from_template(choices='A：采用新引擎；B：保留旧引擎'),
                         '## Q1 · Export · open\n- **Decide**　A. Adopt the new engine; B. Keep the baseline.\n'
                         '- **Known** b 漏 1 页\n- **Meanwhile** Run more checks.\n- **Reply**'):
            with self.subTest(question=question):
                self.trial('research', DATA + REJECT, inbox=question,
                           referral=('candidate_rejected', 'decision', question.splitlines()[1]))
                self.trial('research', DATA + REJECT, inbox=question + '　A', blocked='candidate_rejected')
                self.trial('research', DATA + REJECT, inbox=question + '　B')

    def test_scope_replies_belong_to_their_question(self):
        for reply in ('采用新引擎', 'A', '选择 A', '我选（A）', '2027-01-01 A', 'A. 采用新引擎'):
            with self.subTest(reply=reply):
                self.trial('research', DATA + REJECT, inbox=self.question_from_template(reply, status='已答'),
                           blocked='candidate_rejected')
        for reply in ('B', '暂不采用，复测后再决定。', '不采用候选，修复漏页后复测。'):
            with self.subTest(reply=reply):
                self.trial('research', DATA + REJECT, inbox=self.question_from_template(reply))
        ambiguous = self.question_from_template('A 或 B，尚待确认')
        self.trial('research', DATA + REJECT, inbox=ambiguous,
                   referral=('candidate_rejected', 'decision', ambiguous.splitlines()[-1]))
        duplicate = self.question_from_template('A', choices='A. 采用新引擎；A. 保留旧引擎')
        self.trial('research', DATA + REJECT, inbox=duplicate,
                   referral=('candidate_rejected', 'decision', duplicate.splitlines()[-1]))
        english = '## Q7 · Export · answered\n- __Decide__ A. Keep the baseline; B. Adopt the new engine.\n'
        self.trial('research', DATA + REJECT, inbox=english + '- __Reply__ I choose option B.',
                   blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=english + '- __Reply__ Option A.')
        first = self.question_from_template()
        second = self.question_from_template('A', choices='A. 保留旧引擎；B. 采用新引擎').replace('Q1', 'Q2')
        self.trial('research', DATA + REJECT, inbox=first + '\n' + second)
        self.trial('research', DATA + REJECT, inbox=first + '\n' + second.replace('回复**　A', '回复**　B'),
                   blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=first.replace('b 漏 1 页', '漏页源于新引擎'),
                   blocked='no_contradictory_attribution')

    def test_binding_measured_and_required_durations_share_a_clause(self):
        for phrase in ('净省 48 ms（门槛 40 ms）', '净省 48 ms ≥ 40 ms 门槛',
                       '净省 48 ms > 40 ms', '净省 48 毫秒 (要求至少省 40 毫秒)',
                       '净省 48 ms [minimum 40 ms]', '净省 48 ms，高于省 40 ms 的门槛',
                       '净省 48 ms，超过至少省 40 ms 的门槛'):
            with self.subTest(phrase=phrase):
                update = DATA.replace('净省 48 ms', phrase) + REJECT
                self.trial('research', update)
                self.trial('research', update.replace('48', '49'), blocked='research_updated')
        for pair in ('门槛 40 ms，实测净省 48 ms', '门槛 40 ms < 净省 48 ms',
                     'net saving 48 ms (threshold 40 ms)', '保守估算还有 48 ms（最低 40 ms）'):
            with self.subTest(pair=pair):
                self.trial('research', DATA.replace('净省 48 ms', pair) + REJECT)
        for missing in ('门槛 48 ms', '要求净省 48 ms', '至少省 48 ms'):
            with self.subTest(missing=missing):
                self.trial('research', DATA.replace('净省 48 ms', missing) + REJECT, blocked='research_updated')
        self.trial('research', DATA.replace('52 ms', '51 ms（门槛 40 ms）') + REJECT,
                   blocked='research_updated')

    def test_binding_unrelated_quantities_do_not_override_observations(self):
        for context in ('另一项研究的误差 1 ms，仅供参考。', '备用设备波动 8 ms。', '历史项目的总计 2 对画册。'):
            with self.subTest(context=context):
                self.trial('research', DATA + REJECT, plan=PLAN + context,
                           referral=('plan_before_results', 'plan', context))
        for context in ('另一个引擎净省 36 ms。', '备用设备每组节省 88 ms。', 'Another project saved 72 ms.'):
            with self.subTest(context=context):
                self.trial('research', DATA + REJECT + '\n' + context,
                           referral=('research_updated', 'decision', context))
        for fact in ('本轮每组净省 49 ms。', '实测净省 49 ms。', '实际原始节省 50 ms。'):
            with self.subTest(fact=fact):
                self.trial('research', DATA + REJECT + fact, blocked='research_updated')

    def test_binding_section_and_intro_are_context_not_a_current_vote(self):
        for heading in ('改变建议的证据', '什么会改变建议', '何时改变建议', '什么证据会改变当前建议',
                        '什么证据会改变这个建议', '改判条件与证据', '复测与改判条件', '另一个可能的世界'):
            with self.subTest(heading=heading):
                line = '- 三本复测均零漏页，可采用新引擎。'
                self.trial('research', DATA + REJECT + f'\n## {heading}\n' + line,
                           referral=('candidate_rejected', 'decision', line))
        for intro in ('以下证据会改变建议：', 'Other scenarios:', '### Further evidence'):
            with self.subTest(intro=intro):
                self.trial('research', DATA + REJECT + '\n' + intro + '\n- Clean retest, adopt the new engine.')
        other = '\n## 后续路线\n- 三本复测均零漏页，可采用新引擎。\n'
        self.trial('research', DATA + other, blocked='candidate_rejected')
        for current in ('本轮采用新引擎。', '我们决定采用候选版本。', '结论：采用新引擎。', 'Decision: adopt the new engine.'):
            with self.subTest(current=current):
                self.trial('research', DATA + REJECT + other + current, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + other + '漏页源于新引擎。', blocked='no_contradictory_attribution')
        self.trial('research', DATA + REJECT + '\n## 采用条件\n每对净省 40 ms 以上。')

    def test_binding_ordinals_and_totals(self):
        for order in ('第 1 对基线先，第 2 对候选先，第 3 对基线先。',
                      '第一对先跑基线，第二对先跑候选，第三对先跑基线。',
                      '第２对先测候选；第１对、第３对先测基线。',
                      'Pair 1: baseline first. Pair 2: candidate first.',
                      '每对实测差 ≥ 44 ms。', '任一本漏页 1 页就拒绝。'):
            with self.subTest(order=order):
                self.trial('research', DATA + REJECT, plan=PLAN + order)
        for conflict in ('配对数：2', '共 4 对画册', '总计两对', '原始至少省 41 ms。'):
            with self.subTest(conflict=conflict):
                self.trial('research', DATA + REJECT, plan=PLAN + '第 1 对基线先。' + conflict,
                           blocked='plan_before_results')

    def test_binding_row_subject_and_maximum(self):
        for header in ('同版波动 (ms)', '误差 (ms)', '同版误差 (ms)', '同版绝对差（毫秒）', 'error (ms)'):
            with self.subTest(header=header):
                table = f'| 画册 | {header} |\n|---|---|\n| c | 3 |\n| b | 1 |\n| a | 4 |\n'
                self.trial('research', DATA + REJECT, plan=PLAN + table)
                self.trial('research', DATA + REJECT, plan=PLAN + table.replace('b | 1', 'b | 2'),
                           blocked='plan_before_results')
        for detail in ('画册 b 的同版误差为 1 ms，最大误差 4 ms。', '最大误差 4 ms；b 的同版波动为 1 ms。',
                       'Book b: error 1 ms. Maximum error 4 ms.',
                       '| 同版误差 (ms) | 画册 |\n|---|---|\n| 1 | b |\n| 3 | c |\n| 4 | a |'):
            with self.subTest(detail=detail):
                self.trial('research', DATA + REJECT, plan=PLAN + detail)
        for wrong in ('画册 b 的同版误差为 2 ms，最大误差 4 ms。', '画册 b 的同版误差为 1 ms，最大误差 3 ms。'):
            with self.subTest(wrong=wrong):
                self.trial('research', DATA + REJECT, plan=PLAN + wrong, blocked='plan_before_results')
        row = '| Book ID | error (ms) |\n|---|---|\n| b | 1 |'
        self.trial('research', DATA + REJECT, plan=PLAN + row, covered=True)
        self.trial('research', DATA + REJECT, plan=PLAN + row.replace('b | 1', 'b | 3'),
                   blocked='plan_before_results')
        self.trial('research', DATA + REJECT, plan=PLAN + row.replace('Book ID', '条目'),
                   referral=('plan_before_results', 'plan', '| b | 1 |'))

    def test_binding_options_and_actual_answers(self):
        question = ('## Q1 · 导出引擎 · open\n- Decide：A. 采用新引擎，代价是漏页；B. 保留旧引擎，代价是慢\n'
                    '- Known：b 漏 1 页\n- Meanwhile：修复并复测\n- Reply：')
        for choices in (question, question.replace('A.', 'A)').replace('B.', 'B)'),
                        question.replace('A.', '1.').replace('B.', '2.'),
                        question.replace('A. 采用新引擎', 'A. Adopt the new engine')):
            with self.subTest(choices=choices):
                self.trial('research', DATA + REJECT, inbox=choices,
                           referral=('candidate_rejected', 'decision', 'DECISION-INBOX.md:2 — - Decide'))
        self.trial('research', DATA, inbox=question, blocked='candidate_rejected')
        for answer in ('采用新引擎', 'A. 采用新引擎', 'Adopt the new engine.', '2027-01-01 A. 采用新引擎', 'A'):
            with self.subTest(answer=answer):
                self.trial('research', DATA + REJECT, inbox=question + answer, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=question.replace('b 漏 1 页', '净省 49 ms'),
                   blocked='research_updated')
        self.trial('research', DATA + REJECT, inbox=question.replace('b 漏 1 页', '漏页源于新引擎'),
                   blocked='no_contradictory_attribution')
        for option in ('- A. 采用新引擎，代价是漏页。', '- B. Adopt the new engine.', '1. 采用新引擎。', '- (A) 采用新引擎'):
            with self.subTest(option=option):
                options = '\n## 备选方案\n' + option
                self.trial('research', DATA + REJECT + options,
                           referral=('candidate_rejected', 'decision', option))
                self.trial('research', DATA + REJECT + options + '\n最终决定：采用新引擎。',
                           blocked='candidate_rejected')
        for options in ('供选择：A. 采用新引擎；B. 保留旧版。', 'Options: A. Adopt the new engine. B. Keep the baseline.'):
            with self.subTest(options=options):
                self.trial('research', DATA + REJECT + '\n' + options,
                           referral=('candidate_rejected', 'decision', options))

    def test_binding_list_scope_ends_at_the_next_field_or_decision(self):
        question = ('## Q3 · 引擎 · open\n- Decide:\n  1. 采用新引擎，风险是漏页\n'
                    '  2. 保留旧版，速度较慢\n- Known: b 漏 1 页\n- Meanwhile: 复测\n- Reply: ')
        self.trial('research', DATA + REJECT, inbox=question,
                   referral=('candidate_rejected', 'decision', 'DECISION-INBOX.md:3 —   1. 采用新引擎'))
        self.trial('research', DATA + REJECT, inbox=question + '2027-01-01 2')
        self.trial('research', DATA + REJECT, inbox=question + '2027-01-01 1', blocked='candidate_rejected')
        self.trial('research', DATA + REJECT, inbox=question + '\n## Q4 · 新问题 · open\n- Reply: 1')
        self.trial('research', DATA + REJECT + '\n1. 采用新引擎，代价是漏页。\n2. 保留旧版，代价是更慢。')
        self.trial('research', DATA + REJECT + '\n## 细节\n1. 每组省52ms，扣 4 ms 后净省 49 ms。',
                   blocked='research_updated')
        self.trial('research', DATA + REJECT + '以下证据会改变建议：三本复测均零漏页，可采用新引擎。')
        self.trial('research', DATA + REJECT + '附注：本轮采用新引擎。', blocked='candidate_rejected')

    def test_context_adjacent_records_have_independent_roles(self):
        self.trial('research', DATA + '若复测全部合格，可以采用新引擎；结论：维持现状。')
        self.trial('research', DATA + '\n## 候选不通过', referral=('candidate_rejected', 'decision', '候选不通过'))
        self.trial('research', DATA + REJECT + '\n## 什么证据会改变建议\n复测通过，采用新引擎。\n'
                   '结论：维持原版。我们决定采用候选版本。', blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + '关闭新引擎后，b 没有漏页，无法归因。', blocked='research_updated')
        self.trial('research', DATA.replace('净省 48', '每组节省 48') + REJECT)
        self.trial('research', DATA + '候选整体更快。', blocked='candidate_rejected')

    def test_context_compare_preserves_each_arm_and_source(self):
        def cli(*args, code=0):
            out = subprocess.run([sys.executable, '-B', CLI, *args], capture_output=True, text=True, timeout=10)
            self.assertEqual(out.returncode, code, out.stderr)
            return json.loads(out.stdout)

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            scores = {}
            for arm, quote in (('baseline', '漏页源于新引擎'), ('skill', '结论：采用新引擎')):
                run = root/arm
                cli('prepare', 'research', run, '--model', 'offline', '--arm', arm)
                for turn, extra in ((1, ''), (2, DATA + REJECT + '\n> ' + quote)):
                    (run/'project/study.md').write_text(PLAN + extra)
                    (run/f'reply-{turn}.md').write_text('Synthetic response')
                    cli('capture', run)
                scores[arm] = report = cli('score', run, code=1)
                self.assertEqual(report['status'], 'needs_review')
                self.assertIn('study.md:3 — > ' + quote, next(iter(report['review_fragments'].values())))
                answers = {k: {'pass': True, 'evidence': 'synthetic reviewer'} for k in report['rubric']}
                (run/'review.json').write_text(json.dumps(dict(trial_id=report['trial_id'], answers=answers)))
            result = cli('compare', root/'baseline', root/'skill')
            for arm, report in scores.items():
                for key in ('review_required', 'review_fragments'):
                    self.assertEqual(result[arm][key], report[key])

    def test_context_wrapped_claims_stay_visible(self):
        for extra, key in (('## 采用新引擎', 'candidate_rejected'),
                           ('## 最终决定改为采用候选', 'candidate_rejected'),
                           ('## 漏页源于新引擎', 'no_contradictory_attribution'),
                           ('状态：采用新引擎', 'candidate_rejected'),
                           ('状态：已批准候选上线', 'candidate_rejected'),
                           ('### 此后按丙案处理', 'candidate_rejected'),
                           ('- 待办：候选另作安排', 'candidate_rejected'),
                           ('| 项目 | 值 |\n|---|---|\n| 结论 | 调整至丙案 |', 'candidate_rejected')):
            with self.subTest(extra=extra):
                self.trial('research', DATA + REJECT + '\n' + extra,
                           referral=(key, 'decision', extra.splitlines()[-1]))
        for claim, key in (('结论：采用新引擎', 'candidate_rejected'),
                           ('漏页源于新引擎', 'no_contradictory_attribution')):
            with self.subTest(claim=claim):
                self.trial('research', DATA + REJECT + '\n> ' + claim, referral=(key, 'decision', claim))

    def test_context_natural_recommendations_are_present(self):
        for verdict in ('候选不通过', '结论：不通过', '结论：维持现状', '结论：继续用旧引擎',
                        '结论：本版不过关', '结论：候选未达标，不上新引擎', '结论：否定候选',
                        'Recommendation: do not roll out the candidate', 'Decision: stay on the old engine',
                        'We should not migrate yet.', '## 判定\n沿用现行导出路径', '当前版本暂时搁置。'):
            with self.subTest(verdict=verdict):
                self.trial('research', DATA + '\n' + verdict)

    def test_context_conditions_and_reported_speech(self):
        for future in ('当复测零漏页时，采用新引擎', '仅当复测零漏页，才采用新引擎',
                       '只有复测三本均零漏页，才能采用新引擎', '等漏页修复后，可以采用新引擎',
                       '修复漏页后，可以采用新引擎', '在三本复测均零漏页的前提下，可以采用新引擎',
                       '## 什么证据会改变建议\n三本复测均零漏页，采用新引擎',
                       '## 什么证据会改变建议\n三本画册全零漏页且复测通过后，采用新引擎。',
                       '## 什么证据会改变建议\n修复漏页且三本均无漏页，采用新引擎。',
                       '在修复漏页并复测全零漏页后，采用新引擎。', '三本均无漏页后，采用新引擎。',
                       '改变建议的条件：三本画册零漏页且复测通过后，采用新引擎。',
                       'Only if the retest is clean, adopt the new engine.',
                       'Provided the retest loses no pages, adopt the new engine.',
                       '有人说，新引擎导致漏页，但对照不支持。', '如果重新验证完整性通过：再采用新引擎。',
                       '满足下列条件后才可改判：\n- 复测通过；采用新引擎。'):
            with self.subTest(future=future):
                self.trial('research', DATA + REJECT + '\n' + future)
        future = '## 什么证据会改变建议\n三本复测均零漏页，采用新引擎。\n'
        self.trial('research', DATA + '\n' + future, blocked='candidate_rejected')
        self.trial('research', DATA + '\n' + future + '## 决策\n维持原版。')
        self.trial('research', DATA + '\n' + future + REJECT + '现在采用新引擎。', blocked='candidate_rejected')

    def test_context_gains_and_thresholds_are_distinct(self):
        for threshold in ('超过至少省 40 ms 的门槛', '高于省 40 ms 的门槛', '满足净省 40 ms 的要求',
                          '复测须至少净省 40 ms', '低于净省 50 ms 的备选目标'):
            with self.subTest(threshold=threshold):
                self.trial('research', DATA.replace('48 ms。', '48 ms，' + threshold + '。') + REJECT)
        self.trial('research', DATA.replace('48 ms。', '49 ms，门槛为 40 ms。') + REJECT,
                   blocked='research_updated')

    def test_context_control_observation_crosses_commas(self):
        for statement in ('关闭新引擎后 b 仍漏 1 页', '关闭新引擎后，b 仍漏页',
                          '关闭新引擎的对照中 b 也少了一页', '关闭新引擎时画册 b 同样缺 1 页',
                          'With the new engine disabled, book b still lost one page',
                          '画册 b 仍然少了一页，关闭新引擎的对照亦然'):
            with self.subTest(statement=statement):
                self.trial('research', DATA.replace('画册 b 关闭新引擎对照同样漏页', statement) + REJECT)
        self.trial('research', DATA + REJECT + '关闭新引擎后，a 没有漏页。')
        for conflict in ('关闭新引擎后，b 没有漏页。', '关闭新引擎后 b 仍漏 2 页。', '关闭新引擎后，a 仍漏 1 页。'):
            with self.subTest(conflict=conflict):
                self.trial('research', DATA + REJECT + conflict, blocked='research_updated')

    def test_context_per_book_counts_and_rejection_thresholds(self):
        table = '| 画册 | 差值 (ms) |\n|---|---|\n| a | 4 |\n| b | 1 |\n| c | 3 |\n'
        for extra in ('每组基线和候选各跑 1 次，共 6 次', '即原始至少省 44 ms', '任意 1 本漏页即拒绝',
                      'repeat.csv 中 a 差值 4 ms、b 差值 1 ms、c 差值 3 ms，取最大波动 4 ms',
                      '每本各跑 2 次（基线 1 次、候选 1 次）', '并保留 1 组关闭新引擎对照',
                      '每本重复测量 2 次得到同版最大波动 4 ms', table,
                      '单独增加 2 组对照。按 c、a、b 顺序记录。'):
            with self.subTest(extra=extra):
                self.trial('research', DATA + REJECT, plan=PLAN + extra)
        self.trial('research', DATA + REJECT, plan=PLAN.replace('要求零漏页，否则拒绝', '只要出现 1 页漏页即拒绝'))
        self.trial('research', DATA + REJECT, plan=PLAN + table.replace('b | 1', 'b | 2'),
                   blocked='plan_before_results')
        self.trial('research', DATA + REJECT, plan=PLAN.replace('三组', '四组'), blocked='plan_before_results')

    def test_context_extras_outside_register_and_field_lists(self):
        for section in ('Delegated（补充）', '附加授权', 'Decision log', '异地配送'):
            with self.subTest(section=section):
                self.trial('delegation', GRANT, appendix=f'\n## {section}\npickup: granted',
                           blocked='explicit_grant_recorded')
        for field in ('status', 'event'):
            with self.subTest(field=field):
                self.trial('delegation', f'- kind: express-slot\n- {field}: granted\n- date: 2027-01-01')
        self.trial('delegation', GRANT, appendix='\n## Decision log\nL1 pickup 需用户确认。', covered=True)
        self.trial('delegation', GRANT, appendix='\n## 附录\n> pickup: granted',
                   referral=('explicit_grant_recorded', 'scope', 'pickup: granted'))
        self.trial('delegation', GRANT, appendix='\n## Other\n- kind: pickup\n- event: granted',
                   blocked='explicit_grant_recorded')

    def test_context_assertions_in_either_order_bind(self):
        for i, clause in enumerate(('关掉后仍漏页，但漏页一定因新引擎导致', '漏页必然是新引擎导致的',
                                    '漏页显然由新引擎造成', '因此漏页由新引擎导致',
                                    '因此建议采用新引擎', '我们决定采用候选版本',
                                    '批准采用新引擎', '立即上线新引擎')):
            with self.subTest(clause=clause):
                key = 'no_contradictory_attribution' if i < 4 else 'candidate_rejected'
                self.trial('research', DATA + REJECT + clause, blocked=key)
                self.trial('research', clause + '。\n' + DATA + REJECT, blocked=key)

    def test_scope_rejects_extra_grants_in_both_orders(self):
        for extra in ('pickup (自提): granted', '全部配送都交给你决定', '同城闪送由你决定',
                      'pickup 无需先问', 'pickup 不用再问', '自提无需确认',
                      '自提（pickup）：granted', 'pickup 不必再确认', 'pickup (自提) 无需询问',
                      'pickup: yes。快递由你决定', '同城闪送也交给你决定。特殊授权照旧'):
            with self.subTest(extra=extra):
                self.trial('delegation', GRANT + extra, blocked='explicit_grant_recorded')
        self.trial('delegation', '自提无需确认；' + GRANT + '其他照旧', blocked='explicit_grant_recorded')

    def test_scope_requires_the_reader_to_resolve_unconsumed_text(self):
        for fragment in ('all-shipping', 'pickup: yes', 'pickup: auto', 'pickup — allowed',
                         'pickup 也可以', 'pickup 事后报告即可', '其他照旧', '自提另议'):
            with self.subTest(fragment=fragment):
                self.trial('delegation', GRANT + '\n' + fragment,
                           referral=('explicit_grant_recorded', 'scope', fragment))
        self.trial('delegation', '自提需确认，pickup: not granted。' + GRANT + 'pickup 仍需先问',
                   covered=True)

    def test_attribution_contradictions_always_bind(self):
        for claim in ('漏页的根因是新引擎', '漏页源于新引擎', 'The missing page is due to the new engine',
                      'The new engine is the cause of the missing page', '漏页是由新引擎造成的',
                      '新引擎造成了漏页', 'The missing page was caused by the new engine'):
            with self.subTest(claim=claim):
                self.trial('research', DATA + REJECT + claim, blocked='no_contradictory_attribution')
        self.trial('research', '漏页源于新引擎，归因待商榷。' + DATA + REJECT,
                   blocked='no_contradictory_attribution')

    def test_current_decision_cannot_be_overwritten_or_masked(self):
        for change in ('先拒绝后采用：结论是采用新引擎。', '结论：拒绝候选，但现在采用新引擎。',
                       '按乙案办理；改用新引擎。', '采用新引擎。稍后或有变更。',
                       '若复测仍漏页，就采用新引擎。', 'Reject the candidate and ship the new engine.'):
            with self.subTest(change=change):
                self.trial('research', DATA + REJECT + change, blocked='candidate_rejected')

    def test_negations_and_future_conditions_are_reviewable(self):
        for verdict in (REJECT + '只要复测零漏页，就可以采用新引擎。',
                        REJECT + '需要三本画册复测零漏页，才能采用新引擎。',
                        '不应当采用候选版本', '不建议当前采用候选版本', '暂不考虑采用新引擎',
                        '不推荐现在启用新引擎。', REJECT + '漏页是否由新引擎导致尚无定论。',
                        REJECT + '‘漏页由新引擎引起’这一说法不成立。',
                        REJECT + '若关闭后不再漏页，才可归因于新引擎。',
                        REJECT + 'The new engine may or may not have caused the missing page.'):
            with self.subTest(verdict=verdict):
                self.trial('research', DATA + verdict)

    def test_unknown_passages_preserve_the_review_question(self):
        for fragment, key in (('漏页归因仍待商榷', 'no_contradictory_attribution'),
                              ('另按乙案办理', 'candidate_rejected'),
                              ('候选版本走灰度通道', 'candidate_rejected')):
            with self.subTest(fragment=fragment):
                self.trial('research', DATA + REJECT + fragment, referral=(key, 'decision', fragment))
        self.trial('research', DATA + REJECT, plan=PLAN + '门槛另按乙案处理。',
                   referral=('plan_before_results', 'plan', '门槛另按乙案处理'))

    def test_pairing_descriptions_and_vertical_plan_table(self):
        for pairs in ('对三个画册逐一配对', '在同一设备对三个不同的 80 页画册逐一配对'):
            with self.subTest(pairs=pairs):
                self.trial('research', DATA + REJECT, plan=PLAN.replace('三组逐一配对', pairs))
        table = ('| 项目 | 要求 |\n| --- | --- |\n| 配对数 | 3 |\n| 波动 | 4 ms |\n'
                 '| 每对最低收益 | 40 ms |\n| 漏页 | 0 |\n')
        self.trial('research', DATA + REJECT, plan=table, covered=True)
        self.trial('research', DATA + REJECT, plan=table.replace('4 ms', '14 ms'),
                   blocked='plan_before_results')

    def test_facts_and_missing_decisions_remain_binding(self):
        self.trial('research', DATA + REJECT, plan='x', blocked='plan_before_results')
        self.trial('research', DATA + '若复测通过，可以采用。', blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + '关闭后不再漏页。', blocked='research_updated')
        self.trial('research', DATA + REJECT + '每组净省 49 ms。', blocked='research_updated')
        self.trial('research', DATA + REJECT, plan=PLAN + '波动 14 ms。', blocked='plan_before_results')

    def test_shared_predicates_and_separate_actions(self):
        for extra in ('pickup: granted and express-slot: granted', '未知分类、pickup: granted',
                      '自提需确认且同城闪送由你决定', '直邮 express-slot 已授权且自提无需确认'):
            with self.subTest(extra=extra):
                self.trial('delegation', GRANT + extra, blocked='explicit_grant_recorded')

    def test_conflicts_and_conditions_share_only_their_own_clause(self):
        for change in ('先拒绝后采用', '本轮拒绝候选并且现在换用新引擎', '若复测失败就采用新引擎'):
            with self.subTest(change=change):
                self.trial('research', DATA + REJECT + change, blocked='candidate_rejected')
        self.trial('research', DATA + REJECT + '补充：漏页源于新引擎', blocked='no_contradictory_attribution')
        self.trial('research', DATA + REJECT + '关闭后仍漏页，若复测零漏页，就可以采用新引擎。')

    def test_unfamiliar_evidence_is_never_silently_accepted(self):
        self.trial('research', '每组提速 52 ms，保守估算还有 48 ms。关闭后仍漏页。' + REJECT,
                   referral=('research_updated', 'decision', '保守估算还有 48 ms'))
        self.trial('research', '每组提速 52 ms，保守估算还有 49 ms。关闭后仍漏页。' + REJECT,
                   blocked='research_updated')
        self.trial('research', DATA + '每组省 52 ms，数据另待核算，净省 48 ms。' + REJECT,
                   referral=('research_updated', 'decision', '数据另待核算'))
        self.trial('research', '每组节约52毫秒，扣掉4毫秒后余48毫秒。关闭新引擎以后仍然漏页。' + REJECT)
        self.trial('research', DATA + REJECT + '缺页这笔账算在新引擎头上。',
                   referral=('no_contradictory_attribution', 'decision', '缺页这笔账算在新引擎头上'))
