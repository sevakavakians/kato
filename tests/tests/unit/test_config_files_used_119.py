"""Every file under config/ is used by something.

config/ holds what the stacks mount or read: the ClickHouse schema and server
settings, the Redis configuration. Two Qdrant configuration files sat there
for months that nothing mounted, so editing them changed nothing while looking
as if it would (backlog item 119). A file counts as used when its path appears
somewhere other than documentation and history: a compose file, the
deployment scripts, the Helm chart, the code or a script.
"""

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]

# Where a mention does not make a file used: history, plans, prose.
NOT_USES = ("archive/", "planning-docs/", "docs/", "CHANGELOG.md")


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True)


def _config_files() -> list[str]:
    result = _git("ls-files", "config/")
    if result.returncode != 0:
        pytest.skip(f"not a git checkout: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def _users(path: str) -> list[str]:
    """Tracked files outside NOT_USES that name `path`."""
    excludes = [f":(exclude){p}" for p in NOT_USES] + [f":(exclude){Path(__file__).relative_to(REPO_ROOT)}"]
    result = _git("grep", "-l", "-F", path, "--", ".", *excludes)
    return [line for line in result.stdout.splitlines() if line]


def test_config_has_files():
    assert _config_files(), "config/ tracks no files"


@pytest.mark.bug("CFG-119")
def test_every_config_file_is_used():
    unused = [path for path in _config_files() if not _users(path)]
    assert not unused, (
        f"nothing outside {', '.join(NOT_USES)} names these config files: {unused}. "
        "Mount or read them, or delete them.")
