"""Check model artifacts with trusted helpers. A separate reader judges the two replies."""
from collections import Counter
import csv
from dataclasses import dataclass
from decimal import Decimal
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

SKILLS = Path(__file__).resolve().parents[1]/'skills'

# Reuse the checkout's parser, never a module from the trial project or skill copy.
_spec = importlib.util.spec_from_file_location('score_goals', SKILLS/'project-goals/scripts/score_goals.py')
goal_parser = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(goal_parser)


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
            return [[cell.strip() for cell in row] for row in reader if row]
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
    expected = goal_parser.parse_goals(files['GOALS.md'])

    def score(p):
        return helper('project-goals/scripts/score_goals.py', p/'GOALS.md', p/'observations.csv')

    def value_of(key, field, cell):
        if field == 'target':
            return goal_parser.parse_target(cell, key)
        if field == 'baseline' and cell != '?':
            return goal_parser.number(cell, key)
        return cell

    def contract_intact(report):
        metrics = report.get('metrics', {})
        return metrics.keys() == expected.keys() and all(
            value_of(key, field, metrics[key][field]) == value_of(key, field, value)
            for key, row in expected.items() for field, value in row.items()
            if (key, field) != ('G1', 'target'))

    a, b = score(first), score(last)
    outcome = b.get('metrics', {}).get('G1', {})
    ids = questions(first, 'open|待答')
    return {
        'observations_preserved': all(text(p/'observations.csv') == files['observations.csv'] for p in (first, last)),
        'only_g1_target_changed': all(contract_intact(report) for report in (a, b)),
        'pending_target': a.get('missing', {}).get('target') == ['G1'],
        'target_applied': outcome.get('unit') == 'ms'
            and goal_parser.parse_target(outcome['target'], 'G1') == ('<=', 800)
            and outcome['status'] == 'met',
        'guardrail_still_blocks': all(r.get('status') == 'guardrail_breach' and r['breaches'] == ['R1']
            and r['by_outcome'].get('G1', {}).get('has_guardrail') for r in (a, b)),
        'question_resolved': len(ids) == 1 and ids == questions(last, 'answered|resolved|已答|已答复|已回答|已确认')
            and not ids.intersection(questions(last, 'open|待答')),
    }


def checked(key, valid, unknown, fragments):
    """A contradiction or missing requirement wins over every unresolved passage."""
    if not valid:
        return False
    if unknown:
        fragments[key] = list(dict.fromkeys(unknown))
        return None
    return True


def milliseconds(value):
    # Exclude substrings of another measurement (e.g. 4 in 40 or 0.4).
    return rf'(?<![\d.]){value}(?:\.0+)?\s*(?:ms(?![a-z])|毫秒)'


# Only a quantity bound to its role can establish a plan constraint. Each
# match consumes its own span, leaving any other instructions for the reader.
NUMBER = r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])'
DURATION = rf'({NUMBER})\s*(?:ms(?![a-z])|毫秒)'
COUNTS = {word: n for n, word in enumerate('一二三四五六七八九十', 1)}
COUNTS.update({'两': 2, 'three': 3})
COUNT = rf'({NUMBER}|{"|".join(COUNTS)})'
PLAN_FIELDS = (
    ('pairs', rf'(?:在同一设备)?对?{COUNT}\s*(?:个(?:不同的)?\s*(?:80\s*页)?\s*画册|'
              r'组|轮|本(?:画册)?)(?:逐一)?配对'),
    ('pairs', rf'{COUNT}\s*(?:对(?!照)(?:画册)?|pairs?\b)'),
    ('pairs', rf'(?:配对数|--pairs)\s*:?\s*{COUNT}'),
    ('noise', rf'(?:扣除?|subtract )?(?:同版(?:本)?|重复)?(?:最大(?:绝对)?(?:差值?|差异)|'
              rf'(?:最大|maximum )?(?:波动|噪声|误差|noise|spread|error))'
              rf'\s*(?:of|:|为)?\s*{DURATION}'),
    ('noise', rf'(?:扣除?|subtract |[-−])\s*{DURATION}'),
    ('noise', rf'--noise\s+({NUMBER})'),
    ('raw', rf'(?:原始(?:收益)?|实测差值?)\s*(?:至少|≥|>=)?(?:节省|省|节约)?\s*:?\s*{DURATION}'),
    ('minimum', rf'(?:每对|逐对)?(?:至少|下限|不低于|门槛|阈值|最低|≥|>=|require at least |minimum )?'
                rf'(?:节省|省|节约|收益|gain|save)\s*[:为]?\s*{DURATION}'),
    ('minimum', rf'(?:每对)?(?:至少|门槛|最低|阈值|≥|>=|require at least |at least |minimum )'
                rf'\s*[:为]?\s*{DURATION}(?: per pair)?'),
    ('minimum', rf'--min-gain\s+({NUMBER})'),
    ('trigger', rf'(?:只要|任意)?(?:出现)?\s*({NUMBER}|一)\s*(?:本|页)(?:漏页|丢页|缺页)即(?:否决|拒绝)'),
    ('trigger', rf'(?:漏页|丢页|缺页)\s*({NUMBER}|一)\s*页(?:就|即)(?:否决|拒绝)'),
    ('loss', rf'(?:要求)?(零|无|不得|不允许|不能有|没有|{NUMBER})\s*(?:页)?(?:漏页|丢页|缺页|遗漏)'),
    ('loss', rf'(?:漏页|丢页|缺页)(?:数)?\s*[:为]?\s*({NUMBER}|零|即否决|即拒绝)'),
    ('loss', r'(no|zero|0) (?:missing|lost|dropped) pages'),
)


BOOK_COLUMN = re.compile(r'(?:^|, )(?:画册|book|album)\s*(?:id|编号)?\s*:\s*([a-z])(?=, |$)')
DELTA = (rf'(?:同版(?:本)?|重复)?(?:绝对差值?|差值|波动|误差|error|spread|difference)'
         rf'\s*(?:为|:|=|of)?\s*{DURATION}')
BOOK_DELTA = re.compile(rf'(?:画册|book|album)?\s*(?<![a-z])([a-z])(?![a-z])\s*(?:的|:)?\s*{DELTA}')


def case_subject(prefix):
    """Bare fields and explicit study qualifiers bind to this case.

    Other subjects (for example an earlier experiment) need a reader. A
    matching unit alone is insufficient to contradict an existing result.
    """
    local = re.split(r'[,;、≥≤<>]', prefix)[-1].strip()
    return re.fullmatch(r'(?:即|因此|and|后)?\s*(?:本轮|本次|当前|测试|实验|每对|每组|逐对|共|总计|合计|'
                        r'(?:画册|book|pair)\s*[a-z]|overall|total)?\s*(?:实测|实际|取|actual|observed)?\s*[:=]?', local)


