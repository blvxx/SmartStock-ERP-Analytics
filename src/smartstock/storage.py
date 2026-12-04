from __future__ import annotations
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

def get_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url, future=True)

def load_frames(engine: Engine, frames: dict[str, pd.DataFrame]) -> None:
    with engine.begin() as conn:
        for table, frame in frames.items():
            frame.to_sql(table, conn, if_exists="replace", index=False, method="multi", chunksize=1000)

def read_table(engine: Engine, table: str) -> pd.DataFrame:
    allowed = {"sales", "inventory", "products", "warehouses", "abc_xyz", "quality_rejects"}
    if table not in allowed:
        raise ValueError("Unknown table")
    with engine.connect() as conn:
        return pd.read_sql(text(f'SELECT * FROM "{table}"'), conn)
