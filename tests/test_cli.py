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
