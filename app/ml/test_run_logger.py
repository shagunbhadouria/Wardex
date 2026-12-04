"""Tests for the flat JSON-lines training run logger (R-103)."""

import json
from pathlib import Path

from app.ml.run_logger import TrainingRun, log_run, read_runs


def test_log_run_appends_one_json_line_per_run(tmp_path: Path) -> None:
    path = tmp_path / "runs.jsonl"
    log_run(TrainingRun(model_name="a", metrics={"acc": 0.9}), path=path)
    log_run(TrainingRun(model_name="b"), path=path)
    lines = path.read_text().strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["metrics"] == {"acc": 0.9}


def test_log_run_creates_parent_directory(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "runs.jsonl"
    log_run(TrainingRun(model_name="a"), path=path)
    assert path.exists()


def test_log_run_is_append_only(tmp_path: Path) -> None:
    path = tmp_path / "runs.jsonl"
    log_run(TrainingRun(model_name="a"), path=path)
    first = path.read_text()
    log_run(TrainingRun(model_name="a"), path=path)
    assert path.read_text().startswith(first)


def test_read_runs_returns_empty_when_file_missing(tmp_path: Path) -> None:
    assert read_runs(path=tmp_path / "nope.jsonl") == []


def test_read_runs_filters_by_model_name(tmp_path: Path) -> None:
    path = tmp_path / "runs.jsonl"
    log_run(TrainingRun(model_name="a"), path=path)
    log_run(TrainingRun(model_name="b"), path=path)
    assert [r["model_name"] for r in read_runs("a", path=path)] == ["a"]
    assert len(read_runs(path=path)) == 2


def test_read_runs_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "runs.jsonl"
    path.write_text('{"model_name": "a"}\n\n   \n{"model_name": "b"}\n')
    assert len(read_runs(path=path)) == 2
