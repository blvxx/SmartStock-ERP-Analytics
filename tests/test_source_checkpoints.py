from pathlib import Path

import pandas as pd
import pytest

from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.storage import get_engine, get_source_checkpoint, read_table, upgrade_schema


def test_watermark_is_normalized_to_utc_and_requires_timezone():
    from smartstock.storage import normalize_watermark

    assert normalize_watermark("2026-12-04T23:00:00+03:00") == "2026-12-04T20:00:00.000000Z"
    assert normalize_watermark("2026-12-04T20:00:00Z") == "2026-12-04T20:00:00.000000Z"
    with pytest.raises(ValueError, match="explicit timezone"):
        normalize_watermark("2026-12-04T20:00:00")


def test_checkpoint_advances_monotonically_and_equal_replay_is_idempotent(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'checkpoint.db'}"
    generate_demo_data(data_dir, seed=41, months=3)

    first = run_etl(data_dir, database_url, source_name="1c_ut", watermark="2026-12-04T20:00:00Z")
    assert first["checkpoint_advanced"] is True
    assert first["source_watermark"] == "2026-12-04T20:00:00.000000Z"

    equal_replay = run_etl(data_dir, database_url, source_name="1c_ut", watermark="2026-12-04T23:00:00+03:00")
    assert equal_replay["checkpoint_advanced"] is False

    newer = run_etl(data_dir, database_url, source_name="1c_ut", watermark="2026-12-04T21:00:00Z")
    assert newer["checkpoint_advanced"] is True

    engine = get_engine(database_url)
    try:
        checkpoint = get_source_checkpoint(engine, "1c_ut")
        assert checkpoint["watermark_value"] == "2026-12-04T21:00:00.000000Z"
        assert checkpoint["batch_id"] == newer["source_batch_id"]
        assert checkpoint["etl_run_id"] == newer["run_id"]
        audit = read_table(engine, "etl_runs")
        assert {"source_name", "source_watermark"} <= set(audit.columns)
        assert audit["source_name"].eq("1c_ut").sum() == 3
        assert len(read_table(engine, "source_checkpoints")) == 1
    finally:
        engine.dispose()


def test_failed_etl_does_not_create_or_advance_checkpoint(tmp_path: Path):
    data_dir = tmp_path / "missing"
    database_url = f"sqlite:///{tmp_path / 'failed-checkpoint.db'}"
    data_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        run_etl(data_dir, database_url, source_name="1c_erp", watermark="2026-12-04T20:00:00Z")

    engine = get_engine(database_url)
    try:
        assert get_source_checkpoint(engine, "1c_erp") is None
        run = read_table(engine, "etl_runs").iloc[0]
        assert run["status"] == "failed"
        assert run["source_name"] == "1c_erp"
        assert run["source_watermark"] == "2026-12-04T20:00:00.000000Z"
    finally:
        engine.dispose()


def test_older_watermark_is_rejected_without_regressing_checkpoint(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'regression.db'}"
    generate_demo_data(data_dir, seed=43, months=3)
    run_etl(data_dir, database_url, source_name="1c_erp", watermark="2026-12-04T20:00:00Z")

    with pytest.raises(ValueError, match="Watermark regression"):
        run_etl(data_dir, database_url, source_name="1c_erp", watermark="2026-12-03T20:00:00Z")

    engine = get_engine(database_url)
    try:
        checkpoint = get_source_checkpoint(engine, "1c_erp")
        assert checkpoint["watermark_value"] == "2026-12-04T20:00:00.000000Z"
        runs = read_table(engine, "etl_runs").sort_values("started_at")
        assert runs["status"].tolist() == ["success", "failed"]
    finally:
        engine.dispose()
