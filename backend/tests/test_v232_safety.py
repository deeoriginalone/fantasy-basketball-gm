"""V2.3.2 safety: no DB writes (AF), no provider calls (AG), bounded CLI (resource limits, cancellation without
partial artifacts, --out restriction), determinism of CLI artifacts (AH)."""

import hashlib
import json
import os
import pathlib
import socket
import subprocess
import sys
from datetime import date, timedelta

import pytest

from v232_fixtures import daily_league

import app.learning as learning_pkg
from app.learning import backtest as bt
from app.learning import cli
from app.learning import dataset as ds
from app.learning import decisions as dec

PKG = pathlib.Path(learning_pkg.__file__).parent
BACKEND = PKG.parent.parent


def _sources():
    return {path.name: path.read_text() for path in sorted(PKG.glob("*.py"))}


def test_af_learning_package_has_no_database_write_path():
    forbidden = ("AsyncSession", "create_engine", "create_async_engine", "session.add", ".commit(", "app.core.database",
        "INSERT INTO", "UPDATE ", "DELETE FROM", "alembic", "migration")
    for name, text in _sources().items():
        for token in forbidden:
            assert token not in text, f"{name} contains {token}"


def test_ag_learning_package_has_no_provider_or_network_imports():
    forbidden = ("import httpx", "import requests", "urllib.request", "nba_api", "app.services.yahoo",
        "app.services.nba.client", "import socket", "http.client", "app.features.yahoo")
    for name, text in _sources().items():
        for token in forbidden:
            assert token not in text, f"{name} contains {token}"


def _short_config():
    start = date(2026, 11, 3)
    return bt.BacktestConfig(cutoffs=tuple(start + timedelta(days=7 * i) for i in range(3)),
        final_window_end=start + timedelta(days=21), tuning_windows=(1,), evaluation_windows=(2, 3),
        grid_lambda=(0, 0.1), grid_k=(2,), grid_lambda_m=(0.05,), grid_k_m=(5,), grid_k_r=(100,), grid_s=(0, 0.5),
        bootstrap=20)


def test_ag_af_pipeline_runs_with_network_and_engines_disabled(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("network or database access attempted")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    import sqlalchemy
    import sqlalchemy.ext.asyncio as sa_async
    monkeypatch.setattr(sqlalchemy, "create_engine", refuse)
    monkeypatch.setattr(sa_async, "create_async_engine", refuse)
    data = ds.build_dataset(daily_league(date(2026, 10, 20), 36))
    result = bt.run_backtest(data, _short_config())
    assert result["models"]["A"]["pooled"]["n"] > 0
    out = dec.lineup_day(["PG"], [dec.RosterPlayer("a", "A", ("PG",), "PG", "T1")], {"a": 1.0}, {"a"}, {"a": 2.0})
    assert out["realized_fp"] == 2.0


def _write_extract(folder: pathlib.Path, extract: dict) -> pathlib.Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in extract.items():
        (folder / f"{name}.json").write_text(json.dumps(rows))
    return folder


def _run(args, root, timeout=300):
    env = {**os.environ, "LEARNING_OUT_ROOT": str(root), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-m", "app.learning.cli", *args], cwd=BACKEND, env=env,
        capture_output=True, text=True, timeout=timeout)


def test_cli_out_must_stay_inside_the_local_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    extract = _write_extract(tmp_path / "x", daily_league(date(2026, 10, 20), 10))
    proc = _run(["extract-check", "--extract", str(extract), "--out", str(tmp_path / "elsewhere")], root)
    assert proc.returncode == 2 and "outside" in proc.stderr
    proc = _run(["extract-check", "--extract", str(extract), "--out", str(root / "ok")], root)
    assert proc.returncode == 0, proc.stderr
    report = json.loads((root / "ok" / "extract-check.json").read_text())
    assert report["rows"] > 0 and "input_version" in report
    perf = json.loads((root / "ok" / "perf-extract-check.json").read_text())
    assert {"wall_seconds", "cpu_seconds", "peak_rss_bytes", "address_space_limit_bytes"} <= set(perf)
    again = _run(["extract-check", "--extract", str(extract), "--out", str(root / "ok")], root)
    assert again.returncode == 2 and "exists" in again.stderr  # never overwrites outputs


def test_cli_wall_time_cancellation_leaves_no_partial_artifact(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    extract = _write_extract(tmp_path / "x", daily_league(date(2026, 10, 20), 69,
        teams=tuple(f"T{i}" for i in range(12)), players_per_team=6))
    proc = _run(["backtest", "--extract", str(extract), "--out", str(root / "run"), "--wall-seconds", "0.05"], root)
    assert proc.returncode == 3, proc.stderr
    leftovers = [p for p in (root / "run").rglob("*") if p.is_file() and not p.name.startswith("perf-")] \
        if (root / "run").exists() else []
    assert leftovers == []


def test_cli_atomic_writer_removes_temp_on_interrupt(tmp_path):
    target = tmp_path / "a.json"

    def producer():
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        cli.atomic_write_bytes(target, producer)
    assert list(tmp_path.iterdir()) == []


def test_ah_cli_backtest_artifacts_byte_identical(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    extract = _write_extract(tmp_path / "x", daily_league(date(2026, 10, 20), 36))
    config = tmp_path / "cfg.json"
    config.write_text(json.dumps(bt.config_to_json(_short_config())))
    hashes = []
    for run in ("r1", "r2"):
        proc = _run(["backtest", "--extract", str(extract), "--out", str(root / run), "--config-json", str(config)], root)
        assert proc.returncode == 0, proc.stderr
        hashes.append(hashlib.sha256((root / run / "backtest.json").read_bytes()).hexdigest())
        manifest = json.loads((root / run / "backtest.json").read_text())
        assert manifest["config"]["preregistered"] is False
    assert hashes[0] == hashes[1]
