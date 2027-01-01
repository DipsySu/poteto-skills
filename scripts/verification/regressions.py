"""Run discovery in an isolated process and require passing tests from each core module."""
from collections import Counter
from pathlib import Path
import sys
import unittest


REQUIRED = {'test_decision_trials', 'test_delegation', 'test_example_evidence',
            'test_grading_protocol', 'test_verification_sources'}


class ModuleResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = Counter()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed[type(test).__module__] += 1


def main():
    directory = Path('tests')
    missing = sorted(name for name in REQUIRED if not (directory/f'{name}.py').is_file())
    if missing:
        sys.exit(f'missing required regression modules: {", ".join(missing)}')
    suite = unittest.TestLoader().discover(str(directory))
    result = unittest.TextTestRunner(resultclass=ModuleResult).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)
    empty = sorted(REQUIRED - result.passed.keys())
    if empty:
        sys.exit(f'no passing tests ran in: {", ".join(empty)}')
    print(f'{result.testsRun} tests run, {len(result.passed)} modules with passing tests, '
          f'{len(result.skipped)} skipped')


if __name__ == '__main__':
    main()