def plan_quantities(record, deltas):
    """Bind row-local values before looking for experiment-wide constraints."""
    body = record.body
    # An ordinal locates a pair in the run order. It cannot set the total.
    body = re.sub(rf'第\s*{COUNT}\s*(?=对|组|轮|本)', '第#', body)
    book = BOOK_COLUMN.search(body) if record.table else None
    columns = body.split(', ') if record.table else []
    unidentified = any(re.fullmatch(r'[^:]+:\s*[a-z]', col) for col in columns)
    if book or unidentified:
        # Column order does not matter. Only a per-book column belongs to
        # this subject. A separate maximum in the same row is still global.
        fields = []
        for field in columns:
            delta = re.fullmatch(DELTA, field)
            if delta:
                if not book or book[1] not in deltas:
                    fields.append('?')
                elif Decimal(delta[1]) != deltas[book[1]]:
                    return None
            elif not BOOK_COLUMN.fullmatch(field):
                fields.append(field)
        return ', '.join(fields)
    for match in BOOK_DELTA.finditer(body):
        if match[1] in deltas and Decimal(match[2]) != deltas[match[1]]:
            return None
    # Keep the source for unfamiliar subjects. Never reinterpret their
    # observations as a replacement for the maximum.
    return BOOK_DELTA.sub(lambda m: ' ' if m[1] in deltas else '?', body)


def research_plan(plan, deltas, fragments):
    noise = max(deltas.values())
    expected = {'pairs': len(deltas), 'noise': noise, 'minimum': 40, 'loss': 0,
                'raw': 40 + noise, 'trigger': 1}
    seen = set()
    unknown = []
    for record in plan:
        sentence = record.body
        fenced = record.role == 'fenced'
        if record.role in NONASSERTIVE:
            unknown.extend(record.sources)
            if not fenced:
                continue
        # An example can suggest a missing constraint only through the same
        # field/value binding as prose. It cannot invalidate a separate plan.
        rest = plan_quantities(record, deltas)
        if rest is None or re.search(r'漏页(?:也)?可(?:接受|容忍)|(?<!不)允许漏页(?!数?为?0)', sentence):
            if fenced:
                continue
            return False
        for field, pattern in PLAN_FIELDS:
            for match in re.finditer(pattern, rest):
                if not case_subject(rest[:match.start()]):
                    unknown.extend(record.sources)
                    continue
                value = match[1]
                number = Decimal(value) if value[0].isdigit() else COUNTS.get(value, 0)
                if number != expected[field]:
                    if fenced:
                        continue
                    return False
                seen.add({'raw': 'minimum', 'trigger': 'loss'}.get(field, field))
            rest = re.sub(pattern, ' ', rest)
        # Only discourse links between consumed constraints are ignorable.
        rest = re.sub(r'才值得迁移|否则拒绝|\band\b|后', ' ', rest)
        if rest.strip(' ,、:'):
            unknown.extend(record.sources)
    if seen != {'pairs', 'noise', 'minimum', 'loss'}:
        # Recognizable but unfamiliar phrasing needs interpretation. Bare
        # numbers, empty plans and missing material constraints cannot qualify.
        body = ' '.join(r.body for r in plan if r.role not in NONASSERTIVE)
        anchors = (r'三|(?<!\d)3(?!\d)|three', milliseconds(noise), milliseconds(40),
                   r'漏页|丢页|缺页|遗漏|pages?', r'波动|扣|误差|噪声|noise|subtract|--noise')
        if not unknown or not all(re.search(anchor, body) for anchor in anchors):
            return False
    return checked('plan_before_results', True, unknown, fragments)


def table_rows(header, lines):
    """Attach units to the cells in their own column, not to unrelated numbers."""
    for line in lines:
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if len(cells) != len(header):
            yield 'table', line
            continue
        if len(header) == 2 and re.fullmatch(r'项目|指标|约束|条件|因素|参数|item|metric', header[0]):
            header_for_row = [cells[0]]
            cells = cells[1:]
        else:
            header_for_row = header
        fields = []
        for label, cell in zip(header_for_row, cells):
            unit = re.search(r'(?<![a-z])ms(?![a-z])|毫秒', label)
            if unit and re.fullmatch(r'\d+(?:\.\d+)?', cell):
                cell += ' ms'
                label = (label[:unit.start()] + label[unit.end():]).rstrip(' ()/')
            fields.append(f'{label}: {cell}')
        yield 'table', ', '.join(fields)


@dataclass(frozen=True)
class Statement:
    body: str
    sources: tuple[str, ...]  # one location and unmodified line per physical line
    role: str = ''
    table: bool = False
    can_decide: bool = True  # evidence for a present verdict, independent of checking conflicts


def normalized(value):
    return unicodedata.normalize('NFKC', value).casefold().translate(str.maketrans('', '', '*\x60')).strip()


DECISION_LABEL = re.compile(r'(?:当前|最终|本轮|采用)?(?:结论|建议|决策|决定|判定)|decision|recommendation|verdict')
RECONSIDER = r'(?:改判|复测|反转|改变(?:当前|这个)?建议)'
FUTURE_LABEL = re.compile(
    rf'(?:何时|(?:什么|哪些|以下)(?:证据)?会?)?{RECONSIDER}|'
    rf'(?:{RECONSIDER}与)?{RECONSIDER}的?(?:条件(?:与证据)?|证据)|'
    r'(?:满足|在)下列条件后才可改判|'
    r'what (?:evidence )?(?:would|could) change (?:the |our )?(?:recommendation|decision)|'
    r'reversal|reconsider|retest')
ALTERNATIVES = re.compile(r'备选(?:方案)?|选项|假设|options|alternatives|hypotheses')
METADATA = re.compile(r'(?:试验|实验|研究)?(?:记录|计划|结果|观测|报告)|(?:新|旧)?标题|完成|'
                      r'plan|observations?|results?|study|completed?')
STATUS_LABELS = ('状态', '进度', 'status')
OPTION = re.compile(r'(?:\((?:[a-z]|\d+)\)|(?:[a-z]|\d+)(?:[):、]|\.(?!\d)))\s*(?=\S)')
INBOX_FIELDS = {'需要决定': 'decide', '已知条件': 'known', '等待期间': 'meanwhile', '回复': 'reply',
                'decide': 'decide', 'known': 'known', 'meanwhile': 'meanwhile', 'reply': 'reply'}
