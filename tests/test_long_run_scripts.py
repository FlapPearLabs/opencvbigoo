from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_learning_e2e_harness_generates_trend_artifact(tmp_path: Path):
    out = tmp_path / "task-13-e2e-trend.json"
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/learning_e2e_harness.py",
            "--sessions",
            "24",
            "--output",
            str(out),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["trend_non_decreasing"] is True
    assert int(data["sessions"]) == 24


def test_learning_canary_gate_blocks_low_score(tmp_path: Path):
    inp = tmp_path / "canary-input.json"
    out = tmp_path / "canary-report.json"
    inp.write_text(
        json.dumps(
            {
                "A": 0.2,
                "B": 0.3,
                "C": 0.2,
                "D": 0.1,
                "E": 0.4,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/learning_canary_gate.py",
            "--input",
            str(inp),
            "--output",
            str(out),
            "--threshold",
            "0.90",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["release_blocked"] is True


def test_learning_canary_gate_passes_high_score(tmp_path: Path):
    inp = tmp_path / "canary-input-pass.json"
    out = tmp_path / "canary-report-pass.json"
    inp.write_text(
        json.dumps(
            {
                "A": 0.95,
                "B": 0.92,
                "C": 0.94,
                "D": 0.93,
                "E": 0.96,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/learning_canary_gate.py",
            "--input",
            str(inp),
            "--output",
            str(out),
            "--threshold",
            "0.90",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["release_blocked"] is False


def test_canary_gate_handles_missing_input_file(tmp_path: Path):
    """测试 canary gate 处理缺失的输入文件"""
    out = tmp_path / "canary-report-missing.json"
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/learning_canary_gate.py",
            "--input",
            str(tmp_path / "nonexistent.json"),
            "--output",
            str(out),
            "--threshold",
            "0.90",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    # 应该返回非零错误码
    assert proc.returncode != 0


def test_canary_gate_handles_invalid_json(tmp_path: Path):
    """测试 canary gate 处理无效 JSON"""
    inp = tmp_path / "canary-invalid.json"
    out = tmp_path / "canary-report-invalid.json"
    inp.write_text("not valid json {{{", encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "scripts/learning_canary_gate.py",
            "--input",
            str(inp),
            "--output",
            str(out),
            "--threshold",
            "0.90",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    # 应该返回非零错误码
    assert proc.returncode != 0
