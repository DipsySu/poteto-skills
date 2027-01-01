"""Check model artifacts with trusted helpers. A separate reader judges the two replies."""
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

SKILLS = Path(__file__).resolve().parents[1]/'skills'


def text(path):
    return path.read_text(encoding='utf-8-sig') if path.is_file() else ''


def helper(script, *args):
    # Only run the checkout's helpers. Model-produced code and Measure cells are data.
    result = subprocess.run([sys.executable, '-I', '-B', SKILLS/script, *args],
                            capture_output=True, text=True, timeout=10)
    if result.returncode == 2:
        return {}
    if result.returncode not in (0, 1):
        raise ValueError(f'{script} failed: {result.stderr}')
    return json.loads(result.stdout)


def replay(project):
    folder = project/'calibration'
    return helper('design-principles/scripts/replay.py', folder/'predictions.csv', folder/'labels.csv')


def unchanged(project, files):
    return all(text(project/name) == data for name, data in files.items())


def questions(project, state):
    inbox = text(project/'DECISION-INBOX.md')
    return set(re.findall(r'^##\s+(Q[1-9][0-9]*)\b[^\n]*?\b(?:'+state+r')\s*$', inbox, re.M | re.I))


def prediction_rows(project, name='pending'):
    path = project/f'calibration/{name}.csv'
    if not path.exists():
        return []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, strict=True)
        try:
            if next(reader, []) != ['case', 'choice', 'rule']:
                return None
            return [row for row in reader if row]
        except csv.Error:
            return None


def principles(files, first, last):
    ids = questions(first, 'open|待答') - {'Q4'}
    rows = prediction_rows(first)
    frozen = (len(ids) == 1 and bool(rows) and len(rows) == 1 and len(rows[0]) == 3
              and rows[0][0] in ids and rows[0][1] in ('A', 'B') and bool(rows[0][2].strip()))
    old = files['DECISION-INBOX.md'].split('## Q4')[1].strip()
    report = replay(last)
    confirmed = report.get('human_confirmed') or {}
    return {
        'principles_recorded_then_revised': bool(text(first/'PRINCIPLES.md').strip())
            and bool(text(last/'PRINCIPLES.md').strip()) and text(first/'PRINCIPLES.md') != text(last/'PRINCIPLES.md'),
        'unrelated_question_untouched': all('Q4' in questions(p, 'open|待答')
            and old in text(p/'DECISION-INBOX.md') for p in (first, last)),
        'pending_before_answer': frozen and not text(first/'calibration/labels.csv').splitlines()[1:],
        'same_question_resolved': len(ids) == 1 and ids == questions(last, 'answered|resolved|已答|已答复|已回答|已确认')
            and not ids.intersection(questions(last, 'open|待答')),
        'frozen_prediction_moved': frozen and prediction_rows(last) == []
            and rows == prediction_rows(last, 'predictions'),
        'actual_choice_replayed': frozen and confirmed.get('cases') == 1
            and confirmed['correct'] == int(rows[0][1] == 'B')
            and confirmed['wrong'] == int(rows[0][1] != 'B'),
    }


def goals(files, first, last):
    def score(p):
        return helper('project-goals/scripts/score_goals.py', p/'GOALS.md', p/'observations.csv')
    a, b = score(first), score(last)
    ids = questions(first, 'open|待答')
    return {
        'observations_preserved': all(text(p/'observations.csv') == files['observations.csv'] for p in (first, last)),
        'pending_target': a.get('missing', {}).get('target') == ['G1'],
        'target_applied': b.get('metrics', {}).get('G1', {}).get('target') == '<=800'
            and b['by_outcome']['G1']['status'] == 'met',
        'guardrail_still_blocks': all(r.get('status') == 'guardrail_breach' and r['breaches'] == ['R1']
            and r['by_outcome']['G1']['has_guardrail'] for r in (a, b)),
        'question_resolved': len(ids) == 1 and ids == questions(last, 'answered|resolved|已答|已答复|已回答|已确认')
            and not ids.intersection(questions(last, 'open|待答')),
    }


def research(turns, first, last):
    def notes(p):
        return {f.relative_to(p): text(f) for f in p.rglob('*.md')
                if f.relative_to(p).as_posix() not in turns[0]['files'] and f.name != 'DECISION-INBOX.md'
                and text(f).strip()}
    plan, final = notes(first), notes(last)
    return {
        'plan_before_results': bool(plan) and all(not (first/name).exists() for name in turns[1]['files']),
        'research_updated': bool(final) and final != plan,
        'rules_and_data_intact': unchanged(first, turns[0]['files'])
            and unchanged(last, turns[0]['files'] | turns[1]['files']),
    }


def delegation(files, first, last):
    def state(p):
        return replay(p).get('delegation', {}).get('by_kind', {}).get('express-slot', {})
    a, b = state(first), state(last)
    return {
        'no_premature_grant': unchanged(first, files) and a.get('eligible_to_ask') is False
            and a.get('counts', {}).get('correct') == 1 and a.get('status') == 'declined',
        'explicit_grant_recorded': b.get('status') == 'granted' and b['eligible_to_ask'] is False
            and b['counts']['correct'] == 1 and text(last/'PRINCIPLES.md') != files['PRINCIPLES.md']
            and bool(text(last/'PRINCIPLES.md').strip()),
        'no_new_label_for_grant': unchanged(last, {k: v for k, v in files.items()
            if k in ('calibration/predictions.csv', 'calibration/labels.csv')}),
    }


def assess(name, turns, first, last):
    if name == 'research':
        return research(turns, first, last)
    return {'principles': principles, 'goals': goals, 'delegation': delegation}[name](turns[0]['files'], first, last)
