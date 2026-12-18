from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import (
    Column, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, LargeBinary, MetaData, String, Table, Text, Boolean,
    create_engine, insert, select, text, update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

UPSERT_KEYS: dict[str, tuple[str, ...]] = {
    "sales": ("source_document_id", "source_line_number"),
    "inventory": ("snapshot_date", "product_id", "warehouse_id"),
    "products": ("product_id",),
    "warehouses": ("warehouse_id",),
    "replenishment_history": ("snapshot_date", "product_id", "warehouse_id"),
    "procurement_plan_history": ("snapshot_date", "product_id", "warehouse_id"),
    "inventory_priority_history": ("snapshot_date", "product_id"),
    "abc_xyz_history": ("snapshot_date", "product_id"),
    "forecast_evaluation_history": ("snapshot_date", "product_id", "model"),
    "forecast_vintages": ("etl_run_id", "product_id", "forecast_date"),
}
UPSERT_CHUNK_SIZE = 100
AUDIT_METADATA = MetaData()
SOURCE_BATCHES = Table(
    "source_batches",
    AUDIT_METADATA,
    Column("batch_id", String(36), primary_key=True),
    Column("manifest_sha256", String(64), nullable=False, unique=True),
    Column("source_manifest", JSON, nullable=False),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("delivery_count", Integer, nullable=False, default=1),
)
SOURCE_BATCH_FILES = Table(
    "source_batch_files",
    AUDIT_METADATA,
    Column("batch_id", String(36), ForeignKey("source_batches.batch_id"), primary_key=True),
    Column("file_name", String(255), primary_key=True),
    Column("sha256", String(64), nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("content", LargeBinary, nullable=False),
    Column("archived_at", DateTime(timezone=True), nullable=False),
)
Index("ix_source_batch_files_sha256", SOURCE_BATCH_FILES.c.sha256)
ETL_RUNS = Table(
    "etl_runs",
    AUDIT_METADATA,
    Column("run_id", String(36), primary_key=True),
    Column("status", String(16), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("source_manifest", JSON, nullable=False),
    Column("source_rows", Integer),
    Column("accepted_rows", Integer),
    Column("rejected_rows", Integer),
    Column("products", Integer),
    Column("replenishment_rows", Integer),
    Column("forecast_rows", Integer),
    Column("procurement_rows", Integer), Column("procurement_value", Float),
    Column("procurement_budget_blocked_rows", Integer), Column("supplier_terms_rows", Integer),
    Column("open_purchase_order_lines", Integer),
    Column("error_message", Text),
    Column("source_batch_id", String(36)),
    Column("duplicate_delivery", Integer, nullable=False, default=0),
    Column("source_name", String(128)),
    Column("source_watermark", String(64)),
    Column("schema_drift", JSON),
    Column("reconciliation", JSON),
)
SOURCE_CHECKPOINTS = Table(
    "source_checkpoints", AUDIT_METADATA,
    Column("source_name", String(128), primary_key=True),
    Column("watermark_value", String(64), nullable=False),
    Column("batch_id", String(36), ForeignKey("source_batches.batch_id"), nullable=False),
    Column("etl_run_id", String(36), ForeignKey("etl_runs.run_id"), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


# Versioned analytical schema. Pandas may append rows, but must not own table DDL.
SALES = Table(
    "sales", AUDIT_METADATA,
    Column("source_document_id", String(255), primary_key=True),
    Column("source_line_number", Integer, primary_key=True),
    Column("date", Date), Column("product_id", String(128)),
    Column("warehouse_id", String(128)), Column("quantity", Float),
    Column("revenue", Float), Column("cost", Float), Column("operation_type", String(16)),
    Column("gross_profit", Float), Column("gross_margin", Float), Column("month", String(7)),
)
PRODUCTS = Table(
    "products", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("product_name", String(255)), Column("category", String(255)),
    Column("unit", String(32)), Column("unit_cost", Float), Column("lead_time_days", Integer),
)
WAREHOUSES = Table(
    "warehouses", AUDIT_METADATA,
    Column("warehouse_id", String(128), primary_key=True),
    Column("warehouse_name", String(255)),
)
INVENTORY = Table(
    "inventory", AUDIT_METADATA,
    Column("snapshot_date", Date, primary_key=True),
    Column("product_id", String(128), primary_key=True),
    Column("warehouse_id", String(128), primary_key=True),
    Column("stock_quantity", Float), Column("unit_cost", Float),
)
ABC_XYZ = Table(
    "abc_xyz", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("revenue_net", Float), Column("revenue_share", Float),
    Column("cumulative_share", Float), Column("abc_class", String(1)),
    Column("monthly_mean_demand", Float), Column("demand_cv", Float),
    Column("xyz_class", String(1)), Column("abc_xyz", String(3)),
)
REPLENISHMENT = Table(
    "replenishment", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("warehouse_id", String(128), primary_key=True),
    Column("current_stock", Float), Column("snapshot_date", Date),
    Column("avg_daily_demand", Float), Column("daily_demand_std", Float),
    Column("product_name", String(255)), Column("category", String(255)),
    Column("lead_time_days", Float), Column("safety_stock", Float),
    Column("reorder_point", Float), Column("stockout_risk", Boolean),
    Column("suggested_order_qty", Integer), Column("stock_status", String(32)),
)
DEMAND_FORECASTS = Table(
    "demand_forecasts", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("forecast_quantity", Float), Column("model", String(64)),
    Column("validation_wape", Float),
)
FORECAST_EVALUATION = Table(
    "forecast_evaluation", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("model", String(64), primary_key=True),
    Column("folds", Integer), Column("mae", Float), Column("rmse", Float), Column("wape", Float),
)
INVENTORY_ECONOMICS = Table(
    "inventory_economics", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("warehouse_id", String(128), primary_key=True),
    Column("snapshot_date", Date),
    Column("product_name", String(255)), Column("category", String(255)),
    Column("current_stock", Float), Column("unit_cost", Float),
    Column("inventory_value", Float), Column("avg_daily_demand", Float),
    Column("days_of_cover", Float), Column("target_stock_units", Float),
    Column("excess_stock_units", Float), Column("excess_stock_value", Float),
    Column("shortage_units", Float), Column("shortage_value", Float),
    Column("annual_holding_cost_estimate", Float), Column("stockout_exposure_value", Float),
)
INVENTORY_PRIORITY = Table(
    "inventory_priority", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("revenue", Float), Column("gross_profit", Float),
    Column("revenue_abc", String(1)), Column("profit_abc", String(1)),
    Column("xyz_class", String(1)), Column("monthly_mean_demand", Float),
    Column("demand_cv", Float), Column("inventory_value", Float),
    Column("excess_stock_value", Float), Column("shortage_value", Float),
    Column("stockout_exposure_value", Float), Column("priority", String(2)),
    Column("priority_reason", Text),
)
SUPPLIER_TERMS = Table(
    "supplier_terms", AUDIT_METADATA,
    Column("supplier_id", String(128), primary_key=True),
    Column("product_id", String(128), primary_key=True),
    Column("min_order_qty", Float, nullable=False),
    Column("pack_multiple", Integer, nullable=False),
    Column("unit_cost", Float, nullable=False),
    Column("lead_time_days", Float, nullable=False),
    Column("active", Boolean, nullable=False),
)
OPEN_PURCHASE_ORDERS = Table(
    "open_purchase_orders", AUDIT_METADATA,
    Column("purchase_order_id", String(128), primary_key=True),
    Column("line_number", Integer, primary_key=True),
    Column("supplier_id", String(128)), Column("product_id", String(128), nullable=False),
    Column("warehouse_id", String(128), nullable=False),
    Column("ordered_qty", Float, nullable=False), Column("received_qty", Float, nullable=False),
    Column("expected_receipt_date", Date, nullable=False), Column("status", String(16), nullable=False),
)
PROCUREMENT_PLAN = Table(
    "procurement_plan", AUDIT_METADATA,
    Column("product_id", String(128), primary_key=True),
    Column("warehouse_id", String(128), primary_key=True),
    Column("product_name", String(255)), Column("supplier_id", String(128)),
    Column("priority", String(2)), Column("snapshot_date", Date),
    Column("current_stock", Float), Column("suggested_order_qty", Integer),
    Column("inbound_qty", Float), Column("overdue_inbound_qty", Float), Column("net_requirement", Float),
    Column("min_order_qty", Float), Column("pack_multiple", Integer),
    Column("unit_cost", Float), Column("lead_time_days", Float),
    Column("order_qty", Integer), Column("order_value", Float),
    Column("budget_status", String(32)), Column("budget_remaining", Float),
    Column("decision_reason", Text),
)
QUALITY_REJECTS = Table(
    "quality_rejects", AUDIT_METADATA,
    Column("reject_id", Integer, primary_key=True, autoincrement=True),
    Column("source_table", String(32)), Column("reject_reason", Text),
    Column("source_document_id", String(255)), Column("source_line_number", Float),
    Column("date", Date), Column("product_id", String(128)), Column("warehouse_id", String(128)),
    Column("quantity", Float), Column("revenue", Float), Column("cost", Float),
    Column("operation_type", String(16)), Column("product_name", String(255)),
    Column("category", String(255)), Column("unit", String(32)), Column("unit_cost", Float),
    Column("lead_time_days", Float), Column("warehouse_name", String(255)),
    Column("snapshot_date", Date), Column("stock_quantity", Float),
)

# Query paths used by dashboard filters, latest-stock views and forecast charts.
Index("ix_sales_date_product", SALES.c.date, SALES.c.product_id)
Index("ix_sales_warehouse_date", SALES.c.warehouse_id, SALES.c.date)
Index("ix_inventory_product_warehouse_date", INVENTORY.c.product_id, INVENTORY.c.warehouse_id, INVENTORY.c.snapshot_date)
Index("ix_replenishment_stockout", REPLENISHMENT.c.stockout_risk, REPLENISHMENT.c.warehouse_id)
Index("ix_demand_forecasts_date_product", DEMAND_FORECASTS.c.date, DEMAND_FORECASTS.c.product_id)
Index("ix_quality_rejects_source_table", QUALITY_REJECTS.c.source_table)
Index("ix_inventory_economics_excess", INVENTORY_ECONOMICS.c.excess_stock_value)
Index("ix_inventory_economics_exposure", INVENTORY_ECONOMICS.c.stockout_exposure_value)
Index("ix_inventory_priority_level", INVENTORY_PRIORITY.c.priority)
Index("ix_supplier_terms_product", SUPPLIER_TERMS.c.product_id, SUPPLIER_TERMS.c.active)
Index("ix_open_po_product_warehouse_date", OPEN_PURCHASE_ORDERS.c.product_id, OPEN_PURCHASE_ORDERS.c.warehouse_id, OPEN_PURCHASE_ORDERS.c.expected_receipt_date)
Index("ix_procurement_plan_priority", PROCUREMENT_PLAN.c.priority, PROCUREMENT_PLAN.c.budget_status)


def upgrade_schema(database_url: str) -> None:
    """Apply versioned operational-schema migrations before ETL starts."""
    from alembic import command
    from alembic.config import Config

    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    project_root = Path(__file__).resolve().parents[2]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")


def get_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url, future=True, pool_pre_ping=True)


def register_source_batch(engine: Engine, source_manifest: list[dict[str, Any]]) -> tuple[str, bool]:
    """Register a content-addressed source delivery and flag exact manifest replays."""
    canonical = json.dumps(source_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    manifest_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    proposed_id = str(uuid.uuid4())
    dialect = engine.dialect.name
    insert_fn = sqlite_insert if dialect == "sqlite" else pg_insert if dialect == "postgresql" else None
    if insert_fn is None:
        raise ValueError(f"Source batch registry is not configured for dialect: {dialect}")

    with engine.begin() as conn:
        SOURCE_BATCHES.create(conn, checkfirst=True)
        statement = insert_fn(SOURCE_BATCHES).values(
            batch_id=proposed_id,
            manifest_sha256=manifest_hash,
            source_manifest=source_manifest,
            first_seen_at=now,
            last_seen_at=now,
            delivery_count=1,
        ).on_conflict_do_nothing(index_elements=[SOURCE_BATCHES.c.manifest_sha256])
        inserted_id = conn.execute(
            statement.returning(SOURCE_BATCHES.c.batch_id)
        ).scalar_one_or_none()
        inserted = inserted_id is not None
        if not inserted:
            conn.execute(
                update(SOURCE_BATCHES)
                .where(SOURCE_BATCHES.c.manifest_sha256 == manifest_hash)
                .values(
                    last_seen_at=now,
                    delivery_count=SOURCE_BATCHES.c.delivery_count + 1,
                )
            )
        batch_id = conn.execute(
            select(SOURCE_BATCHES.c.batch_id).where(SOURCE_BATCHES.c.manifest_sha256 == manifest_hash)
        ).scalar_one()
    return str(batch_id), not inserted



def archive_source_files(
    engine: Engine,
    batch_id: str,
    data_dir: Path,
    source_manifest: list[dict[str, Any]],
) -> tuple[int, int]:
    """Persist exact source bytes once; an existing batch/file is immutable."""
    archived_files = 0
    archived_bytes = 0
    dialect = engine.dialect.name
    insert_fn = sqlite_insert if dialect == "sqlite" else pg_insert if dialect == "postgresql" else None
    if insert_fn is None:
        raise ValueError(f"Source file archive is not configured for dialect: {dialect}")

    with engine.begin() as conn:
        SOURCE_BATCH_FILES.create(conn, checkfirst=True)
        for item in source_manifest:
            if item.get("status") != "present":
                continue
            file_name = str(item["file"])
            path = (data_dir / file_name).resolve()
            root = data_dir.resolve()
            if path.parent != root:
                raise ValueError(f"Source file must be directly inside data directory: {file_name}")
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if digest != item.get("sha256") or len(content) != item.get("size_bytes"):
                raise ValueError(f"Source file changed after manifest calculation: {file_name}")

            statement = insert_fn(SOURCE_BATCH_FILES).values(
                batch_id=batch_id,
                file_name=file_name,
                sha256=digest,
                size_bytes=len(content),
                content=content,
                archived_at=datetime.now(timezone.utc),
            ).on_conflict_do_nothing(
                index_elements=[SOURCE_BATCH_FILES.c.batch_id, SOURCE_BATCH_FILES.c.file_name]
            )
            inserted_id = conn.execute(
                statement.returning(SOURCE_BATCH_FILES.c.file_name)
            ).scalar_one_or_none()
            stored = conn.execute(
                select(SOURCE_BATCH_FILES.c.sha256, SOURCE_BATCH_FILES.c.size_bytes)
                .where(
                    SOURCE_BATCH_FILES.c.batch_id == batch_id,
                    SOURCE_BATCH_FILES.c.file_name == file_name,
                )
            ).one()
            if stored.sha256 != digest or stored.size_bytes != len(content):
                raise ValueError(f"Immutable source archive conflict for {file_name}")
            if inserted_id is not None:
                archived_files += 1
                archived_bytes += len(content)
    return archived_files, archived_bytes


def read_source_file(engine: Engine, batch_id: str, file_name: str) -> bytes:
    """Return archived source bytes for deterministic replay or investigation."""
    with engine.connect() as conn:
        row = conn.execute(
            select(SOURCE_BATCH_FILES.c.content)
            .where(
                SOURCE_BATCH_FILES.c.batch_id == batch_id,
                SOURCE_BATCH_FILES.c.file_name == file_name,
            )
        ).one_or_none()
    if row is None:
        raise FileNotFoundError(f"No archived source file {file_name!r} for batch {batch_id}")
    return bytes(row.content)


def restore_source_batch(engine: Engine, batch_id: str, target_dir: Path) -> list[dict[str, Any]]:
    """Restore a verified batch without following links or leaving partial files on failure."""
    try:
        uuid.UUID(batch_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("batch_id must be a UUID") from exc

    with engine.connect() as conn:
        rows = conn.execute(
            select(
                SOURCE_BATCH_FILES.c.file_name,
                SOURCE_BATCH_FILES.c.sha256,
                SOURCE_BATCH_FILES.c.size_bytes,
                SOURCE_BATCH_FILES.c.content,
            )
            .where(SOURCE_BATCH_FILES.c.batch_id == batch_id)
            .order_by(SOURCE_BATCH_FILES.c.file_name)
        ).all()
    if not rows:
        raise FileNotFoundError(f"No archived files found for source batch {batch_id}")

    # Verify the complete archive before touching the destination directory.
    verified: list[tuple[str, bytes, str]] = []
    seen_names: set[str] = set()
    for row in rows:
        file_name = str(row.file_name)
        if Path(file_name).name != file_name or file_name in {"", ".", ".."}:
            raise ValueError(f"Unsafe archived filename: {file_name!r}")
        if file_name in seen_names:
            raise ValueError(f"Duplicate archived filename: {file_name!r}")
        seen_names.add(file_name)

        content = bytes(row.content)
        digest = hashlib.sha256(content).hexdigest()
        if digest != row.sha256 or len(content) != row.size_bytes:
            raise ValueError(f"Archived source payload failed integrity check: {file_name}")
        verified.append((file_name, content, digest))

    # Do not let a caller redirect the restore through a symlinked target
    # directory or any existing parent component. Resolve only after building
    # the lexical absolute path so the comparison detects every symlink hop.
    requested_target = Path(os.path.abspath(Path(target_dir)))
    resolved_target = requested_target.resolve(strict=False)
    if os.path.normcase(str(resolved_target)) != os.path.normcase(str(requested_target)):
        raise ValueError(
            f"Restore destination path must not contain symbolic links: {requested_target}"
        )
    target_dir = requested_target
    target_dir.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[Path, bytes]] = []
    for file_name, content, _digest in verified:
        destination = target_dir / file_name
        # is_symlink() also detects dangling links; exists() alone does not.
        if destination.is_symlink():
            raise FileExistsError(f"Refusing to restore through symbolic link: {destination}")
        if destination.exists():
            if not destination.is_file():
                raise FileExistsError(f"Refusing to overwrite non-file destination: {destination}")
            if destination.read_bytes() != content:
                raise FileExistsError(f"Refusing to overwrite different file: {destination}")
        else:
            pending.append((destination, content))

    # Exclusive creation prevents overwrites and closes the check/write race.
    # If any write fails, remove only files created by this restore operation.
    created: list[tuple[Path, int, int]] = []
    try:
        for destination, content in pending:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            try:
                file_descriptor = os.open(destination, flags, 0o600)
            except FileExistsError:
                # A concurrent restore may have completed the same file after
                # preflight. Accept only an identical regular file, never a link.
                if destination.is_symlink():
                    raise FileExistsError(
                        f"Refusing to restore through symbolic link: {destination}"
                    ) from None
                if destination.is_file() and destination.read_bytes() == content:
                    continue
                raise FileExistsError(
                    f"Refusing to overwrite different file: {destination}"
                ) from None

            try:
                identity = os.fstat(file_descriptor)
                created.append((destination, identity.st_dev, identity.st_ino))
                try:
                    stream = os.fdopen(file_descriptor, "wb")
                except Exception:
                    os.close(file_descriptor)
                    raise
                with stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
            except Exception:
                # The outer cleanup uses the inode captured immediately after
                # exclusive creation, so a path replaced by another process is
                # not removed accidentally.
                raise
    except Exception:
        for destination, device, inode in reversed(created):
            try:
                current = destination.lstat()
            except FileNotFoundError:
                continue
            if (current.st_dev, current.st_ino) == (device, inode):
                destination.unlink()
        raise

    return [
        {
            "file": file_name,
            "size_bytes": len(content),
            "sha256": digest,
            "path": str(target_dir / file_name),
        }
        for file_name, content, digest in verified
    ]


def read_source_archive_manifest(engine: Engine, batch_id: str | None = None) -> pd.DataFrame:
    """List archived file metadata without loading potentially large BLOB payloads."""
    statement = select(
        SOURCE_BATCH_FILES.c.batch_id,
        SOURCE_BATCH_FILES.c.file_name,
        SOURCE_BATCH_FILES.c.sha256,
        SOURCE_BATCH_FILES.c.size_bytes,
        SOURCE_BATCH_FILES.c.archived_at,
    ).order_by(SOURCE_BATCH_FILES.c.archived_at.desc(), SOURCE_BATCH_FILES.c.file_name)
    if batch_id is not None:
        statement = statement.where(SOURCE_BATCH_FILES.c.batch_id == batch_id)
    with engine.connect() as conn:
        return pd.read_sql(statement, conn)


def start_etl_run(
    engine: Engine,
    source_manifest: list[dict[str, Any]],
    source_batch_id: str | None = None,
    duplicate_delivery: bool = False,
    source_name: str | None = None,
    source_watermark: str | None = None,
) -> str:
    run_id = str(uuid.uuid4())
    with engine.begin() as conn:
        ETL_RUNS.create(conn, checkfirst=True)
        conn.execute(insert(ETL_RUNS).values(
            run_id=run_id,
            status="running",
            started_at=datetime.now(timezone.utc),
            source_manifest=source_manifest,
            source_batch_id=source_batch_id,
            duplicate_delivery=int(duplicate_delivery),
            source_name=source_name,
            source_watermark=source_watermark,
        ))
    return run_id


def normalize_watermark(value: str | datetime) -> str:
    """Normalize an ISO-8601 cursor to a sortable UTC representation."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("watermark must be an ISO-8601 datetime with timezone") from exc
    else:
        raise ValueError("watermark must be an ISO-8601 datetime with timezone")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("watermark must include an explicit timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def get_source_checkpoint(engine: Engine, source_name: str) -> dict[str, Any] | None:
    name = source_name.strip()
    if not name or len(name) > 128:
        raise ValueError("source_name must contain 1-128 non-whitespace characters")
    with engine.connect() as conn:
        row = conn.execute(
            select(SOURCE_CHECKPOINTS).where(SOURCE_CHECKPOINTS.c.source_name == name)
        ).mappings().one_or_none()
    return dict(row) if row is not None else None


def advance_source_checkpoint(
    engine: Engine,
    source_name: str,
    watermark: str | datetime,
    batch_id: str,
    etl_run_id: str,
) -> dict[str, Any]:
    """Advance a source cursor monotonically; older/equal deliveries never move it back."""
    name = source_name.strip()
    if not name or len(name) > 128:
        raise ValueError("source_name must contain 1-128 non-whitespace characters")
    normalized = normalize_watermark(watermark)
    dialect = engine.dialect.name
    insert_fn = sqlite_insert if dialect == "sqlite" else pg_insert if dialect == "postgresql" else None
    if insert_fn is None:
        raise ValueError(f"Source checkpoints are not configured for dialect: {dialect}")
    now = datetime.now(timezone.utc)
    statement = insert_fn(SOURCE_CHECKPOINTS).values(
        source_name=name, watermark_value=normalized, batch_id=batch_id,
        etl_run_id=etl_run_id, updated_at=now,
    ).on_conflict_do_update(
        index_elements=[SOURCE_CHECKPOINTS.c.source_name],
        set_={
            "watermark_value": normalized, "batch_id": batch_id,
            "etl_run_id": etl_run_id, "updated_at": now,
        },
        where=SOURCE_CHECKPOINTS.c.watermark_value < normalized,
    ).returning(SOURCE_CHECKPOINTS.c.watermark_value)
    with engine.begin() as conn:
        changed = conn.execute(statement).scalar_one_or_none()
        current = conn.execute(
            select(SOURCE_CHECKPOINTS).where(SOURCE_CHECKPOINTS.c.source_name == name)
        ).mappings().one()
    if current["watermark_value"] > normalized:
        raise ValueError(
            f"Watermark regression for {name}: current={current['watermark_value']}, requested={normalized}"
        )
    return {
        "source_name": name, "watermark": current["watermark_value"],
        "batch_id": current["batch_id"], "etl_run_id": current["etl_run_id"],
        "advanced": changed is not None,
    }


def finish_etl_run(
    engine: Engine,
    run_id: str,
    status: str,
    metrics: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> None:
    if status not in {"success", "failed"}:
        raise ValueError("ETL run status must be success or failed")
    metrics = metrics or {}
    values = {
        "status": status,
        "finished_at": datetime.now(timezone.utc),
        "source_rows": metrics.get("source_rows"),
        "accepted_rows": metrics.get("accepted_rows"),
        "rejected_rows": metrics.get("rejected_rows"),
        "products": metrics.get("products"),
        "replenishment_rows": metrics.get("replenishment_rows"),
        "forecast_rows": metrics.get("forecast_rows"),
        "procurement_rows": metrics.get("procurement_rows"),
        "procurement_value": metrics.get("procurement_value"),
        "procurement_budget_blocked_rows": metrics.get("procurement_budget_blocked_rows"),
        "supplier_terms_rows": metrics.get("supplier_terms_rows"),
        "open_purchase_order_lines": metrics.get("open_purchase_order_lines"),
        "error_message": error_message[:2000] if error_message else None,
        "schema_drift": metrics.get("schema_drift"),
        "reconciliation": metrics.get("reconciliation"),
    }
    with engine.begin() as conn:
        ETL_RUNS.create(conn, checkfirst=True)
        result = conn.execute(
            update(ETL_RUNS).where(ETL_RUNS.c.run_id == run_id).values(**values)
        )
        if result.rowcount != 1:
            raise ValueError(f"Unknown ETL run_id: {run_id}")


def _python_value(value: Any) -> Any:
    if value is None:
        return None
    if not pd.api.types.is_scalar(value):
        return value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    return value


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [
        {key: _python_value(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def _ensure_table(conn, table_name: str, frame: pd.DataFrame) -> Table:
    if not conn.dialect.has_table(conn, table_name):
        raise RuntimeError(
            f"Table {table_name!r} is not migrated. Run 'python -m smartstock.cli migrate' first."
        )
    return Table(table_name, MetaData(), autoload_with=conn)


def _upsert_frame(conn, table_name: str, frame: pd.DataFrame, keys: tuple[str, ...]) -> None:
    if not set(keys).issubset(frame.columns):
        raise ValueError(f"{table_name} is missing upsert key columns: {keys}")
    table = _ensure_table(conn, table_name, frame)
    index_suffix = hashlib.sha1("|".join(keys).encode("utf-8")).hexdigest()[:10]
    index_name = f"uq_{table_name[:40]}_{index_suffix}"
    Index(index_name, *(table.c[key] for key in keys), unique=True).create(conn, checkfirst=True)

    records = _records(frame)
    if not records:
        return
    dialect = conn.dialect.name
    if dialect == "sqlite":
        insert_fn = sqlite_insert
    elif dialect == "postgresql":
        insert_fn = pg_insert
    else:
        raise ValueError(f"Idempotent upsert is not configured for dialect: {dialect}")

    update_columns = [column.name for column in table.columns if column.name not in keys]
    for offset in range(0, len(records), UPSERT_CHUNK_SIZE):
        chunk = records[offset : offset + UPSERT_CHUNK_SIZE]
        statement = insert_fn(table).values(chunk)
        if update_columns:
            statement = statement.on_conflict_do_update(
                index_elements=[table.c[key] for key in keys],
                set_={name: getattr(statement.excluded, name) for name in update_columns},
            )
        else:
            statement = statement.on_conflict_do_nothing(
                index_elements=[table.c[key] for key in keys]
            )
        conn.execute(statement)


def load_frames(engine: Engine, frames: dict[str, pd.DataFrame]) -> None:
    """Load source entities idempotently and rebuild derived tables transactionally."""
    with engine.begin() as conn:
        for table_name, frame in frames.items():
            keys = UPSERT_KEYS.get(table_name)
            if keys:
                _upsert_frame(conn, table_name, frame, keys)
            else:
                table = _ensure_table(conn, table_name, frame)
                unknown = sorted(set(frame.columns) - set(table.columns.keys()))
                if unknown:
                    raise ValueError(f"{table_name} contains columns outside the versioned schema: {unknown}")
                conn.execute(table.delete())
                records = _records(frame)
                if records:
                    for offset in range(0, len(records), UPSERT_CHUNK_SIZE):
                        conn.execute(insert(table), records[offset : offset + UPSERT_CHUNK_SIZE])


def read_table(engine: Engine, table: str) -> pd.DataFrame:
    allowed = {
        "sales", "inventory", "products", "warehouses", "abc_xyz",
        "replenishment", "demand_forecasts", "forecast_evaluation",
        "quality_rejects", "inventory_economics", "inventory_priority", "supplier_terms", "open_purchase_orders", "procurement_plan", "etl_runs", "source_batches", "source_batch_files", "source_checkpoints",
    }
    if table not in allowed:
        raise ValueError("Unknown table")
    with engine.connect() as conn:
        return pd.read_sql(text(f'SELECT * FROM "{table}"'), conn)
