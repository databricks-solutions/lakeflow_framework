"""Tests for scripts/ci/check_version_bump.sh."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "check_version_bump.sh"
BASE_VERSION = "v0.28.2"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    (tmp_path / "VERSION").write_text(f"{BASE_VERSION}\n")
    _git(tmp_path, "add", "VERSION")
    _git(tmp_path, "commit", "-q", "--no-gpg-sign", "-m", "base")
    return tmp_path


def _run(repo: Path, branch: str, version: str) -> subprocess.CompletedProcess:
    (repo / "VERSION").write_text(f"{version}\n")
    return subprocess.run(
        ["bash", str(SCRIPT), "HEAD", branch],
        cwd=repo,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "branch, version",
    [
        ("feature/new-thing", "v0.29.0"),
        ("fix/broken-thing", "v0.28.3"),
        ("chore/ci-tweak", BASE_VERSION),
        ("Feature/Mixed-Case", "v0.29.0"),
    ],
)
def test_accepts_expected_version(repo, branch, version):
    result = _run(repo, branch, version)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "branch, version, expected",
    [
        ("feature/new-thing", BASE_VERSION, "v0.29.0"),
        ("feature/new-thing", "v0.28.3", "v0.29.0"),
        ("fix/broken-thing", "v0.29.0", "v0.28.3"),
        ("chore/ci-tweak", "v0.28.3", BASE_VERSION),
        ("dependabot/pip/foo", "v0.29.0", BASE_VERSION),
    ],
)
def test_rejects_unexpected_version(repo, branch, version, expected):
    result = _run(repo, branch, version)
    assert result.returncode == 1
    assert f"expected {expected}" in result.stderr


def test_rejects_malformed_version(repo):
    result = _run(repo, "fix/broken-thing", "0.28.3")
    assert result.returncode != 0
    assert "vMAJOR.MINOR.FIX" in result.stderr
