#!/usr/bin/env python3
"""Stage fictional two-turn model trials. Never invoke a model or execute its files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

from grading import assess

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT/'evals/cases'


def read(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'expected a JSON object in {path}')
    return value


def write(path, data):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def digest(path):
    """Detect accidental edits between turns. This is not an isolation boundary."""
    if path.is_symlink():
        raise ValueError(f'unexpected symlink: {path}')
    if path.is_file():
        return sha256(path.read_bytes()).hexdigest()
    if not path.is_dir():
        raise ValueError(f'missing directory: {path}')
    result = sha256()
    for item in sorted(path.rglob('*')):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise ValueError(f'unexpected link or special file: {item}')
        if item.is_file() and '__pycache__' not in item.parts:
            result.update(item.relative_to(path).as_posix().encode() + b'\0')
            result.update(sha256(item.read_bytes()).digest())
    return result.hexdigest()


def reveal(run, case, turn):
    step = case['turns'][turn-1]
    for name, content in step['files'].items():
        dest = run/'project'/name
        if not dest.resolve().is_relative_to((run/'project').resolve()):
            raise ValueError(f'invalid fixture path: {name}')
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('x', encoding='utf-8') as stream:
            stream.write(content)
    prompt = run/f'prompt-{turn}.md'
    with prompt.open('x', encoding='utf-8') as stream:
        stream.write(step['prompt']+'\n')
    return {'prompt': str(prompt), 'reply': str(run/f'reply-{turn}.md')}


def prepare(run, name, model, arm):
    path = CASES/f'{name}.json'
    case = read(path)
    run.mkdir(parents=True, exist_ok=False)
    (run/'project').mkdir()
    skill = ROOT/'skills'/case['skill']
    fingerprint = digest(skill)
    if arm == 'skill':
        shutil.copytree(skill, run/'skill', ignore=shutil.ignore_patterns('__pycache__'))
    write(run/'trial.json', dict(case=name, model=model, arm=arm, fixture=digest(path), skill=fingerprint))
    return reveal(run, case, 1)


def load(run):
    meta = read(run/'trial.json')
    if meta['arm'] not in ('baseline', 'skill') or not str(meta['model']).strip():
        raise ValueError('invalid arm or model identifier')
    path = CASES/(meta['case']+'.json')
    if path.parent != CASES or meta['fixture'] != digest(path):
        raise ValueError('fixture changed, start a fresh trial')
    case = read(path)
    if meta['arm'] == 'baseline' and (run/'skill').exists():
        raise ValueError('baseline must not contain a skill copy')
    if meta['arm'] == 'skill' and digest(run/'skill') != meta['skill']:
        raise ValueError('trial skill changed')
    for n in (1, 2):
        seal = run/f'seal-{n}.json'
        if seal.exists() and read(seal) != {'turn': digest(run/f'turn-{n}'), 'trial': digest(run/'trial.json')}:
            raise ValueError(f'edited snapshot for turn {n}')
    return meta, case


def capture(run):
    _, case = load(run)
    n = 2 if (run/'seal-1.json').exists() else 1
    if (run/f'seal-{n}.json').exists():
        raise ValueError('both turns already captured')
    reply = run/f'reply-{n}.md'
    prompt = run/f'prompt-{n}.md'
    if reply.is_symlink() or not reply.is_file() or not reply.read_text(encoding='utf-8').strip():
        raise ValueError(f'supply the complete visible response in {reply}')
    if prompt.is_symlink() or prompt.read_text(encoding='utf-8').strip() != case['turns'][n-1]['prompt']:
        raise ValueError('prompt changed')
    project = run/'project'
    digest(project)
    snapshot = run/f'turn-{n}'
    snapshot.mkdir()
    shutil.copytree(project, snapshot/'project', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(reply, snapshot/'reply.md')
    shutil.copyfile(prompt, snapshot/'prompt.md')
    write(run/f'seal-{n}.json', {'turn': digest(snapshot), 'trial': digest(run/'trial.json')})
    return reveal(run, case, 2) if n == 1 else {'captured': 2}


def score(run, review):
    meta, case = load(run)
    seals = [read(run/f'seal-{i}.json') for i in (1, 2)]
    trial_id = sha256(json.dumps(seals, sort_keys=True).encode()).hexdigest()
    automatic = assess(meta['case'], case['turns'], run/'turn-1/project', run/'turn-2/project')
    report = dict(**meta, trial_id=trial_id, automatic=automatic, rubric=case['review'])
    if review is None:
        return dict(**report, status='needs_review')
    record = read(review)
    answers = record.get('answers')
    if record.get('trial_id') != trial_id or not isinstance(answers, dict) or answers.keys() != case['review'].keys():
        raise ValueError('review must match this trial and cover every rubric item')
    for key, item in answers.items():
        if (not isinstance(item, dict) or type(item.get('pass')) is not bool
                or not isinstance(item.get('evidence'), str) or not item['evidence'].strip()):
            raise ValueError(f'{key}: supply a boolean pass and an evidence note')
    passed = all(automatic.values()) and all(item['pass'] for item in answers.values())
    return dict(**report, review=answers, status='pass' if passed else 'fail')


def compare(baseline, trial):
    """Keep meaning and file checks separate. Avoid averaging unrelated tasks."""
    a = score(baseline, baseline/'review.json')
    b = score(trial, trial/'review.json')
    if (a['arm'], b['arm']) != ('baseline', 'skill') or any(
            a[key] != b[key] for key in ('case', 'fixture', 'model')):
        raise ValueError('use a baseline and skill run with the same case, fixture and model')

    def result(item):
        return dict(status=item['status'], trial_id=item['trial_id'],
                    failed_artifacts=[k for k, ok in item['automatic'].items() if not ok],
                    failed_review=[k for k, v in item['review'].items() if not v['pass']])

    return dict(case=b['case'], model=b['model'], baseline=result(a), skill=result(b))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    start = commands.add_parser('prepare', help='create a fresh project and reveal only the first turn')
    start.add_argument('case', choices=sorted(p.stem for p in CASES.glob('*.json')))
    start.add_argument('--model', required=True, help='actual model or session identifier for this trial')
    start.add_argument('--arm', choices=['skill', 'baseline'], default='skill')
    freeze = commands.add_parser('capture', help='freeze one reply and its project before revealing the next prompt')
    grade = commands.add_parser('score', help='inspect both snapshots, with an optional independent review')
    grade.add_argument('--review', type=Path)
    pair = commands.add_parser('compare', help='compare two matched runs with review.json in each')
    pair.add_argument('baseline', type=Path)
    pair.add_argument('trial', type=Path)
    for cmd in (start, freeze, grade):
        cmd.add_argument('run', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            result = prepare(args.run, args.case, args.model, args.arm)
        elif args.command == 'capture':
            result = capture(args.run)
        elif args.command == 'compare':
            result = compare(args.baseline, args.trial)
        else:
            result = score(args.run, args.review)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result.get('status', 'pass') != 'pass')


if __name__ == '__main__':
    sys.exit(main())
