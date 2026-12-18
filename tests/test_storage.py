import os
import uuid

import pandas as pd
import pytest

from sqlalchemy import inspect, text

from smartstock.storage import (
    INVENTORY, PRODUCTS, SALES, archive_source_files, finish_etl_run, get_engine, load_frames, read_source_archive_manifest, read_source_file, read_table, register_source_batch, restore_source_batch,
    start_etl_run, upgrade_schema,
)


def _roundtrip(database_url: str):
    engine = get_engine(database_url)
    try:
        PRODUCTS.create(engine, checkfirst=True)
        expected = pd.DataFrame([
            {"product_id": "TEST-1", "product_name": "Тестовый товар", "unit_cost": 125.5},
            {"product_id": "TEST-2", "product_name": "Ещё товар", "unit_cost": 80.0},
        ])
        load_frames(engine, {"products": expected})
        actual = read_table(engine, "products")
        pd.testing.assert_frame_equal(
            actual[expected.columns].sort_values("product_id").reset_index(drop=True),
            expected.sort_values("product_id").reset_index(drop=True),
            check_dtype=False,
        )
    finally:
        engine.dispose()


def test_sqlite_storage_roundtrip():
    _roundtrip("sqlite:///:memory:")


def test_postgresql_storage_roundtrip():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    _roundtrip(database_url)