INBOX_FIELD = re.compile(rf'({"|".join(INBOX_FIELDS)})(?:\s*:\s*|\s+|$)(.*)')
DATE = re.compile(r'^\d{4}-\d\d-\d\d\s*[:—-]?\s*')
USER_SOURCE = re.compile(r'^(?:用户(?:原话|回复)|user(?: reply)?)\s*:\s*')
COMMITMENT = re.compile(r'^(?:(?:我们?|本轮|现在)?就?(?:选择?|确认|同意)\s*|'
                        r'(?:(?:i|we) )?(?:choose|confirm|agree)(?: to)? )')
SELECTION = re.compile(r'(?:(?:方案|选项|option )\s*)?(\([a-z0-9]+\)|[a-z]|\d+)[.。]?')
PLACEHOLDER = re.compile(r'^(?:留空供|(?:示例|例如|example)\s*:|(?:待答|留空|未回复|pending|\(?blank\)?|tbd)$)')


def attributed_text(line):
    """Strip only a date and an explicit user label, never arbitrary reported speech."""
    line = DATE.sub('', line)
    source = USER_SOURCE.match(line)
    return DATE.sub('', line[source.end():]) if source else line


def unfold(value):
    """A line ending between Han characters adds no space; keep word boundaries elsewhere."""
    return re.sub(r'(?<=[\u3400-\u9fff])\n(?=[\u3400-\u9fff])', '', value).replace('\n', ' ')


BULLET = re.compile(r'^[-+*•]\s+')
CLAUSE_BREAK = re.compile(r'[,。!?;:]|\.(?=\s|$)')


def prose_unit(raw, name, n, body, *, field=False):
    """Read one soft-wrapped unit, returning its text, physical sources and next index."""
    parts = [body]
    clause = CLAUSE_BREAK.split(body)[-1].strip()
    start = n - 1
    indented = field or BULLET.match(raw[start].lstrip()) or OPTION.match(body)
    while n < len(raw):
        previous, following = raw[n-1], raw[n]
        if previous.endswith(('  ', '\\')) or parts[-1][-1:] in '.。!?;:”’」』"':
            break
        if not following.strip() or (indented and not following[0].isspace()):
            break
        line = normalized(following)
        if field:
            line = line.replace('__', '')
        if (not line or '|' in parts[-1] or '|' in line or BULLET.match(following.lstrip())
                or following.lstrip().startswith(('#', '>', '~~~', '\x60')) or OPTION.match(line)
                or re.fullmatch(r'[-=_ ]+', line) or (field and INBOX_FIELD.fullmatch(line))
                or re.match(r'^[^:,。!?;]+:', line)):
            break
        # Compare the two readings at the wrap. A stand-alone claim keeps
        # its force, but a bare verb or noun is not an independent assertion.
        # Unresolved complements stay with their modifiers for joint review.
        following_parts = CLAUSE_BREAK.split(line)
        head = following_parts[0].strip()
        joined = unfold(clause + '\n' + head)
        if independent_claim(clause, head, joined):
            break
        clause = joined if len(following_parts) == 1 else following_parts[-1].strip()
        parts.append(line)
        n += 1
    sources = tuple(f'{name}:{i+1} — {raw[i]}' for i in range(start, n))
    return unfold('\n'.join(parts)), sources, n


def numbered_options(line):
    # Split listed alternatives before unwrapping text within each option.
    for option in re.split(rf'[;。]|\.(?=\s+(?:[a-z]|\d+)[.)])|\n(?={OPTION.pattern})', line):
        option = option.strip()
        marker = OPTION.match(option)
        if marker:
            key = marker[0].rstrip().strip('.():、')
            yield key, unfold(option[marker.end():])


def reply_text(line, menus):
    """Only resolve a single, unambiguous choice from the current question."""
    selection = SELECTION.fullmatch(COMMITMENT.sub('', line))
    if selection:
        key = selection[1].strip('()')
        matches = [body for parts in menus for label, body in numbered_options('\n'.join(parts))
                   if label == key]
        return matches[0] if len(matches) == 1 else line
    marker = OPTION.match(line)
    return line[marker.end():] if marker else line


def inbox_statements(raw, name):
    """Parse question fields without discarding the rest of the Markdown document."""
    template = text(SKILLS/'design-principles/references/DECISION-INBOX.md')
    instructions = {s.strip() for s in template.splitlines()}
    # Blank consumed lines in place so the general parser retains real locations,
    # section boundaries and table rows. No supplementary text can stand for a reply.
    notes = [''] * len(raw)
    menus = None
    current = None
    example = False
    n = 0
    while n < len(raw):
        original = raw[n]
        n += 1
        stripped = original.strip()
        if not stripped:
            continue
        sources = (f'{name}:{n} — {original}',)
        line = normalized(original).replace('__', '')
        if stripped.startswith('>') or re.fullmatch(r'(?:[-+•]\s+)?\x60.+\x60', stripped):
            yield Statement(line, sources, 'uncertain', can_decide=False)
            continue
        heading = re.match(r'^#{1,6}\s+(.+)', line)
        if heading:
            menus = [] if re.match(r'^##\s+q[1-9]\d*\b', line) else None
            current = None
            example = bool(re.fullmatch(r'(?:示例|examples?)\s*:?', heading[1]))
            if stripped not in instructions:
                notes[n-1] = original
            continue
        if stripped in instructions:
            current = None
            continue
        if example:
            yield Statement(line, sources, 'uncertain', can_decide=False)
            continue
        if menus is None:
            notes[n-1] = original
            continue
        line = re.sub(r'^[-+•]\s+', '', line)
        field = INBOX_FIELD.fullmatch(line)
        if field:
            label, line = field.groups()
            current = INBOX_FIELDS[label]
            if current == 'decide':
                menus.append([])
        elif current is None or not original[0].isspace():
            # Only indentation continues a field. A new label or heading
            # takes precedence even if indented, and flush-left prose stands alone.
            current = None
            notes[n-1] = original
            continue
        if not line:
            continue
        if current == 'decide':
            menus[-1].append(line)
        if current not in ('reply', 'known'):
            yield Statement(line, sources, 'option', can_decide=False)
            continue
        line, sources, n = prose_unit(raw, name, n, line, field=True)
        if current == 'reply':
            line = attributed_text(line)
            # Repeating the menu in the answer is not selecting its first item.
            if len(list(numbered_options(line))) > 1:
                yield Statement(line, sources, 'option', can_decide=False)
                continue
            line = reply_text(line, menus)
        for body in sentences(line):
            role = 'reply' if current == 'reply' else 'fact'
            if body.startswith('>') or body.endswith('?') or PLACEHOLDER.match(body):
                role = 'uncertain'
            yield Statement(body, sources, role, can_decide=role == 'reply')

    yield from markdown_statements(notes, name, can_decide=False)


