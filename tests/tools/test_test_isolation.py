"""Test modules import shared builders and fixtures from `tests/helpers/`, never from each other."""
from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]


def test_no_test_or_helper_module_imports_from_a_test_module():
    violations: list[str] = []
    for path in sorted(TESTS.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(TESTS).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                parts = node.module.split(".")
                if parts[0] == "tests" and any(part.startswith("test_") for part in parts[1:]):
                    violations.append(f"{rel}:{node.lineno}: from {node.module} import ...")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    parts = alias.name.split(".")
                    if parts[0] == "tests" and any(part.startswith("test_") for part in parts[1:]):
                        violations.append(f"{rel}:{node.lineno}: import {alias.name}")
    assert violations == []