def test_source_upsert_is_idempotent_and_updates_existing_row():
    engine = get_engine("sqlite:///:memory:")
    try:
        SALES.create(engine, checkfirst=True)
        first = pd.DataFrame([
            {"source_document_id": "DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 2},
            {"source_document_id": "DOC-1", "source_line_number": 2, "product_id": "P2", "quantity": 1},
        ])
        changed = pd.DataFrame([
            {"source_document_id": "DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 5},
        ])
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": changed})
        result = read_table(engine, "sales").sort_values("source_line_number")
        assert len(result) == 2
        assert result["quantity"].tolist() == [5, 1]
    finally:
        engine.dispose()


def test_inventory_upsert_uses_snapshot_business_key():
    engine = get_engine("sqlite:///:memory:")
    try:
        INVENTORY.create(engine, checkfirst=True)
        snapshot = pd.DataFrame([
            {"snapshot_date": pd.Timestamp("2026-01-01").date(), "product_id": "P1", "warehouse_id": "W1", "stock_quantity": 10},
        ])
        changed = snapshot.assign(stock_quantity=7)
        load_frames(engine, {"inventory": snapshot})
        load_frames(engine, {"inventory": changed})
        result = read_table(engine, "inventory")
        assert len(result) == 1
        assert result.loc[0, "stock_quantity"] == 7
    finally:
        engine.dispose()


def test_source_upsert_is_idempotent_in_postgresql_too():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    engine = get_engine(database_url)
    try:
        SALES.create(engine, checkfirst=True)
        first = pd.DataFrame([
            {"source_document_id": "PG-DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 2},
            {"source_document_id": "PG-DOC-1", "source_line_number": 2, "product_id": "P2", "quantity": 1},
        ])
        changed = pd.DataFrame([
            {"source_document_id": "PG-DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 5},
        ])
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": changed})
        result = read_table(engine, "sales")
        selected = result[result["source_document_id"].eq("PG-DOC-1")]
        assert len(selected) == 2
        assert selected.loc[selected["source_line_number"].eq(1), "quantity"].iloc[0] == 5
    finally:
        engine.dispose()


def test_upsert_rejects_missing_business_key():
    engine = get_engine("sqlite:///:memory:")
    try:
        with pytest.raises(ValueError, match="missing upsert key"):
            load_frames(engine, {"sales": pd.DataFrame({"product_id": ["P1"]})})
    finally:
        engine.dispose()


def test_etl_run_audit_roundtrip_on_sqlite():
    engine = get_engine("sqlite:///:memory:")
    try:
        run_id = start_etl_run(engine, [{"file": "sales.csv", "sha256": "abc123"}])
        finish_etl_run(engine, run_id, "success", metrics={"source_rows": 12, "accepted_rows": 11, "rejected_rows": 1})
        runs = read_table(engine, "etl_runs")
        assert len(runs) == 1
        assert runs.iloc[0]["status"] == "success"
        assert runs.iloc[0]["source_rows"] == 12
        assert runs.iloc[0]["finished_at"] is not None
    finally:
        engine.dispose()


def test_etl_run_audit_roundtrip_on_postgresql():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        run_id = start_etl_run(engine, [{"file": "sales.csv", "sha256": "pg-abc123"}])
        finish_etl_run(engine, run_id, "success", metrics={"source_rows": 8, "accepted_rows": 8, "rejected_rows": 0})
        runs = read_table(engine, "etl_runs")
        selected = runs[runs["run_id"].eq(run_id)]
        assert len(selected) == 1
        assert selected.iloc[0]["status"] == "success"
        assert selected.iloc[0]["source_rows"] == 8
    finally:
        engine.dispose()


def test_source_batch_registry_detects_exact_replay_on_sqlite():
    engine = get_engine("sqlite:///:memory:")
    try:
        manifest = [{"file": "sales.csv", "size_bytes": 128, "sha256": "abc"}]
        first_id, first_duplicate = register_source_batch(engine, manifest)
        second_id, second_duplicate = register_source_batch(engine, manifest)
        assert first_id == second_id
        assert first_duplicate is False
        assert second_duplicate is True
        batches = read_table(engine, "source_batches")
        assert len(batches) == 1
        assert batches.iloc[0]["delivery_count"] == 2
        assert len(batches.iloc[0]["manifest_sha256"]) == 64
    finally:
        engine.dispose()


def test_source_batch_registry_detects_exact_replay_on_postgresql():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        manifest = [{"file": f"pg-sales-{uuid.uuid4()}.csv", "size_bytes": 256, "sha256": str(uuid.uuid4())}]
        first_id, first_duplicate = register_source_batch(engine, manifest)
        second_id, second_duplicate = register_source_batch(engine, manifest)
        assert first_id == second_id
        assert first_duplicate is False
        assert second_duplicate is True
        batches = read_table(engine, "source_batches")
        selected = batches[batches["batch_id"].eq(first_id)]
        assert len(selected) == 1
        assert selected.iloc[0]["delivery_count"] == 2
    finally:
        engine.dispose()


def test_alembic_upgrade_creates_versioned_audit_and_batch_schema(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        inspector = inspect(engine)
        assert inspector.has_table("etl_runs")
        assert inspector.has_table("source_batches")
        assert inspector.has_table("source_batch_files")
        assert { "sales", "products", "warehouses", "inventory", "abc_xyz", "replenishment", "demand_forecasts", "forecast_evaluation", "quality_rejects" } <= set(inspector.get_table_names())
        assert inspector.has_table("alembic_version")
        assert {column["name"] for column in inspector.get_columns("etl_runs")} >= {
            "source_batch_id", "duplicate_delivery", "schema_drift", "reconciliation",
        }
    finally:
        engine.dispose()


def test_postgresql_alembic_upgrade_records_batch_schema_revision():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        inspector = inspect(engine)
        assert inspector.has_table("etl_runs")
        assert inspector.has_table("source_batches")
        assert inspector.has_table("source_batch_files")
        assert inspector.has_table("alembic_version")
        assert {column["name"] for column in inspector.get_columns("etl_runs")} >= {
            "source_batch_id", "duplicate_delivery", "schema_drift", "reconciliation",
        }
    finally:
        engine.dispose()


def test_migration_preserves_previously_etl_managed_tables(tmp_path):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    database_url = f"sqlite:///{tmp_path / 'legacy.db'}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "20261204_0003")

    engine = get_engine(database_url)
    try:
        pd.DataFrame([{"product_id": "LEGACY-P1", "product_name": "Старый товар", "unit_cost": 42.0}]).to_sql(
            "products", engine, index=False
        )
        pd.DataFrame([{
            "source_document_id": "LEGACY-D1", "source_line_number": 1.0,
            "date": pd.Timestamp("2026-01-02"), "product_id": "LEGACY-P1", "quantity": 3.0, "revenue": 150.0,
        }]).to_sql("sales", engine, index=False)
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE UNIQUE INDEX uq_sales_source_document_id_source_line_number "
                "ON sales (source_document_id, source_line_number)"
            ))
    finally:
        engine.dispose()

    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        assert read_table(engine, "products").iloc[0]["product_id"] == "LEGACY-P1"
        migrated_sale = read_table(engine, "sales").iloc[0]
        assert migrated_sale["source_document_id"] == "LEGACY-D1"
        assert migrated_sale["source_line_number"] == 1
        assert str(migrated_sale["date"])[:10] == "2026-01-02"
        with engine.connect() as conn:
            legacy_products = pd.read_sql('SELECT * FROM "_legacy_0004_products"', conn)
            legacy_sales = pd.read_sql('SELECT * FROM "_legacy_0004_sales"', conn)
        assert legacy_products.iloc[0]["product_id"] == "LEGACY-P1"
        assert legacy_sales.iloc[0]["source_document_id"] == "LEGACY-D1"
        assert inspect(engine).get_pk_constraint("sales")["constrained_columns"] == [
            "source_document_id", "source_line_number",
        ]
    finally:
        engine.dispose()


def test_derived_refresh_preserves_versioned_schema_and_clears_stale_rows(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'derived-schema.db'}"
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        inspector = inspect(engine)
        expected_columns = {column["name"] for column in inspector.get_columns("abc_xyz")}
        assert {"product_id", "abc_xyz", "revenue_net", "demand_cv"} <= expected_columns

        load_frames(engine, {"abc_xyz": pd.DataFrame([{"product_id": "P1", "abc_xyz": "A-X"}])})
        assert len(read_table(engine, "abc_xyz")) == 1

        load_frames(engine, {"abc_xyz": pd.DataFrame(columns=["product_id", "abc_xyz"])})
        assert len(read_table(engine, "abc_xyz")) == 0
        assert inspector.has_table("abc_xyz")
        assert {column["name"] for column in inspect(engine).get_columns("abc_xyz")} == expected_columns
    finally:
        engine.dispose()


def test_source_batch_archive_is_immutable_and_replayable(tmp_path):
    import hashlib
    from pathlib import Path

    engine = get_engine("sqlite:///:memory:")
    try:
        data_dir = Path(tmp_path)
        payload = b"document_id,amount\\nD-1,125.50\\n"
        (data_dir / "sales.csv").write_bytes(payload)
        manifest = [{
            "file": "sales.csv", "status": "present",
            "size_bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
        }]
        batch_id, duplicate = register_source_batch(engine, manifest)
        assert duplicate is False
        assert archive_source_files(engine, batch_id, data_dir, manifest) == (1, len(payload))
        assert read_source_file(engine, batch_id, "sales.csv") == payload
        archive_manifest = read_source_archive_manifest(engine, batch_id)
        assert archive_manifest.iloc[0]["file_name"] == "sales.csv"
        assert archive_manifest.iloc[0]["size_bytes"] == len(payload)
        restored_dir = tmp_path / "restored"
        restored = restore_source_batch(engine, batch_id, restored_dir)
        assert restored[0]["sha256"] == manifest[0]["sha256"]
        assert (restored_dir / "sales.csv").read_bytes() == payload
        assert restore_source_batch(engine, batch_id, restored_dir)[0]["file"] == "sales.csv"
        (restored_dir / "sales.csv").write_bytes(b"tampered")
        with pytest.raises(FileExistsError, match="Refusing to overwrite"):
            restore_source_batch(engine, batch_id, restored_dir)
        with pytest.raises(ValueError, match="must be a UUID"):
            restore_source_batch(engine, "../escape", tmp_path / "unsafe")
        assert archive_source_files(engine, batch_id, data_dir, manifest) == (0, 0)
        archived = read_table(engine, "source_batch_files")
        assert len(archived) == 1
        assert archived.iloc[0]["sha256"] == manifest[0]["sha256"]
    finally:
        engine.dispose()


def test_source_archive_rejects_file_changed_after_manifest(tmp_path):
    from pathlib import Path

    engine = get_engine("sqlite:///:memory:")
    try:
        data_dir = Path(tmp_path)
        (data_dir / "sales.csv").write_bytes(b"old")
        manifest = [{"file": "sales.csv", "status": "present", "size_bytes": 3, "sha256": "0" * 64}]
        batch_id, _ = register_source_batch(engine, manifest)
        with pytest.raises(ValueError, match="changed after manifest"):
            archive_source_files(engine, batch_id, data_dir, manifest)
    finally:
        engine.dispose()


def _archive_test_batch(engine, source_dir, files):
    import hashlib

    source_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for file_name, content in files.items():
        (source_dir / file_name).write_bytes(content)
        manifest.append({
            "file": file_name,
            "status": "present",
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        })
    batch_id, duplicate = register_source_batch(engine, manifest)
    assert duplicate is False
    archive_source_files(engine, batch_id, source_dir, manifest)
    return batch_id


def test_source_batch_restore_preflights_conflicts_before_writing(tmp_path):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {
                "a-first.csv": b"id,value\\n1,ok\\n",
                "z-conflict.csv": b"id,value\\n2,archive\\n",
            },
        )
        target_dir = tmp_path / "restore-conflict"
        target_dir.mkdir()
        conflicting_file = target_dir / "z-conflict.csv"
        conflicting_file.write_bytes(b"different existing content")

        with pytest.raises(FileExistsError, match="Refusing to overwrite different file"):
            restore_source_batch(engine, batch_id, target_dir)

        assert not (target_dir / "a-first.csv").exists()
        assert conflicting_file.read_bytes() == b"different existing content"
    finally:
        engine.dispose()


def test_source_batch_restore_rejects_dangling_symlink(tmp_path):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {"sales.csv": b"id,value\\n1,ok\\n"},
        )
        target_dir = tmp_path / "restore-symlink"
        target_dir.mkdir()
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        outside_target = outside_dir / "created-by-link.csv"
        link = target_dir / "sales.csv"
        link.symlink_to(outside_target)

        with pytest.raises(FileExistsError, match="symbolic link"):
            restore_source_batch(engine, batch_id, target_dir)

        assert link.is_symlink()
        assert not outside_target.exists()
    finally:
        engine.dispose()


def test_source_batch_restore_rejects_symlinked_target_directory(tmp_path):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {"sales.csv": b"id,value\\n1,ok\\n"},
        )
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        target_link = tmp_path / "restore-link"
        target_link.symlink_to(outside_dir, target_is_directory=True)

        with pytest.raises(ValueError, match="must not contain symbolic links"):
            restore_source_batch(engine, batch_id, target_link)

        assert list(outside_dir.iterdir()) == []
    finally:
        engine.dispose()


