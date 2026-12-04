from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import Index, MetaData, Table, create_engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

# Mutable source entities use stable business keys. Derived marts are rebuilt
# atomically because they are deterministic projections of the accepted source.
UPSERT_KEYS: dict[str, tuple[str, ...]] = {
    "sales": ("source_document_id", "source_line_number"),
    "inventory": ("snapshot_date", "product_id", "warehouse_id"),
    "products": ("product_id",),
    "warehouses": ("warehouse_id",),
}
UPSERT_CHUNK_SIZE = 200


def get_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url, future=True, pool_pre_ping=True)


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
        # Create an empty table with pandas' inferred column types. Indexes are
        # applied immediately after reflection, inside the caller's transaction.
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
        "quality_rejects",
    }
    if table not in allowed:
        raise ValueError("Unknown table")
    with engine.connect() as conn:
        return pd.read_sql(text(f'SELECT * FROM "{table}"'), conn)
