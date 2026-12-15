"""Static checks that framework log calls use lazy ``%s`` formatting.

Logger calls such as ``logger.debug(f"Loading {path}")`` build the message before the logger runs,
so the cost is paid even when the level is disabled. Passing the values as arguments lets the logger
format the message only when it is emitted: ``logger.debug("Loading %s", path)``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterator, List, Tuple

import pytest

_LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}
_LOGGER_NAMES = {"logger", "_logger"}
_PLACEHOLDER = re.compile(r"%(?:\([^)]*\))?[#0\- +]*\d*(?:\.\d+)?[sdifrxXeEgGca]")


def _is_logger(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _LOGGER_NAMES
    return isinstance(node, ast.Attribute) and node.attr in _LOGGER_NAMES


def _logger_calls(path: Path) -> Iterator[ast.Call]:
    for node in ast.walk(ast.parse(path.read_text())):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _LOG_METHODS
                and _is_logger(node.func.value) and node.args):
            yield node


def _framework_files(framework_package_path: Path) -> List[Path]:
    return sorted(framework_package_path.rglob("*.py"))


def _location(path: Path, root: Path, node: ast.Call) -> str:
    return f"{path.relative_to(root)}:{node.lineno}"


def test_log_calls_do_not_use_fstrings(framework_package_path: Path):
    """No framework logger call builds its message with an f-string."""
    offenders = []
    for path in _framework_files(framework_package_path):
        for call in _logger_calls(path):
            if isinstance(call.args[0], ast.JoinedStr):
                offenders.append(_location(path, framework_package_path, call))
    assert not offenders, "f-string log messages (use lazy %s arguments): " + ", ".join(offenders)


def test_log_calls_pass_one_argument_per_placeholder(framework_package_path: Path):
    """A literal ``%`` format string is given exactly as many arguments as it has placeholders."""
    mismatches: List[Tuple[str, int, int]] = []
    for path in _framework_files(framework_package_path):
        for call in _logger_calls(path):
            message = call.args[0]
            if not (isinstance(message, ast.Constant) and isinstance(message.value, str)):
                continue
            if len(call.args) == 1 or any(isinstance(arg, ast.Starred) for arg in call.args):
                continue
            expected = len(_PLACEHOLDER.findall(message.value.replace("%%", "")))
            actual = len(call.args) - 1
            if expected != actual:
                mismatches.append((_location(path, framework_package_path, call), expected, actual))
    assert not mismatches, "placeholder and argument counts differ (location, placeholders, args): " + repr(mismatches)


@pytest.mark.parametrize(
    "message,expected",
    [
        ("plain", 0),
        ("a %s b", 1),
        ("a %s, %r and %d", 3),
        ("100%% done: %s", 1),
    ],
)
def test_placeholder_counter(message: str, expected: int):
    assert len(_PLACEHOLDER.findall(message.replace("%%", ""))) == expected