def test_source_batch_restore_rejects_symlinked_parent_directory(tmp_path):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {"sales.csv": b"id,value\\n1,ok\\n"},
        )
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        parent_link = tmp_path / "parent-link"
        parent_link.symlink_to(outside_dir, target_is_directory=True)
        target_dir = parent_link / "restore"

        with pytest.raises(ValueError, match="must not contain symbolic links"):
            restore_source_batch(engine, batch_id, target_dir)

        assert list(outside_dir.iterdir()) == []
    finally:
        engine.dispose()


def test_source_batch_restore_rolls_back_files_when_a_write_fails(tmp_path, monkeypatch):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {
                "a-first.csv": b"id,value\\n1,first\\n",
                "b-second.csv": b"id,value\\n2,second\\n",
            },
        )
        target_dir = tmp_path / "restore-write-failure"
        real_fdopen = os.fdopen
        calls = 0

        def fail_second_open(file_descriptor, mode):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated restore write failure")
            return real_fdopen(file_descriptor, mode)

        monkeypatch.setattr("smartstock.storage.os.fdopen", fail_second_open)
        with pytest.raises(OSError, match="simulated restore write failure"):
            restore_source_batch(engine, batch_id, target_dir)

        assert not (target_dir / "a-first.csv").exists()
        assert not (target_dir / "b-second.csv").exists()
    finally:
        engine.dispose()


