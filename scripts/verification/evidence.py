"""Keep a portable receipt for the live examples, separate from raw diagnostics."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from .sources import source_files


def input_digest(root: Path) -> str:
    """Hash the example runner, helpers and fixture inputs, never its output."""
    root = root.resolve()
    inputs = [root/'logs/review-fixes/README.md']
    for path in source_files(root):
        name = path.relative_to(root)
        if name.parts[0] in {'examples', 'skills', 'scripts', 'research'} or str(name) in {
                'README.md', 'MAPPING.md', 'CHANGELOG.md', 'evals/README.md', 'install.sh'}:
            inputs.append(path)
    digest = sha256()
    for path in sorted(inputs):
        digest.update(os.fsencode(path.relative_to(root)) + b'\0')
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _summary(folder, expected):
    path = folder/'summary.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.keys() != expected:
        raise ValueError(f'{path}: expected exactly {sorted(expected)}')
    for name, entry in data.items():
        if not isinstance(entry, dict) or entry.get('status') != 'pass':
            raise ValueError(f'{name}: example did not pass')
        checks = entry.get('checks')
        if not isinstance(checks, list) or not checks or any(
                not isinstance(c, str) or not c.strip() or c.lstrip().startswith('FAIL:') for c in checks):
            raise ValueError(f'{name}: invalid or empty assertions')
    return data


def read_live(folder, expected):
    data = _summary(folder, expected)
    for name, entry in data.items():
        log = folder/f'{name}.log'
        with log.open(encoding='utf-8') as stream:
            passed = [line.rstrip('\n').removeprefix('ASSERT PASS: ')
                      for line in stream if line.startswith('ASSERT PASS: ')]
        if entry['checks'] != passed:
            raise ValueError(f'{log}: live assertions differ from summary')
    return data


def _receipt(summary, digest):
    return {
        'format': 1, 'inputs_sha256': digest,
        'skills': {name: {'count': len(entry['checks']),
                          'sha256': sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()}
                   for name, entry in sorted(summary.items())},
    }


def _check_archive(folder, expected):
    # Keep the existing historical traces. Only fresh logs can attest to a live run.
    for name in expected:
        log = folder/f'{name}.log'
        if not log.is_file() or log.stat().st_size == 0:
            raise ValueError(f'missing or empty historical trace: {log}')


def read_saved(root, expected):
    folder = root/'logs/examples'
    _check_archive(folder, expected)
    summary = _summary(folder, expected)
    path = folder/'receipt.json'
    if not path.is_file():
        raise ValueError(f'missing {path}, run scripts/verify.sh --refresh-examples')
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if receipt != _receipt(summary, input_digest(root)):
        raise ValueError('stale inputs or altered summary/receipt, run scripts/verify.sh --refresh-examples')
    return summary


def save_results(root, live, expected, before):
    folder = root/'logs/examples'
    _check_archive(folder, expected)
    summary = read_live(live, expected)
    if input_digest(root) != before:
        raise ValueError('example inputs changed during the run, retry from a stable checkout')
    # Publish the receipt last. An interrupted refresh fails the saved check.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for name, value in [('summary.json', summary), ('receipt.json', _receipt(summary, before))]:
            stage = Path(tmp)/name
            stage.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
            stage.replace(folder/name)
    return summary


def compare_checks(saved, live):
    # This probe has mutually exclusive outcomes on macOS and Linux. Keep the
    # actual result in each report, and compare every other assertion verbatim.
    probe = {
        'case-alias regression skips on a case-sensitive filesystem',
        'case aliases of a checkout scan directory/file arguments and adopt tracked baseline keys consistently: []',
    }

    def checks(report, name):
        return [None if name == 'correct' and c in probe else c for c in report[name]['checks']]

    for name in sorted(saved.keys() | live.keys()):
        if name not in saved or name not in live or checks(saved, name) != checks(live, name):
            raise ValueError(f'{name}: live assertions differ from saved results, review before refreshing')
