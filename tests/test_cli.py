import sys

from smartstock import cli
from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl


def test_restore_command_restores_an_archived_batch_end_to_end(tmp_path, monkeypatch, capsys):
    data_dir = tmp_path / "raw"
    generate_demo_data(data_dir, seed=43, months=3)
    database_url = f"sqlite:///{tmp_path / 'restore-cli.db'}"
    metrics = run_etl(data_dir, database_url)
    batch_id = metrics["source_batch_id"]

    output_root = tmp_path / "restored"
    target_dir = output_root / batch_id
    monkeypatch.setattr(cli, "DATABASE_URL", database_url)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smartstock",
            "restore",
            "--batch-id",
            batch_id,
            "--output-dir",
            str(output_root),
        ],
    )

    cli.main()

    expected_files = sorted(path.name for path in data_dir.glob("*.csv"))
    restored_files = sorted(path.name for path in target_dir.glob("*.csv"))
    assert restored_files == expected_files
    for filename in expected_files:
        assert (target_dir / filename).read_bytes() == (data_dir / filename).read_bytes()

    output = capsys.readouterr().out
    assert f"Restored {len(expected_files)} files to {target_dir}" in output
    assert "sales.csv:" in output
    assert "sha256=" in output

def test_history_command_reports_batch_checkpoint_counts_and_duration(
    tmp_path, monkeypatch, capsys
):
    import json

    from smartstock.demo_data import generate_demo_data
    from smartstock.etl import run_etl

    data_dir = tmp_path / "raw"
    generate_demo_data(data_dir, seed=52, months=3)
    database_url = f"sqlite:///{tmp_path / 'history-cli.db'}"
    metrics = run_etl(
        data_dir,
        database_url,
        source_name="1c_ut",
        watermark="2026-12-18T10:00:00+03:00",
    )
    monkeypatch.setattr(cli, "DATABASE_URL", database_url)
    monkeypatch.setattr(
        sys,
        "argv",
        ["smartstock", "history", "--run-id", metrics["run_id"]],
    )

    cli.main()

    result = json.loads(capsys.readouterr().out)
    assert result["returned"] == 1
    run = result["runs"][0]
    assert run["run_id"] == metrics["run_id"]
    assert run["status"] == "success"
    assert run["duration_seconds"] >= 0
    assert run["source"]["name"] == "1c_ut"
    assert run["source"]["checkpoint_status"] == "advanced_by_this_run"
    assert run["batch"]["batch_id"] == metrics["source_batch_id"]
    assert run["batch"]["delivery_count"] == 1
    assert run["quality"]["sales_source_rows"] > 0
    assert run["quality"]["all_entity_rejected_rows"] >= 0
    assert run["batch"]["files"]


def test_history_command_distinguishes_exact_replay_from_checkpoint_advance(
    tmp_path, monkeypatch, capsys
):
    import json

    import pytest

    from smartstock.demo_data import generate_demo_data
    from smartstock.etl import run_etl

    data_dir = tmp_path / "replay"
    generate_demo_data(data_dir, seed=62, months=3)
    database_url = f"sqlite:///{tmp_path / 'history-replay.db'}"
    first = run_etl(
        data_dir,
        database_url,
        source_name="1c_ut",
        watermark="2026-12-18T10:00:00Z",
    )
    replay = run_etl(
        data_dir,
        database_url,
        source_name="1c_ut",
        watermark="2026-12-18T10:00:00+00:00",
    )
    assert first["checkpoint_advanced"] is True
    assert replay["duplicate_delivery"] is True
    assert replay["checkpoint_advanced"] is False

    monkeypatch.setattr(cli, "DATABASE_URL", database_url)
    monkeypatch.setattr(
        sys,
        "argv",
        ["smartstock", "history", "--run-id", replay["run_id"]],
    )
    cli.main()

    result = json.loads(capsys.readouterr().out)
    run = result["runs"][0]
    assert run["batch"]["duplicate_delivery"] is True
    assert run["batch"]["delivery_count"] == 2
    assert run["source"]["requested_watermark"] == run["source"]["current_checkpoint"]
    assert run["source"]["checkpoint_status"] == "already_at_or_beyond"


def test_history_command_rejects_out_of_range_limit(monkeypatch):
    import pytest

    monkeypatch.setattr(sys, "argv", ["smartstock", "history", "--limit", "0"])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2

