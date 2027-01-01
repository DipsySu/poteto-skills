"""Share the project file boundary between verification and documentation checks."""

from collections.abc import Iterator
import os
from pathlib import Path
import subprocess


SUFFIXES = {'.py', '.sh'}
SKIP_NAMES = {'.git', '__pycache__', '.venv', 'venv', 'node_modules'}
SKIP_PATHS = {Path('artifacts'), Path('logs'), Path('examples/todo-app')}


def _skip_directory(root: Path, directory: Path) -> bool:
    return (directory.name in SKIP_NAMES or directory.relative_to(root) in SKIP_PATHS
            or directory.is_symlink() or os.path.lexists(directory / '.git'))


def _git_sources(root: Path, suffixes) -> Iterator[Path]:
    env = os.environ.copy()
    for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE'):
        env.pop(name, None)
    # A broken .git directory must not silently select a parent checkout.
    env['GIT_CEILING_DIRECTORIES'] = str(root.parent)
    try:
        result = subprocess.run(
            ['git', '-C', root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
            env=env, capture_output=True, timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f'git ls-files failed in {root}: {error}') from error
    if result.returncode:
        raise RuntimeError(f'git ls-files failed in {root} (exit {result.returncode}): '
                           f'{os.fsdecode(result.stderr).strip()}')

    for name in result.stdout.split(b'\0'):
        relative = Path(os.fsdecode(name))
        if suffixes and relative.suffix not in suffixes:
            continue
        # Check outer directories first: a tracked directory can become a symlink.
        if any(_skip_directory(root, root / parent) for parent in reversed(relative.parents[:-1])):
            continue
        path = root / relative
        if not path.is_symlink() and path.is_file():
            yield path


def _export_sources(root: Path, directory: Path, suffixes) -> Iterator[Path]:
    with os.scandir(directory) as entries:
        for entry in entries:
            path = Path(entry.path)
            if entry.is_dir(follow_symlinks=False):
                if not _skip_directory(root, path):
                    yield from _export_sources(root, path, suffixes)
            elif (not suffixes or path.suffix in suffixes) and entry.is_file(follow_symlinks=False):
                yield path


def source_files(root: Path, suffixes=None) -> list[Path]:
    """Include tracked and nonignored new sources, or walk a standalone export."""
    root = root.resolve(strict=True)
    marker = root / '.git'
    if marker.is_symlink():
        raise RuntimeError(f'refusing to follow symlink: {marker}')
    paths = _git_sources(root, suffixes) if marker.exists() else _export_sources(root, root, suffixes)
    return sorted(set(paths), key=os.fspath)


def syntax_sources(root: Path) -> list[Path]:
    return source_files(root, SUFFIXES)


def entrypoints(root: Path, sources: list[Path]) -> set[Path]:
    """Only select public commands from the same inventory used for syntax."""
    commands = set()
    for path in sources:
        parts = path.relative_to(root).parts
        if ((len(parts) == 2 and parts[0] in {'scripts', 'examples'})
                or (len(parts) == 4 and parts[0] == 'skills' and parts[2] == 'scripts')
                or parts in {('install.sh',), ('evals', 'run.py'),
                             ('examples', 'todo-app-src', 'scripts', 'lint.sh')}):
            commands.add(path)
    return commands
