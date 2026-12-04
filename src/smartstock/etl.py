from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from .data_quality import validate_sales, validate_references
from .forecasting import run_forecasting
from .inventory import build_replenishment
from .metrics import add_sales_metrics
from .segmentation import build_abc_xyz
from .storage import finish_etl_run, get_engine, load_frames, start_etl_run


def _source_manifest(data_dir: Path, filenames: list[str]) -> list[dict]:
    manifest = []
    for filename in filenames:
        path = data_dir / filename
        if not path.exists():
            manifest.append({"file": filename, "status": "missing"})
            continue
        manifest.append({
            "file": filename,
            "status": "present",
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    return manifest


def run_etl(data_dir: Path, database_url: str) -> dict:
    required = ["sales.csv", "products.csv", "warehouses.csv", "inventory.csv"]
    engine = get_engine(database_url)
    run_id = start_etl_run(engine, _source_manifest(data_dir, required))
    try:
        missing = [name for name in required if not (data_dir / name).exists()]
        if missing:
            raise FileNotFoundError(f"Missing input files in {data_dir}: {missing}")

        raw_sales = pd.read_csv(data_dir / "sales.csv")
        products = pd.read_csv(data_dir / "products.csv")
        warehouses = pd.read_csv(data_dir / "warehouses.csv")
        inventory = pd.read_csv(data_dir / "inventory.csv")

        sales, rejects = validate_sales(raw_sales)
        ref_rejects = validate_references(sales, products, warehouses)
        if not ref_rejects.empty:
            rejects = pd.concat([rejects, ref_rejects], ignore_index=True)
            sales = sales.drop(index=ref_rejects.index)

        sales = add_sales_metrics(sales)
        abc_xyz = build_abc_xyz(sales) if not sales.empty else pd.DataFrame(columns=["product_id", "abc_xyz"])
        replenishment = build_replenishment(inventory, sales, products)
        forecasts, forecast_evaluation = run_forecasting(sales)

        load_frames(engine, {
            "sales": sales,
            "products": products,
            "warehouses": warehouses,
            "inventory": inventory,
            "abc_xyz": abc_xyz,
            "replenishment": replenishment,
            "demand_forecasts": forecasts,
            "forecast_evaluation": forecast_evaluation,
            "quality_rejects": rejects,
        })
        metrics = {
            "source_rows": len(raw_sales),
            "accepted_rows": len(sales),
            "rejected_rows": len(rejects),
            "products": len(products),
            "replenishment_rows": len(replenishment),
            "forecast_rows": len(forecasts),
            "forecasted_products": int(forecasts["product_id"].nunique()) if not forecasts.empty else 0,
            "database_dialect": engine.dialect.name,
            "run_id": run_id,
        }
        finish_etl_run(engine, run_id, "success", metrics=metrics)
        return metrics
    except Exception as exc:
        finish_etl_run(engine, run_id, "failed", error_message=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        engine.dispose()