def test_source_batch_restore_rejects_corrupted_archive_before_creating_destination(tmp_path):
    engine = get_engine("sqlite:///:memory:")
    try:
        source_dir = tmp_path / "source"
        batch_id = _archive_test_batch(
            engine,
            source_dir,
            {
                "a-first.csv": b"id,value\\n1,ok\\n",
                "z-corrupt.csv": b"id,value\\n2,ok\\n",
            },
        )
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE source_batch_files SET content = :content "
                    "WHERE batch_id = :batch_id AND file_name = :file_name"
                ),
                {
                    "content": b"id,value\\n2,no\\n",
                    "batch_id": batch_id,
                    "file_name": "z-corrupt.csv",
                },
            )

        target_dir = tmp_path / "restore-corrupt"
        with pytest.raises(ValueError, match="failed integrity check"):
            restore_source_batch(engine, batch_id, target_dir)

        # The complete archive is checked before the destination is created
        # or any earlier member is written.
        assert not target_dir.exists()
    finally:
        engine.dispose()


def test_cli_restore_restores_archived_batch_to_batch_specific_directory(
    tmp_path, monkeypatch, capsys
):
    from smartstock import cli

    engine = get_engine("sqlite:///:memory:")
    source_dir = tmp_path / "source"
    payload = b"id,value\\n1,restored\\n"
    batch_id = _archive_test_batch(
        engine,
        source_dir,
        {"sales.csv": payload},
    )
    output_root = tmp_path / "restored_batches"
    monkeypatch.setattr(cli, "get_engine", lambda _database_url: engine)
    monkeypatch.setattr(
        "sys.argv",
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

    restored_file = output_root / batch_id / "sales.csv"
    assert restored_file.read_bytes() == payload
    output = capsys.readouterr().out
    assert f"Restored 1 files to {output_root / batch_id}" in output
    assert "sha256=" in output