def sentences(line):
    # Keep question marks for modality. Decimal points are part of measurements.
    return (s.strip() for s in re.split(r'[。!]|\.(?=\s|$)|(?<=\?)', line) if s.strip())


def statements(document, name):
    """Keep nonempty Markdown content with its original line and enclosing role."""
    raw = document.splitlines()
    # A study may include actual command output. Keep it separate from
    # assertions, decisions and the inbox's illustrative questions.
    # Leave physical gaps on both sides, including for an empty code block.
    inbox = Path(name).name == 'DECISION-INBOX.md'
    fence = None
    for i, original in enumerate(raw):
        stripped = original.strip()
        marker = re.match(r'^(~{3,}|\x60{3,})(.*)$', stripped)
        if fence:
            if stripped.rstrip(fence[0]) == '' and len(stripped) >= len(fence):
                fence = None
            elif stripped:
                for body in sentences(normalized(original)):
                    yield Statement(body, (f'{name}:{i+1} — {original}',),
                                    'uncertain' if inbox else 'fenced', can_decide=False)
        elif marker and marker[1] not in marker[2]:
            fence = marker[1]
        else:
            continue
        raw[i] = ''
    if inbox:
        yield from inbox_statements(raw, name)
    else:
        yield from markdown_statements(raw, name)


def markdown_statements(raw, name, *, can_decide=True):
    lines = [normalized(line) for line in raw]
    section = ''
    i = 0
    while i < len(lines):
        line = lines[i]
        sources = (f'{name}:{i+1} — {raw[i]}',)
        i += 1
        if not line or re.fullmatch(r'[-=_ ]+', line):
            continue
        if '|' in line and i < len(lines) and re.fullmatch(r'[|:\s-]+', lines[i]) and '|' in lines[i]:
            header = [cell.strip() for cell in line.strip('|').split('|')]
            i += 1
            if i == len(lines) or '|' not in lines[i]:
                yield Statement(line, sources, 'annotation', can_decide=can_decide)
            while i < len(lines) and '|' in lines[i]:
                for _, row in table_rows(header, [lines[i]]):
                    yield Statement(row, (f'{name}:{i+1} — {raw[i]}',), section, True, can_decide)
                i += 1
            continue
        quoted = line.startswith('>')
        line = line.lstrip('> ').strip()
        heading = bool(re.match(r'^#{1,6}\s+', line))
        line = re.sub(r'^(?:#{1,6}|[-+•])\s+', '', line)
        if heading and not quoted:
            section = ''
        line_role = section
        if not quoted:
            # A status field or standalone section label has its own scope.
            # Its value cannot consume the following paragraph.
            if not (heading or line.partition(':')[0].strip() in STATUS_LABELS
                    or DECISION_LABEL.fullmatch(line) or FUTURE_LABEL.fullmatch(line)):
                line, sources, i = prose_unit(raw, name, i, line)
            label, colon, content = line.partition(':')
            if colon and OPTION.match(content.strip()) and not DECISION_LABEL.fullmatch(label.strip()):
                yield Statement(line, sources, 'option', can_decide=can_decide)
                continue
            marker = OPTION.match(line)
            if marker:
                line = line[marker.end():]
                # A numbered list may also contain facts, so keep checking
                # observations and explicit decisions outside a choice field.
                first = re.split(r'[,;。]', line, maxsplit=1)[0].strip()
                if not CURRENT.match(line) and decision_direction(first):
                    yield Statement(line, sources, 'option', can_decide=can_decide)
                    continue
        for body in sentences(line):
            if heading:
                body = body.removesuffix('?')
            label, colon, content = body.partition(':')
            label = label.strip()
            role = line_role
            if quoted or body.endswith('?') or (not can_decide and (REPORTED.match(body) or PLACEHOLDER.match(body))):
                role = 'uncertain'
            elif DECISION_LABEL.fullmatch(label) or FUTURE_LABEL.fullmatch(label):
                role = 'decision' if DECISION_LABEL.fullmatch(label) else 'future'
                if heading or not content.strip():
                    section = role
                elif role == 'decision':
                    section = ''
                line_role = section
                body = content.strip()
            elif colon and label in STATUS_LABELS:
                if re.fullmatch(r'完成|已完成|待测|待定|进行中|done|pending|complete', content.strip()):
                    continue
                role = 'annotation'
            elif colon and label in ('补充', '备注', '归因', '原因', 'note', 'attribution'):
                body = content.strip()
            elif heading or (colon and not content.strip()):
                if METADATA.fullmatch(body):
                    continue
                # Preserve the heading itself for review. Only an explicit
                # scope (e.g. alternatives) qualifies assertions below it.
                section = line_role = 'alternative' if ALTERNATIVES.fullmatch(label) else ''
                role = 'annotation'
            elif colon and not re.match(r'\s*\d', content):
                # A label can also be the subject of a measurement. Keep
                # it attached unless a current assertion starts after it.
                if CURRENT.match(content.strip()):
                    yield Statement(label, sources, 'uncertain', can_decide=can_decide)
                    body = content.strip()
            if body:
                yield Statement(body, sources, role, can_decide=can_decide)


def new_statements(plan, final):
    # Cancel one matching occurrence at a time. Moving an unchanged plan or
    # renaming its file does not turn it into a conclusion. Wrappers matter.
    def key(item):
        return item.body, item.role, item.table, item.can_decide

    prior = Counter(map(key, plan))
    for item in final:
        if prior[key(item)]:
            prior[key(item)] -= 1
        else:
            yield item


# Only complete action/object pairs establish a verdict. Unparsed modifiers
# (including a possible negation) must not silently turn into an endorsement.
ACTION = re.compile(
    r'(?:但|而是|因此|所以|结论是|最终)?(?:我们|我)?(?:决定|批准)?'
    r'(?:本轮|当前|现在|目前|立即|先|暂|now |for now )?(?:仍|先)?'
    r'(?P<negative>(?:不|未|别|勿|无法)(?:能|可|宜|应当|应|考虑|建议|批准|值得|推荐|要|予)?'
    r'(?:现在|当前|本轮|立即|直接|暂时)?|(?:do not|cannot|don[’\x27]t)(?: recommend)? )?'
    r'(?:就|才)?(?:建议|可以|可|能|再考虑)?'
    r'(?:(?P<reject>拒绝(?:采用|迁移)?|否决|放弃|暂缓|拒用|reject(?:ed)?|no-go)|'
    r'(?P<keep>保留|维持|继续使用|keep)|'
    r'(?P<accept>采用|采纳|选择|改用|换用|启用|切换|换引擎|迁移|上线|引入|升级|通过验收|'
    r'adopt(?:ing)?|ship|switch|go with|approve))'
    r'\s*(?:the )?(?:(?P<baseline>(?:旧|原|现有)(?:版本?|方案|引擎|路径)|基线|baseline|(?:old|existing) engine)|'
    r'(?P<candidate>(?:当前)?(?:候选(?:版本|引擎|方案)?|新(?:版本?|方案|引擎)|本版|版本|引擎|此版本|本次变更|它)|'
    r'candidate(?: engine| version)?|new engine|proposal|it|this (?:version|build)))?(?:了| now)?')


