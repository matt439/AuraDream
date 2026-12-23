"""Smoke checks for tools/trials/gallery_workflow_{benchmark,sql}.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_gallery_workflow_scripts_import_standalone():
    for name in ("gallery_workflow_benchmark.py", "gallery_workflow_sql.py"):
        script = ROOT / "tools" / "trials" / name
        proc = subprocess.run(
            [sys.executable, str(script), "--help"],
            cwd=str(ROOT.parent),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"{name} --help failed:\n{proc.stderr}"
        assert "usage:" in proc.stdout.lower()


def test_gallery_workflow_quantiles():
    from tools.trials.gallery_workflow_benchmark import quantiles

    assert quantiles([10.0, 20.0, 30.0, 40.0]) == {"p50": 20.0, "p95": 40.0}
