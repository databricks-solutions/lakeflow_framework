"""Tests for the lakeflow-sample-verify profile listing helper."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / ".agents" / "skills" / "lakeflow-sample-verify" / "scripts" / "list_profiles.sh"
)
BASH = shutil.which("bash")

CONFIG = """\
[DEFAULT]
host = https://default.example.com
token = dapi-SECRET-TOKEN

[dev]
host = https://dev.example.com/
client_id = abc
client_secret = SECRET-CLIENT

# [commented]
[nohost]
auth_type = databricks-cli
"""


def _run(tmp_path: Path, config: str | None, with_cli: bool = True):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    if with_cli:
        stub = bin_dir / "databricks"
        stub.write_text("#!/bin/sh\necho 'Databricks CLI v0.0.0-test'\n")
        stub.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin" if with_cli else str(bin_dir), "HOME": str(tmp_path)}
    if config is not None:
        cfg = tmp_path / "cfg"
        cfg.write_text(config)
        env["DATABRICKS_CONFIG_FILE"] = str(cfg)
    else:
        env["DATABRICKS_CONFIG_FILE"] = str(tmp_path / "missing")
    return subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True, text=True)


def test_lists_names_and_hosts_only(tmp_path):
    result = _run(tmp_path, CONFIG)
    assert result.returncode == 0, result.stderr
    assert "Databricks CLI v0.0.0-test" in result.stdout
    assert "1. DEFAULT  https://default.example.com" in result.stdout
    assert "2. dev  https://dev.example.com/" in result.stdout
    assert "3. nohost  (no host)" in result.stdout
    assert "commented" not in result.stdout


def test_never_prints_credentials(tmp_path):
    result = _run(tmp_path, CONFIG)
    output = result.stdout + result.stderr
    for secret in ("SECRET", "dapi", "client_id", "abc"):
        assert secret not in output


def test_reports_missing_cli(tmp_path):
    result = _run(tmp_path, CONFIG, with_cli=False)
    assert result.returncode == 1
    assert "Databricks CLI not found" in result.stdout


def test_reports_missing_config_file(tmp_path):
    result = _run(tmp_path, None)
    assert result.returncode == 2
    assert "databricks auth login" in result.stdout


def test_reports_config_without_profiles(tmp_path):
    result = _run(tmp_path, "# nothing here\n")
    assert result.returncode == 2
    assert "No profiles found" in result.stdout
