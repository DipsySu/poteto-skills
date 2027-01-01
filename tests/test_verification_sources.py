import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from verification.sources import entrypoints, syntax_sources


class RegressionGateTest(unittest.TestCase):
    def test_each_required_module_must_actually_run_tests(self):
        runner = Path(__file__).resolve().parents[1]/'scripts/verification/regressions.py'
        names = ('test_decision_trials', 'test_delegation', 'test_example_evidence',
                 'test_grading_protocol', 'test_verification_sources')
        passing = 'import unittest\nclass Example(unittest.TestCase):\n    def test_it(self): pass\n'
        with tempfile.TemporaryDirectory() as scratch:
            tests = Path(scratch)/'tests'
            tests.mkdir()

            def check(code, message):
                result = subprocess.run([sys.executable, '-B', runner], cwd=scratch,
                                        text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(message, result.stdout + result.stderr)

            paths = [tests/f'{name}.py' for name in names]
            for path in paths:
                path.write_text(passing)
            check(0, '5 tests run')
            (tests/'test_extra.py').write_text(passing + '    def test_more(self): pass\n')
            check(0, '7 tests run')
            for path in paths:
                with self.subTest(module=path.stem):
                    path.unlink()
                    check(1, 'missing required regression modules: ' + path.stem)
                    path.write_text('# placeholder\n')
                    check(1, 'no passing tests ran in: ' + path.stem)
                    path.write_text(passing.replace('pass', 'self.skipTest("disabled")'))
                    check(1, 'no passing tests ran in: ' + path.stem)
                    path.write_text(passing)
            paths[0].write_text(passing.replace('pass', 'self.skipTest("disabled")'))
            check(1, 'no passing tests ran in: ' + names[0])
            paths[0].write_text(passing.replace('pass', 'self.fail("deliberate failure")'))
            check(1, 'deliberate failure')
            (tests/'test_extra.py').unlink()
            for path in paths:
                path.write_text('')
            check(1, 'no passing tests ran in')
            paths[0].write_text(passing)
            for path in paths[1:]:
                path.unlink()
            check(1, 'missing required regression modules')


class SyntaxSourcesTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.root = self.base / 'source tree'
        self.root.mkdir()
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1'))

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if k not in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE')}
        subprocess.run(['git', '-C', self.root, *args], env=env, capture_output=True, check=True)

    def write(self, name, text=''):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_git_includes_new_sources_and_tracked_files_even_if_later_ignored(self):
        self.git('init')
        self.write('existing.py')
        deleted = self.write('deleted.sh')
        self.git('add', 'existing.py', 'deleted.sh')
        deleted.unlink()
        self.write('.gitignore', 'existing.py\nignored/\n*.generated.sh\n')
        self.write('ignored/bad.py')
        self.write('bad.generated.sh')
        self.write('unrelated.txt')
        self.write('未跟踪/new file.sh')
        self.write('a line\nbreak.py')
        self.assertEqual(syntax_sources(self.root), [
            self.root / 'a line\nbreak.py', self.root / 'existing.py', self.root / '未跟踪/new file.sh',
        ])

    def test_help_probes_do_not_reintroduce_excluded_scripts(self):
        self.git('init')
        self.write('.gitignore', 'scripts/not-ours.py\n')
        self.write('scripts/not-ours.py')
        self.write('scripts/verification/module.py')
        self.write('skills/demo/scripts/.git', 'gitdir: elsewhere')
        self.write('skills/demo/scripts/nested.sh')
        (self.root/'scripts/linked.py').symlink_to(self.write('elsewhere.py'))
        expected = {self.write(p) for p in ['scripts/new.py', 'skills/other/scripts/run.sh',
                                           'install.sh', 'examples/tools.py', 'evals/run.py']}
        self.assertEqual(entrypoints(self.root, syntax_sources(self.root)), expected)

    def test_git_file_and_foreign_git_environment(self):
        self.git('init', '--separate-git-dir', self.base / 'metadata')
        self.assertTrue((self.root / '.git').is_file())
        chosen = self.write('chosen.py')
        self.git('add', 'chosen.py')
        self.write('.gitignore', '*.py\n')
        self.write('ignored.py')
        with patch.dict(os.environ, GIT_DIR=str(self.base / 'wrong.git'),
                        GIT_WORK_TREE=str(self.base), GIT_INDEX_FILE=str(self.base / 'other-index')):
            self.assertEqual(syntax_sources(self.root), [chosen])

    def test_git_error_does_not_scan_files_or_use_parent_repository(self):
        self.git('init')
        self.write('export/unsafe.py')
        broken = self.root / 'export'
        (broken / '.git').mkdir()
        with self.assertRaisesRegex(RuntimeError, 'git ls-files failed.*exit'):
            syntax_sources(broken)

    def test_missing_git_is_an_error_when_metadata_exists(self):
        self.git('init')
        self.write('untracked.py')
        with patch.dict(os.environ, PATH=''), self.assertRaisesRegex(RuntimeError, 'git ls-files failed'):
            syntax_sources(self.root)

    def test_git_metadata_symlink_is_not_followed(self):
        self.git('init')
        marker = self.root / '.git'
        marker.rename(self.base / 'outside')
        marker.symlink_to(self.base / 'outside', target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, 'symlink'):
            syntax_sources(self.root)

    def test_same_directory_exclusions_in_export_and_git(self):
        for directory in ('artifacts', 'logs', 'examples/todo-app', 'pkg/__pycache__',
                          'pkg/.venv', 'venv', 'pkg/node_modules'):
            self.write(directory + '/skip.py')
        allowed = [self.write(name) for name in (
            'examples/todo-app-src/lint.sh', 'pkg/artifacts/tool.py', 'pkg/logs/new.sh', 'tests/tool.py',
        )]
        self.assertEqual(syntax_sources(self.root), allowed)
        self.git('init')
        self.git('add', '-f', '.')
        self.assertEqual(syntax_sources(self.root), allowed)

    def test_tracked_paths_cannot_cross_nested_repositories_or_symlinks(self):
        self.git('init')
        allowed = self.write('keep.py')
        for name in ('sub/repo/bad.py', 'worktree/bad.py', 'link/sub/bad.py', 'original.sh'):
            self.write(name)
        self.git('add', '.')
        (self.root / 'sub/repo/.git').mkdir()
        self.write('worktree/.git', 'gitdir: ../elsewhere\n')
        external = self.base / 'outside'
        (self.root / 'link').rename(external)
        (self.root / 'link').symlink_to(external, target_is_directory=True)
        (self.root / 'original.sh').unlink()
        (self.root / 'original.sh').symlink_to(external / 'sub/bad.py')
        self.assertEqual(syntax_sources(self.root), [allowed])

    def test_export_prunes_before_descending_and_ignores_parent_git(self):
        self.git('init')
        self.write('.gitignore', 'export/\n')
        export = self.root / 'export'
        allowed = self.write('export/new code.py')
        self.write('export/logs/bad.py')
        self.write('export/pkg/.git/hidden.py')
        self.write('export/pkg/bad.py')
        self.write('export/worktree/.git', 'gitdir: ../elsewhere\n')
        self.write('export/worktree/bad.py')
        self.write('export/readme.txt')
        (export / 'alias.py').symlink_to(allowed)
        (export / 'loop').symlink_to(export, target_is_directory=True)
        with patch('verification.sources.os.scandir', wraps=os.scandir) as scan:
            self.assertEqual(syntax_sources(export), [allowed])
            scan.assert_called_once_with(export)


if __name__ == '__main__':
    unittest.main()
