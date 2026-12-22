#!/usr/bin/env python3
"""
Executes Python unit & regression tests under stdlib `trace` line coverage
and prints a JSON summary on stdout (`COVERAGE_JSON:{...}`).
Target: >= 85% line coverage for python/options_engine.py.
"""

from __future__ import annotations

import ast
import io
import json
import os
import sys
import trace
import unittest

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

TARGET_FILE = os.path.realpath(os.path.join(BASE_DIR, "options_engine.py"))


def collect_executable_lines(filepath: str) -> set[int]:
    """Counts executable statement line numbers in a Python source file using AST."""
    with open(filepath, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=filepath)
    exec_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(
            node, (ast.Import, ast.ImportFrom, ast.Pass)
        ):
            if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) and isinstance(node.value.value, str):
                # Skip docstrings
                continue
            lineno = getattr(node, "lineno", None)
            if isinstance(lineno, int):
                exec_lines.add(lineno)
    return exec_lines


def main() -> int:
    tracer = trace.Trace(count=1, trace=0)
    stream = io.StringIO()

    def run_suite() -> unittest.TestResult:
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromName("test_options_engine")
        runner = unittest.TextTestRunner(stream=stream, verbosity=2)
        return runner.run(suite)

    result = tracer.runfunc(run_suite)
    counts = tracer.results().counts

    hit_lines = {
        lineno
        for (filename, lineno), count in counts.items()
        if os.path.realpath(filename) == TARGET_FILE and count > 0
    }
    executable = collect_executable_lines(TARGET_FILE)
    covered = executable & hit_lines
    total = len(executable)
    pct = round((len(covered) / total) * 100.0, 1) if total > 0 else 0.0

    print(stream.getvalue().strip())
    summary = {
        "line_coverage_pct": pct,
        "covered_lines": len(covered),
        "total_lines": total,
        "target_pct": 85.0,
        "meets_target": pct >= 85.0,
        "files": [
            {
                "file": "python/options_engine.py",
                "line_coverage_pct": pct,
                "covered_lines": len(covered),
                "total_lines": total,
            }
        ],
    }
    print(f"COVERAGE_JSON:{json.dumps(summary)}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