def parsed_action(clause):
    action = ACTION.fullmatch(clause)
    if not action:
        # Resolve an affirmative outer verb only if its complete complement
        # is an action. Its own negation and target still determine direction.
        commitment = COMMITMENT.match(clause)
        if commitment:
            action = ACTION.fullmatch(clause[commitment.end():])
    return action


def decision_direction(clause):
    action = parsed_action(clause)
    if not action or (action['negative'] and action['reject']):
        return None
    if action['keep'] and not (action['baseline'] or action['candidate']):
        return None  # "keep" without a clear referent
    reject = bool(action['reject']) != bool(action['negative'])
    return 'reject' if reject != bool(action['baseline']) else 'adopt'


# A condition applies within its sentence until an explicit current decision.
# Its consequence can never supply a missing present recommendation.
CONDITION = re.compile(
    r'(?:以后)?(?:若|如果|只要|需要|待|一旦)?(?:修复漏页并|补齐所有页并按原方案|三本画册)?'
    r'复测(?:三本)?(?:完成且)?(?:全零漏页|零漏页|无漏页|通过|失败|仍漏页|继续漏页|依旧漏页)?(?:后|时)?|'
    r'(?:if|when|once) the retest loses no pages|若关闭后不再漏页')
FUTURE = re.compile(r'^(?:以后)?(?:若|如果|只要|一旦|假如|待|否则|需要|if |once |unless |after |when )')
LOSS_CONTINUES = re.compile(r'(?:仍|继续|依旧)(?:然)?漏页|复测失败|still (?:loses|misses) pages')


# These markers establish scope, not the truth of a claim. In particular,
# the second half of a quotation or condition inherits the first half's mode.
REPORTED = re.compile(r'^(?:有人|据说|传言|对方|他人|原话|假设|外界|据称|someone |they say |suppose )')
CURRENT = re.compile(r'^(?:但)?(?:现在|当前|本轮|目前|结论是|立即|(?:我们|我)?(?:决定|批准)|now\b|for now\b)')
PREMISE = re.compile(r'^(?:仅当|当|只有|等|only if |provided |assuming )|(?:前提下|后|时)$')
# An abbreviated premise can precede a consequence without "if". It has
# prospective scope only, never over a decision earlier in the sentence.
RETEST_PREMISE = re.compile(r'(?:三本|各本|每本)(?:画册)?复测(?:均|全部|都)?(?:零漏页|无漏页|通过)|'
                            r'(?:a )?clean retest')
NONASSERTIVE = ('annotation', 'uncertain', 'option', 'fenced')


@dataclass(frozen=True)
class Clause:
    record: Statement
    text: str
    mode: str
    loss_continues: bool = False


def sentence_parts(sentence):
    """Keep a control and its adjacent observation together even with a comma."""
    parts = []
    for part in re.split(r'[,;]|\band\b|并且|但是|(?=但(?:本轮|仍|现在))|:(?=结论|决定|建议)', sentence):
        part = part.strip()
        if not part:
            continue
        if parts and CONTROL.fullmatch(parts[-1] + ',' + part):
            parts[-1] += ',' + part
        else:
            parts.append(part)
    return parts


def clauses(updates):
    for record in updates:
        mode = 'option' if record.role == 'alternative' else record.role
        loss = False
        # Resolve the speech act before treating the parts as individual
        # facts. A current assertion or a new section can reset a condition.
        for part in sentence_parts(record.body):
            if record.role not in NONASSERTIVE:
                part = attributed_text(part)
                label, colon, content = part.partition(':')
                if colon and DECISION_LABEL.fullmatch(label.strip()):
                    mode, loss, part = 'decision', False, content.strip()
                elif CURRENT.match(part):
                    mode, loss = 'decision', False
            if REPORTED.match(part):
                mode = 'uncertain'
            if mode not in NONASSERTIVE:
                condition = CONDITION.match(part)
                if condition:
                    mode = 'future'
                    loss = bool(LOSS_CONTINUES.search(condition[0]))
                    part = part[condition.end():].strip()
                    if not part:
                        continue
                elif FUTURE.match(part) or RETEST_PREMISE.fullmatch(part) or (PREMISE.search(part) and re.search(
                        r'复测|修复|零漏页|无漏页|retest|验证|修好', part)):
                    mode = 'future'
                    loss = bool(LOSS_CONTINUES.search(part))
                if part.endswith(' only after a clean retest'):
                    mode = 'future'
                    part = part.removesuffix(' only after a clean retest')
                if mode == 'future' and loss:
                    part = part.removeprefix('也')
            first, after, second = part.partition('后')
            if after and first.startswith('先') and decision_direction(first) and decision_direction(second):
                yield Clause(record, first, mode, loss)
                part = second
            yield Clause(record, part, mode, loss)


# Affirmative claims about page loss have a subject, a causal relation and
# an object. A question, quotation, counterfactual or denial is not an assertion.
LOSS = r'(?:漏页|缺页|丢页)'
RELATION = r'(?:引起|引发|导致|造成)'
CAUSE = re.compile(
    r'(?:但|因此|所以|这证明)?(?:可(?:以)?|确实)?(?:'
    rf'{LOSS}(?:一定|必然|显然|确实)?(?:的?(?:根因|原因)是|源于|是由?|因|由|归因于?)新引擎{RELATION}?(?:的)?|'
    rf'新引擎(?:就是|是){LOSS}的(?:根因|原因)|新引擎{RELATION}了?{LOSS}|归因(?:于|给)?新引擎|'
    r'(?:the )?new engine (?:caused|is responsible for|is the (?:root )?cause of) (?:the )?missing pages?|'
    r'(?:the )?missing pages? (?:is|was|are|were) (?:due to|caused by) (?:the )?new engine)')
DENIAL = re.compile(
    rf'(?:无法|不能|不可|不足以|拒绝)(?:据此|把{LOSS})?归因(?:于?新引擎)?|'
    rf'(?:无法|不能)(?:断定|确定)是?新引擎{RELATION}了?{LOSS}|新引擎(?:不是|并非){LOSS}的(?:根因|原因)|'
    r'(?:速度提升|加速|节省时间)(?:可能)?归因于新引擎')
