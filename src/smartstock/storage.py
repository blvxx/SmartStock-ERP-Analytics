from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import (
    Column, DateTime, Index, Integer, JSON, MetaData, String, Table, Text,
    create_engine, insert, text, update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

UPSERT_KEYS: dict[str, tuple[str, ...]] = {
    "sales": ("source_document_id", "source_line_number"),
    "inventory": ("snapshot_date", "product_id", "warehouse_id"),
    "products": ("product_id",),
    "warehouses": ("warehouse_id",),
}
UPSERT_CHUNK_SIZE = 100
AUDIT_METADATA = MetaData()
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
    Column("error_message", Text),
)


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


def upgrade_schema(database_url: str) -> None:
    """Apply versioned operational-schema migrations before ETL starts."""
    from alembic import command
    from alembic.config import Config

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


def start_etl_run(engine: Engine, source_manifest: list[dict[str, Any]]) -> str:
    run_id = str(uuid.uuid4())
    with engine.begin() as conn:
        ETL_RUNS.create(conn, checkfirst=True)
        conn.execute(insert(ETL_RUNS).values(
            run_id=run_id,
            status="running",
            started_at=datetime.now(timezone.utc),
            source_manifest=source_manifest,
        ))
    return run_id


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
        "error_message": error_message[:2000] if error_message else None,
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
        frame.head(0).to_sql(table_name, conn, index=False, if_exists="fail")
    return Table(table_name, MetaData(), autoload_with=conn)


def _upsert_frame(conn, table_name: str, frame: pd.DataFrame, keys: tuple[str, ...]) -> None:
    if not set(keys).issubset(frame.columns):
        raise ValueError(f"{table_name} is missing upsert key columns: {keys}")
    table = _ensure_table(conn, table_name, frame)
    index_name = "uq_" + table_name + "_" + "_".join(keys)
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
                frame.to_sql(
                    table_name,
                    conn,
                    if_exists="replace",
                    index=False,
                    method="multi",
                    chunksize=1000,
                )


def read_table(engine: Engine, table: str) -> pd.DataFrame:
    allowed = {
        "sales", "inventory", "products", "warehouses", "abc_xyz",
        "replenishment", "demand_forecasts", "forecast_evaluation",
        "quality_rejects", "etl_runs",
    }
    if table not in allowed:
        raise ValueError("Unknown table")
    with engine.connect() as conn:
        return pd.read_sql(text(f'SELECT * FROM "{table}"'), conn)
