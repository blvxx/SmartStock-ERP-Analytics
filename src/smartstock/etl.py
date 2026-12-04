from __future__ import annotations
from pathlib import Path
import pandas as pd
from .data_quality import validate_sales, validate_references
from .metrics import add_sales_metrics
from .segmentation import build_abc_xyz
from .inventory import build_replenishment
from .storage import get_engine, load_frames

def run_etl(data_dir: Path, database_url: str) -> dict:
    required=["sales.csv","products.csv","warehouses.csv","inventory.csv"]
    missing=[name for name in required if not (data_dir/name).exists()]
    if missing: raise FileNotFoundError(f"Missing input files in {data_dir}: {missing}")
    raw_sales=pd.read_csv(data_dir/"sales.csv")
    products=pd.read_csv(data_dir/"products.csv")
    warehouses=pd.read_csv(data_dir/"warehouses.csv")
    inventory=pd.read_csv(data_dir/"inventory.csv")
    sales,rejects=validate_sales(raw_sales)
    ref_rejects=validate_references(sales,products,warehouses)
    if not ref_rejects.empty:
        rejects=pd.concat([rejects,ref_rejects],ignore_index=True)
        sales=sales.drop(index=ref_rejects.index)
    sales=add_sales_metrics(sales)
    abc_xyz=build_abc_xyz(sales) if not sales.empty else pd.DataFrame(columns=["product_id","abc_xyz"])
    replenishment=build_replenishment(inventory,sales,products)
    engine=get_engine(database_url)
    load_frames(engine,{"sales":sales,"products":products,"warehouses":warehouses,"inventory":inventory,"abc_xyz":abc_xyz,"replenishment":replenishment,"quality_rejects":rejects})
    return {"source_rows":len(raw_sales),"accepted_rows":len(sales),"rejected_rows":len(rejects),"products":len(products),"replenishment_rows":len(replenishment),"database_url":database_url}