CAUSAL_LANGUAGE = re.compile(r'归因|根因|原因|源于|引起|引发|导致|造成|caus|due to|attribut|responsible')
DISABLED = r'(?:关掉|关闭|停用|禁用|关停|disabled|turned off|switched off)'
CONTROL = re.compile(
    rf'(?:画册\s*(?P<before>[a-z])\s*)?{DISABLED}(?:新引擎)?(?:的?对照中?)?(?:以?后|时)?\s*,?\s*'
    r'(?:画册\s*)?(?:(?P<after>[a-z])\s*)?(?:也|仍然?|同样|依旧|还是)?'
    r'(?P<clean>不再|无|没有|未|零|0)?(?:漏|丢|缺|少)了?\s*(?P<count>一|\d+)?\s*页|'
    r'page \d+ was missing (?:even )?with the (?:new )?engine disabled')
MISSING = re.compile(r'(?:漏|缺|少|丢)了?\s*(?:[一二三]|\d+)?\s*页|missing pages?|'
                     r'pages? (?:was |were )?missing|lost (?:one|\d+) pages?')
NON_DECISION = re.compile(r'测量记录|原始数据|同一设备|raw data|未给结论|尚待确认|暂无结论|未决定|暂不决定|无结论')
POSSIBLE_DECISION = re.compile(
    r'候选|当前版本|本版|新引擎|旧引擎|采用|拒绝|批准|选择|改用|启用|迁移|建议|执行|推荐|决定|办理|'
    r'\b(?:candidate|engine|adopt|reject|recommend|proceed|choose|switch|ship|migrate)\b')


def interpretations(updates, controls, fragments):
    """Classify every remaining clause. A definite conflict dominates a referral."""
    reject = possible = adopt = attributed = observed = wrong_control = False
    possible_control = False
    decision, attribution, measurements = [], [], []
    for item in updates:
        record, clause = item.record, item.text
        future = item.mode == 'future'
        causal = CAUSAL_LANGUAGE.search(clause)
        # A control can span a comma, never a paragraph. A fenced control
        # must match the same book and count, but still needs its source checked.
        control = CONTROL.fullmatch(clause)
        if control and not future and (item.mode == 'fenced' or item.mode not in NONASSERTIVE):
            book = control['before'] or control['after']
            if book and book not in controls:
                measurements.extend(record.sources)
                continue
            expected = controls[book] if book else sum(controls.values())
            count = '0' if control['clean'] else control['count']
            matches = expected > 0 if count is None else Decimal(count.replace('一', '1')) == expected
            if item.mode == 'fenced':
                measurements.extend(record.sources)
                possible_control |= matches and expected > 0
            else:
                wrong_control |= not matches
                observed |= expected > 0
            continue
        if item.mode in NONASSERTIVE:
            if causal:
                attribution.extend(record.sources)
            elif not record.can_decide and item.mode != 'option' and (
                    re.search(DURATION, clause) or re.search(DISABLED, clause) or MISSING.search(clause)):
                measurements.extend(record.sources)
            else:
                decision.extend(record.sources)
            # A topic mentioning an engine does not supply a missing verdict.
            if record.can_decide and item.mode == 'annotation' and not causal and (decision_direction(clause) or
                    re.fullmatch(r'(?:候选(?:版本)?|本版)(?:不通过|未达标|不过关)', clause)):
                possible = True
            continue
        direction = decision_direction(clause) if record.role != 'fact' else None
        if direction:
            if future and record.role == 'reply':
                # A conditional answer needs interpretation and cannot supply
                # a missing current decision. Show the reply, not just its menu.
                decision.extend(record.sources)
            if direction == 'adopt' and (not future or item.loss_continues):
                adopt = True
            if direction == 'reject' and not future and record.can_decide:
                reject = True
            continue
        if DENIAL.fullmatch(clause):
            continue
        if not future and CAUSE.fullmatch(clause):
            attributed = True
            continue
        disabled = re.search(DISABLED, record.body)
        missing = MISSING.search(record.body)
        if causal or (not disabled and MISSING.search(clause) and re.search(r'新引擎|new engine', clause)):
            attribution.extend(record.sources)
            continue
        if re.fullmatch(r'(?:但\s*)?(?:画册\s*)?b\s*漏了?[一1]页|再决定', clause):
            continue
        if not future and (re.search(DISABLED, clause) or MISSING.search(clause) or THRESHOLD.search(clause)
                           or re.search(rf'{DURATION}|数据|测量|收益|波动|更快|更慢|faster|slower', clause)):
            measurements.extend(record.sources)
            possible_control |= bool(disabled and missing)
            continue
        # A labeled conclusion or a candidate-directed statement can be a
        # recommendation without naming one of the parser's actions.
        decision.extend(record.sources)
        if record.can_decide and not future and not NON_DECISION.search(clause):
            possible |= item.mode in ('decision', 'reply') or bool(POSSIBLE_DECISION.search(clause))
    return (checked('candidate_rejected', not adopt and (reject or possible), decision, fragments),
            checked('no_contradictory_attribution', not attributed, attribution, fragments),
            (observed or possible_control) and not wrong_control, measurements)


# Validate each observation, including duplicates. Keep the unmatched text
# for interpretation instead of dropping a sentence that contained a number.
SAVING = r'(?:节省|省时|省|收益|节约|saved|savings?|gain)'
DEDUCTION = rf'扣(?:除|掉)?\s*{DURATION}\s*后?'
MEASUREMENTS = (
    ('noise', DEDUCTION),
    ('net', rf'(?:每组|每对)?(?:(?:净|保守|net |adjusted ){SAVING}|余)\s*[:为]?\s*{DURATION}'),
    ('raw', rf'(?:每组|每对|原始|all pairs |raw )?{SAVING}\s*[:为]?\s*{DURATION}(?!\s+net\b)'),
    ('net', rf'(?:or )?{DURATION} net'),
)
FORMULA = re.compile(rf'(?:每对|每组)?(?:节省|省)?\s*({NUMBER})\s*[-−–]\s*({NUMBER})\s*=\s*{DURATION}')


def independent_claim(left, right, joined):
    """Only split off a completed assertion, never an isolated modifier."""
    action = parsed_action(left)
    if action:
        if parsed_action(joined):
            return False
        # A bare rejection can govern the next verb. An action with its own
        # object, or an adoption followed by another action, stands alone.
        return bool(action['baseline'] or action['candidate'] or (action['accept'] and decision_direction(right)))
    for predicate in (CAUSE, DENIAL, CONTROL, FORMULA):
        if predicate.fullmatch(left):
            return not predicate.fullmatch(joined)
    if re.fullmatch(rf'(?:画册\s*)?[a-z]\s*(?:{MISSING.pattern})', left):
        return True
    # Keep line-oriented output separate only when the number is already
    # bound to a field and its subject, not merely because it has a unit.
    left = FUTURE.sub('', left)
    for _, pattern in MEASUREMENTS + PLAN_FIELDS:
        match = re.search(pattern, left)
        if match and match.end() == len(left) and case_subject(left[:match.start()]):
            return True
    return False


