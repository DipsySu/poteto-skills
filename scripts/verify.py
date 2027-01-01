#!/usr/bin/env python3
"""Check packaging, executable contracts, syntax, install isolation and real example results."""
import argparse
import importlib.util
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile

from verification.evidence import compare_checks, input_digest, read_live, read_saved, save_results
from verification.sources import entrypoints, syntax_sources

ROOT = Path(__file__).resolve().parent.parent
DECISIONS = {'design-principles', 'project-goals', 'empirical-research'}
EXPECTED = DECISIONS | {'create-verification-skill','maintain-verification-skill','correct','feedback-to-architecture',
            'architect','sharpen','formal-verification','curator'}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--run-examples', action='store_true',
                      help='exercise all skills in isolation and compare with the saved assertions')
    mode.add_argument('--refresh-examples', action='store_true',
                      help='run the complete gate and update only the portable summary and receipt')
    args = ap.parse_args()
    rows = []
    failures = []

    def check(name, fn):
        try:
            detail = fn()
        except Exception as error:
            rows.append((name,'FAIL',str(error)))
            failures.append(name)
        else:
            rows.append((name,'PASS',detail or ''))

    def require(ok, message):
        if not ok:
            raise AssertionError(message)

    def run(*argv, env=None, cwd=ROOT, timeout=120):
        result = subprocess.run([str(a) for a in argv],cwd=cwd,env=env,capture_output=True,text=True,timeout=timeout)
        require(result.returncode==0, f"{' '.join(map(str,argv))}: exit {result.returncode}\n{result.stdout}{result.stderr}")
        return result.stdout

    with tempfile.TemporaryDirectory(prefix='poteto-verify-',dir=(os.environ.get('TMPDIR') or '/tmp')) as scratch:
        temp = Path(scratch)
        skill_dirs = sorted(p for p in (ROOT/'skills').iterdir() if p.is_dir())

        def frontmatter():
            spec = importlib.util.spec_from_file_location('verify_contract',ROOT/'skills/create-verification-skill/scripts/check_verify_skill.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            require({p.name for p in skill_dirs} == EXPECTED, f'expected {sorted(EXPECTED)}')
            for path in skill_dirs:
                require((path/'SKILL.md').is_file(),f'{path}: missing SKILL.md')
                text = (path/'SKILL.md').read_text()
                fm = module.frontmatter(text)
                require(fm is not None,f'{path}: invalid frontmatter')
                require(fm.get('name')==path.name,f'{path}: name does not match directory')
                desc = fm.get('description','')
                require(desc and 'Use' in desc and f'/{path.name}' in desc,f'{path}: description needs Use and slash invocation')
            return f'{len(EXPECTED)} valid skill frontmatters with invocation; source IDs checked by docs'
        check('skill frontmatter',frontmatter)

        sources = []

        def select_sources():
            sources.extend(syntax_sources(ROOT))
            require(ROOT/'scripts/verify.py' in sources, 'verification script missing from source set')
            return f'{len(sources)} project sources, excluding generated and historical trees'
        check('source selection', select_sources)

        def scripts():
            files = entrypoints(ROOT, sources)
            required = {'install.sh', 'evals/run.py', 'examples/build-todo-app.sh',
                        'examples/build_todo_app.py', 'examples/fill_verify.py',
                        'examples/todo-app-src/scripts/lint.sh', 'scripts/verify.sh',
                        'scripts/check_docs.py', 'scripts/prose_budget.py', 'scripts/run-examples.sh'}
            missing = sorted(name for name in required if ROOT/name not in files)
            require(not missing, f'missing or excluded commands: {missing}')
            for path in sorted(files):
                require(os.access(path,os.X_OK),f'{path}: not executable')
                require(path.read_bytes().startswith(b'#!'),f'{path}: no shebang')
                run(path,'--help')
            return f'{len(files)} executable scripts; every --help exits 0'
        check('script contracts',scripts)

        def python_syntax():
            require(sources, 'source selection failed')
            files = [p for p in sources if p.suffix=='.py']
            for n,path in enumerate(files):
                py_compile.compile(str(path),cfile=str(temp/f'compile-{n}.pyc'),doraise=True)
            return f'{len(files)} Python files compiled with py_compile'
        check('Python syntax',python_syntax)
        def bash_syntax():
            require(sources, 'source selection failed')
            files = [p for p in sources if p.suffix=='.sh']
            for path in files:
                run('bash','-n',path)
            return f'{len(files)} shell files checked with bash -n'
        check('bash syntax',bash_syntax)

        def docs():
            for file in ('README.md','MAPPING.md','CHANGELOG.md','install.sh'):
                require((ROOT/file).is_file(),f'missing {file}')
            mapping = (ROOT/'MAPPING.md').read_text()
            require(all(f'`{name}`' in mapping for name in EXPECTED),'MAPPING.md omits a skill')
            output = run(sys.executable,ROOT/'scripts/check_docs.py','--repo',ROOT)
            prose = run(sys.executable,ROOT/'scripts/prose_budget.py','--repo',ROOT)
            return 'required files present; mapping lists every skill; ' + output.strip() + '; ' + prose.strip()
        check('docs and mapping',docs)

        def install():
            home = temp/'install-home'
            home.mkdir()
            env = dict(os.environ,HOME=str(home))
            output = run(ROOT/'install.sh','--dry-run',env=env)
            require('dry run, nothing changed' in output,'dry-run did not report its mode')
            require(not list(home.iterdir()),'dry-run mutated temporary HOME')
            # Real install/uninstall stays scoped to a project under this temporary root.
            project = temp/'project'
            sentinel = project/'.claude/skills/synced/keep'
            sentinel.parent.mkdir(parents=True)
            sentinel.write_text('unrelated')
            run(ROOT/'install.sh','--project',project)
            require(all((project/'.claude/skills'/name).is_symlink() for name in EXPECTED),'symlink install incomplete')
            run(ROOT/'install.sh','--project',project,'--uninstall')
            require(sentinel.read_text()=='unrelated','uninstall touched unrelated skill')
            run(ROOT/'install.sh','--project',project,'--copy','--target','cursor')
            require(all((project/'.cursor/skills'/name/'SKILL.md').is_file() for name in EXPECTED),'copy install incomplete')
            run(ROOT/'install.sh','--project',project,'--uninstall','--target','cursor')
            require(sentinel.read_text()=='unrelated','copy uninstall touched unrelated skill')
            codex = temp/'custom-codex'
            env['CODEX_HOME'] = str(codex)
            trio = [ROOT/'install.sh', '--target', 'codex', '--decisions-only']
            run(*trio, '--project', project, env=env)
            links = project/'.agents/skills'
            require({p.name for p in links.iterdir()} == DECISIONS and
                    all((links/name).resolve() == ROOT/'skills'/name for name in DECISIONS),
                    'project install must link only the three decision skills')
            run(*trio, '--project', project, '--uninstall', env=env)
            require(not any(links.iterdir()) and not codex.exists(), 'project install leaked into user skills')
            run(*trio, '--copy', env=env)
            require({p.name for p in (codex/'skills').iterdir()} == DECISIONS, 'custom user skills mismatch')
            run(*trio, '--uninstall', env=env)
            require(not any((codex/'skills').iterdir()), 'Codex uninstall left a copy behind')
            # Without CODEX_HOME the user-level target is $HOME/.codex/skills; drop the variable so only the temporary HOME is written.
            plain = {k: v for k, v in env.items() if k != 'CODEX_HOME'}
            user = home/'.codex/skills'
            names = lambda root: {p.name for p in root.iterdir()} if root.is_dir() else set()
            run(ROOT/'install.sh', '--target', 'codex', '--dry-run', env=plain)
            require(not list(home.iterdir()), 'Codex dry-run mutated temporary HOME')
            run(ROOT/'install.sh', '--target', 'codex', env=plain)
            require(names(user) == EXPECTED, 'without CODEX_HOME every skill belongs in $HOME/.codex/skills')
            run(*trio, '--uninstall', env=plain)
            require(names(user) == EXPECTED - DECISIONS, '--decisions-only uninstall must leave the other skills installed')
            run(ROOT/'install.sh', '--target', 'codex', '--uninstall', env=plain)
            require(not names(user), 'Codex uninstall left an entry in $HOME/.codex/skills')
            run(ROOT/'install.sh', '--decisions-only', env=plain)
            require(names(home/'.claude/skills') == DECISIONS == names(home/'.cursor/skills') and not names(user)
                    and not (home/'.agents').exists(), '--decisions-only on the default targets must install only the three project skills there')
            run(ROOT/'install.sh', '--decisions-only', '--uninstall', env=plain)
            require(not names(home/'.claude/skills') and not names(home/'.cursor/skills'), 'default uninstall left a project skill behind')
            def attempt(code, *argv):
                result = subprocess.run([str(a) for a in argv], env=plain, capture_output=True, text=True, timeout=120)
                require(result.returncode == code, f"{' '.join(map(str, argv))}: exit {result.returncode}, expected {code}\n{result.stderr}")
                return result.stderr
            for root, target in ((user, 'codex'), (home/'.cursor/skills', 'cursor')):
                kept = [root/'mine/keep', root/'correct/keep']
                for file in kept:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text('unrelated')
                attempt(1, ROOT/'install.sh', '--target', target)
                attempt(0, ROOT/'install.sh', '--target', target, '--uninstall')
                require(names(root) == {'mine', 'correct'} and all(file.read_text() == 'unrelated' for file in kept),
                        f'{target} install or uninstall touched an entry it did not create')
            require('needs a directory' in attempt(2, ROOT/'install.sh', '--project', ''), 'an empty --project must not fall back to HOME')
            # Use a disposable collection: without the guard this would delete the skills being installed.
            clone = temp/'clone'
            source = clone/'skills/sharpen/SKILL.md'
            source.parent.mkdir(parents=True)
            source.write_text('source')
            shutil.copy2(ROOT/'install.sh', clone/'install.sh')
            linked = temp/'linked'
            (linked/'.claude').mkdir(parents=True)
            (linked/'.claude/skills').symlink_to(clone/'skills')
            attempt(0, clone/'install.sh', '--target', 'claude', '--project', linked, '--force')
            require(source.is_file() and source.read_text() == 'source', '--force deleted the checkout it was installing from')
            return 'temp HOME dry-run; Claude Code, Cursor and Codex link/copy/uninstall stay scoped and preserve unrelated entries'
        check('installer isolation',install)

        def example():
            dest = temp/'todo-app'
            run(ROOT/'examples/build-todo-app.sh',dest)
            output = run(sys.executable,'-m','unittest','-q',cwd=dest)
            run(dest/'scripts/lint.sh',cwd=dest)
            require((dest/'.git').is_dir(),'example is not its own repository')
            require(not run('git','remote',cwd=dest).strip(),'example has a remote')
            return 'fresh nested repo: 7 unit tests and persistence boundary lint pass'
        check('example app',example)

        def unit_tests():
            tests = list((ROOT/'tests').glob('test_*.py'))
            require(tests, 'missing regression tests')
            run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests')
            return f'{len(tests)} regression modules passed'
        check('regression tests', unit_tests)

        def examples():
            if args.run_examples or args.refresh_examples:
                before = input_digest(ROOT)
                output = temp/'reports'
                env = dict(os.environ, HOME=str(temp/'example-home'), TMPDIR=str(temp),
                           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', PYTHONDONTWRITEBYTECODE='1')
                Path(env['HOME']).mkdir()
                run(ROOT/'scripts/run-examples.sh', '--output-dir', output, env=env, timeout=900)
                if args.refresh_examples:
                    require(not failures, 'other checks failed, saved evidence unchanged')
                    summary = save_results(ROOT, output, EXPECTED, before)
                    action = 'LIVE, refreshed'
                else:
                    summary = read_live(output, EXPECTED)
                    require(before == input_digest(ROOT), 'example inputs changed during execution')
                    compare_checks(read_saved(ROOT, EXPECTED), summary)
                    action = 'LIVE, matched saved assertions'
            else:
                summary = read_saved(ROOT, EXPECTED)
                action = 'SAVED, inputs matched (use --run-examples to execute)'
            total = sum(len(v['checks']) for v in summary.values())
            return f'{action}: {len(summary)} skills, {total} assertions'
        check('example skill results', examples)

    print('| Check | Result | Detail |')
    print('|---|---|---|')
    for name,status,detail in rows:
        print(f'| {name} | {status} | {str(detail).replace(chr(10), " ").replace("|", "/")} |')
    print(f'\n{len(rows)-len(failures)} PASS; {len(failures)} FAIL')
    return int(bool(failures))


if __name__=='__main__':
    raise SystemExit(main())