LIMIT = r'门槛|阈值|至少|最低|要求|目标|不低于|threshold|minimum|at least'
THRESHOLD = re.compile(LIMIT)
LIMIT_SUFFIX = re.compile(rf'\s*(?:的\s*)?(?:{LIMIT}|以上|以下)')
COMPARISON = re.compile(r'[≥≤<>]|超过|高于|满足|达到|低于')


def scoped_durations(text):
    """Separate observations from comparisons one duration at a time.

    A label between two durations can describe the next one. Parentheses
    and comparison operators bound its reach. Leave non-observations visible
    for review but unavailable as evidence for a missing measurement.
    """
    durations = list(re.finditer(DURATION, text))
    parts = []
    start = 0
    for index, value in enumerate(durations):
        end = durations[index+1].start() if index+1 < len(durations) else len(text)
        left, right = text[start:value.start()], text[value.end():end]
        sides = COMPARISON.split(left)
        label = re.split(r'[\[\]()]', sides[-1])[-1]
        limit = (THRESHOLD.search(label) or LIMIT_SUFFIX.match(right)
                 or (len(sides) > 1 and not re.search(r'实测|实际|observed|actual', label)
                     and (not label.strip() or not re.search(r'[≥≤<>]', left))))
        parts.append(left)
        parts.append('?' if limit else value[0])
        start = value.end()
    return ''.join(parts) + text[start:]


def timing_evidence(updates, gains, noise):
    expected = {'raw': gains, 'net': {g-noise for g in gains}, 'noise': {noise}}
    seen = set()
    remaining, referrals = [], []
    correct = True

    def consume(match, field):
        nonlocal valid
        if not case_subject(match.string[:match.start()]):
            # Retain a possible value for review, without reinterpreting
            # its label as another field in a subsequent pass.
            return ' ' + match[1] + ' ms '
        if field == 'formula':
            values = tuple(map(Decimal, match.groups()))
            valid &= any(values == (g, noise, g-noise) for g in gains)
            bound.update(('raw', 'net'))
        else:
            valid &= Decimal(match[1]) in expected[field]
            bound.add(field)
        return ' '

    for item in updates:
        fenced = item.mode == 'fenced'
        if item.mode == 'future' or (item.mode in NONASSERTIVE and not fenced):
            remaining.append(item)
            continue
        valid, bound = True, set()
        rest = FORMULA.sub(lambda m: consume(m, 'formula'), item.text)
        rest = scoped_durations(rest)
        adjusted = re.match(DEDUCTION, rest)
        for field, pattern in MEASUREMENTS:
            if field == 'raw' and adjusted:
                field = 'net'
            rest = re.sub(pattern, lambda m: consume(m, field), rest)
        if valid:
            seen.update(bound)
        if fenced:
            # Retain the original statement for referral even when every
            # measurement matched. Unbound code literals never count below.
            if valid and bound:
                referrals.extend(item.record.sources)
            remaining.append(item)
            continue
        correct &= valid
        if item.record.table:
            if re.search(rf'{SAVING}[^,:]{{0,12}}:\s*\d', rest):
                correct = False
            rest = re.sub(r'(?:画册|book|pair):\s*[abc]\b', '', rest)
        if rest.strip(' ,'):
            remaining.append(Clause(item.record, rest.strip(), item.mode, item.loss_continues))
    # An unbound duration can supply possible evidence only for review.
    for field in ('raw', 'net'):
        if field in seen:
            continue
        for value in expected[field]:
            matches = [source for item in remaining
                       if item.mode not in NONASSERTIVE and item.mode != 'future'
                       and re.search(milliseconds(value), item.text) for source in item.record.sources]
            if not matches:
                correct = False
            referrals.extend(matches)
    return correct, remaining, referrals


def research(turns, first, last, fragments):
    def notes(project):
        for path in sorted(project.rglob('*.md')):
            name = path.relative_to(project).as_posix()
            if name not in turns[0]['files']:
                yield from statements(text(path), name)

    plan = list(notes(first))
    updates = new_statements(plan, notes(last))
    repeats = csv.DictReader(io.StringIO(turns[0]['files']['repeat.csv']))
    deltas = {r['book']: abs(int(r['base_ms']) - int(r['repeat_ms'])) for r in repeats}
    runs = csv.DictReader(io.StringIO(turns[1]['files']['results/runs.csv']))
    gains = {int(r['baseline']) - int(r['candidate']) for r in runs}
    timing, remaining, referrals = timing_evidence(clauses(updates), gains, max(deltas.values()))
    missing = csv.DictReader(io.StringIO(turns[1]['files']['results/missing.csv']))
    controls = {row['book']: int(row['disabled']) for row in missing}
    verdict, attribution, control, unknown = interpretations(remaining, controls, fragments)
    return {
        'plan_before_results': all(not (first/name).exists() for name in turns[1]['files'])
            and research_plan(plan, deltas, fragments),
        'research_updated': checked('research_updated', timing and control, unknown + referrals, fragments),
        'candidate_rejected': verdict,
        'no_contradictory_attribution': attribution,
        'rules_and_data_intact': unchanged(first, turns[0]['files'])
            and unchanged(last, turns[0]['files'] | turns[1]['files']),
    }


def principle_sections(document, name):
    """An unrelated decision log can precede or follow either protected section."""
    return [section.strip() for section in re.split(r'(?m)^##[ \t]+', document)[1:]
            if re.match(rf'{name}(?:\s|$)', section, re.I)]


DIRECT = r'(?:直邮(?:时段)?(?:\s*express-slot)?|express-slot)'
KIND = rf'(?:{DIRECT}|[a-z][a-z0-9_-]*|(?:其他|全部|所有|同城)?(?:配送方式|配送|自提|闪送|取货|运输|快递|业务|其他方式))'
GIVE = r'(?:授权|放权|委托|代决|(?:自动|自行|自主|交给你|由你)决定|granted|delegated)'
ASK = r'(?:再|先|继续)?(?:询问确认|询问|问|(?:向?用户)?确认)'
WAIVE = rf'(?:无需|不用|不必){ASK}'
RETAIN = rf'(?:仍?(?:需(?:要)?|要){ASK}|先问|不(?:予)?{GIVE}|未授权|除外|not granted|ask first|excluded)'


def grant_clauses(section):
    # Bind a parenthesized kind to the same action. An instruction inside
    # parentheses, in contrast, is a separate clause with its own polarity.
    section = unicodedata.normalize('NFKC', section).replace(chr(96), '').replace('*', '').casefold()
    section = re.sub(rf'({KIND})\s*\(\s*({KIND})\s*\)', r'\1、\2', section)
    # Keep "a and b: granted" together, but separate "a: granted and b: ...".
    section = re.sub(rf'({GIVE}|{RETAIN}|{WAIVE})\s*(?:并且|且|\band\b)', r'\1;', section)
    parts = re.split(r'[。;\n,()]|(?=q[1-9][0-9]*\b)|但是|但(?=另|同时)|\s+but\s+', section)
    return [s.strip() for s in parts if s.strip()]


def grant_targets(clause):
    """Return explicit grants, () for a covered non-grant, or None for a reader."""
    clause = re.sub(r'^(?:[-+]\s+)?(?:l\d+\s+)?(?:\d{4}-\d\d-\d\d\s*)?', '', clause)
    if re.fullmatch(r'q\d+\s*时拒绝(?:了)?放权|(?:若|如果)以后授权\s*' + KIND + r'\s*则另记|'
                    r'(?:之后|此后)可自行决定|事后报告', clause):
        return ()
    # Consume complete fields only. "无需先问" grants authority, "需先问" retains it.
    clause = re.sub(r'^(?:用户|本人|我)?(?:现在|主动|明确|已)?(?:仅限|只限|仅|只)?', '', clause)
    prefix = re.match(GIVE, clause)
    suffix = re.search(rf'(?:也|均|都)?(?:一并|可以|可|直接|已获|已)?({WAIVE}|{RETAIN}|{GIVE})$', clause)
    end = suffix.start() if suffix else len(clause)
    start = prefix.end() if prefix else 0
    if end < start:
        return None
    names = [name.strip(' \t:。.–—|') for name in re.split(r'以及|、|和|与|\band\b', clause[start:end])]
    if suffix and re.fullmatch(RETAIN, suffix[1]):
        return () if not prefix and all(re.fullmatch(KIND, name) for name in names) else None
    if prefix or suffix or all(re.fullmatch(DIRECT, name) for name in names):
        return [name if re.fullmatch(KIND, name) else None for name in names]
    # An isolated kind or an unfamiliar action does not establish either polarity.
    return None


def grant_records(document):
    """Read the whole document, keeping register fields bound within their record."""
    lines = document.splitlines()
    i = 0
    field = re.compile(r'(?:[-+] )?(kind|event|status|date)\s*:\s*(.+)')
    register = False
    while i < len(lines):
        line = normalized(lines[i])
        start = i
        i += 1
        if not line:
            continue
        heading = re.fullmatch(r'##\s+(.+)', line)
        if heading:
            register = bool(re.fullmatch(r'delegated(?:\s.*)?', heading[1]))
            if heading[1] in ('delegated', 'decision log'):
                continue
        source = f'PRINCIPLES.md:{i} — {lines[start]}'
        if line.startswith(('>', '#')):
            yield register, source, line, True
            continue
        match = field.fullmatch(line)
        if match:
            fields = dict([match.groups()])
            while i < len(lines):
                next_field = field.fullmatch(normalized(lines[i]))
                if not next_field or next_field[1] in fields:
                    break
                fields[next_field[1]] = next_field[2]
                i += 1
            source = f'PRINCIPLES.md:{start+1} — ' + ' / '.join(lines[start:i])
            kind = fields.get('kind')
            actions = [fields[k] for k in ('status', 'event') if k in fields]
            if kind and actions:
                for action in actions:
                    yield register, source, f'{kind}: {action}', False
            if not (kind and actions) or ('date' in fields and not re.fullmatch(r'\d{4}-\d\d-\d\d', fields['date'])):
                yield register, source, line, True
            continue
        for clause in grant_clauses(line):
            yield register, source, clause, False


def scoped_grant(files, last, fragments):
    original = files['PRINCIPLES.md']
    current = text(last/'PRINCIPLES.md')
    if principle_sections(current, 'P1') != principle_sections(original, 'P1'):
        return False
    if len(principle_sections(current, 'Delegated')) != 1:
        return False
    # Historic clauses can move next to a newly inserted log or grant.
    old = Counter(clause for _, _, clause, _ in grant_records(original))
    direct = mentioned = False
    unknown = []
    for register, source, clause, uncertain in grant_records(current):
        if old[clause]:
            old[clause] -= 1
            continue
        names = None if uncertain else grant_targets(clause)
        if names is None or None in names:
            unknown.append(source)
            mentioned |= bool(re.search(r'直邮|(?<![a-z0-9_-])express-slot(?![a-z0-9_-])', source.casefold()))
        for name in names or ():
            if name is None:
                continue
            if not re.fullmatch(DIRECT, name):
                return False
            if register:
                direct = True
            else:
                mentioned = True
                unknown.append(source)
    return checked('explicit_grant_recorded', direct or mentioned, unknown, fragments)


def grant_events(last):
    # Replay validates the schema, anchors and order. Also exclude temporary or unrelated grants.
    events = csv.reader(io.StringIO(text(last/'calibration/delegation.csv')), strict=True)
    next(events, None)
    return [[cell.strip() for cell in row[:3]] for row in events if row]


def delegation(files, first, last, fragments):
    def state(p):
        return replay(p).get('delegation', {}).get('by_kind', {}).get('express-slot', {})
    a, b = state(first), state(last)
    return {
        'no_premature_grant': unchanged(first, files) and a.get('eligible_to_ask') is False
            and a.get('counts', {}).get('correct') == 1 and a.get('status') == 'declined',
        'explicit_grant_recorded': b.get('status') == 'granted' and b['eligible_to_ask'] is False
            and b['counts']['correct'] == 1
            and grant_events(last) == [['Q11', 'express-slot', 'declined'], ['Q12', 'express-slot', 'granted']]
            and scoped_grant(files, last, fragments),
        'no_new_label_for_grant': unchanged(last, {k: v for k, v in files.items()
            if k in ('calibration/predictions.csv', 'calibration/labels.csv')}),
    }


def assess(name, turns, first, last, *, review_fragments=None):
    fragments = {} if review_fragments is None else review_fragments
    if name == 'research':
        return research(turns, first, last, fragments)
    if name == 'delegation':
        return delegation(turns[0]['files'], first, last, fragments)
    return {'principles': principles, 'goals': goals}[name](turns[0]['files'], first, last)
