"""Operator-facing ETL run summaries built from the existing audit tables."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine

from .storage import ETL_RUNS, SOURCE_BATCHES, SOURCE_CHECKPOINTS


def _as_utc(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise TypeError("ETL audit timestamps must be datetime values")
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z") if value else None


def _checkpoint_state(
    requested: str | None,
    current: str | None,
    checkpoint_run_id: str | None,
    run_id: str,
) -> str:
    if not requested:
        return "not_requested"
    if not current:
        return "not_created"
    if checkpoint_run_id == run_id:
        return "advanced_by_this_run"
    if current >= requested:
        return "already_at_or_beyond"
    return "not_advanced"


def list_etl_run_summaries(
    engine: Engine,
    *,
    limit: int = 20,
    run_id: str | None = None,
    source_name: str | None = None,
) -> dict[str, Any]:
    """Return bounded ETL history with batch, checkpoint, quality and duration context."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    if run_id is not None and (not isinstance(run_id, str) or not run_id.strip()):
        raise ValueError("run_id must be a non-empty UUID string")
    if source_name is not None and (
        not isinstance(source_name, str) or not source_name.strip()
        or len(source_name.strip()) > 128
    ):
        raise ValueError("source_name must contain 1-128 non-whitespace characters")

    statement = (
        select(
            ETL_RUNS,
            SOURCE_BATCHES.c.delivery_count.label("batch_delivery_count"),
            SOURCE_BATCHES.c.first_seen_at.label("batch_first_seen_at"),
            SOURCE_BATCHES.c.last_seen_at.label("batch_last_seen_at"),
            SOURCE_CHECKPOINTS.c.watermark_value.label("current_checkpoint"),
            SOURCE_CHECKPOINTS.c.etl_run_id.label("checkpoint_run_id"),
            SOURCE_CHECKPOINTS.c.updated_at.label("checkpoint_updated_at"),
        )
        .select_from(
            ETL_RUNS.outerjoin(
                SOURCE_BATCHES,
                ETL_RUNS.c.source_batch_id == SOURCE_BATCHES.c.batch_id,
            ).outerjoin(
                SOURCE_CHECKPOINTS,
                ETL_RUNS.c.source_name == SOURCE_CHECKPOINTS.c.source_name,
            )
        )
        .order_by(ETL_RUNS.c.started_at.desc(), ETL_RUNS.c.run_id.desc())
        .limit(limit)
    )
    if run_id is not None:
        statement = statement.where(ETL_RUNS.c.run_id == run_id.strip())
    if source_name is not None:
        statement = statement.where(ETL_RUNS.c.source_name == source_name.strip())

    now = datetime.now(timezone.utc)
    with engine.connect() as connection:
        rows = connection.execute(statement).mappings().all()

    summaries: list[dict[str, Any]] = []
    for row in rows:
        started = _as_utc(row["started_at"])
        finished = _as_utc(row["finished_at"])
        ended = finished or now
        duration_seconds = (
            max(0.0, (ended - started).total_seconds()) if started is not None else None
        )

        manifest = row["source_manifest"] or []
        files = [
            {
                "file": item.get("file"),
                "status": item.get("status", "unknown"),
                "size_bytes": item.get("size_bytes"),
            }
            for item in manifest
            if isinstance(item, dict)
        ]
        requested_checkpoint = row["source_watermark"]
        checkpoint_status = _checkpoint_state(
            requested_checkpoint,
            row["current_checkpoint"],
            row["checkpoint_run_id"],
            row["run_id"],
        )

        summaries.append({
            "run_id": row["run_id"],
            "status": row["status"],
            "started_at": _iso(started),
            "finished_at": _iso(finished),
            "duration_seconds": round(duration_seconds, 3) if duration_seconds is not None else None,
            "source": {
                "name": row["source_name"],
                "requested_watermark": requested_checkpoint,
                "current_checkpoint": row["current_checkpoint"],
                "checkpoint_status": checkpoint_status,
                "checkpoint_updated_at": _iso(_as_utc(row["checkpoint_updated_at"])),
            },
            "batch": {
                "batch_id": row["source_batch_id"],
                "duplicate_delivery": bool(row["duplicate_delivery"]),
                "delivery_count": row["batch_delivery_count"],
                "first_seen_at": _iso(_as_utc(row["batch_first_seen_at"])),
                "last_seen_at": _iso(_as_utc(row["batch_last_seen_at"])),
                "files": files,
            },
            "quality": {
                # source_rows / accepted_rows refer to sales rows; rejected_rows
                # is the aggregate across sales, products, warehouses and inventory.
                "sales_source_rows": row["source_rows"],
                "sales_accepted_rows": row["accepted_rows"],
                "all_entity_rejected_rows": row["rejected_rows"],
            },
            "schema_drift": row["schema_drift"],
            "reconciliation": row["reconciliation"],
            "output_counts": {
                "products": row["products"],
                "replenishment_rows": row["replenishment_rows"],
                "forecast_rows": row["forecast_rows"],
                "procurement_rows": row["procurement_rows"],
                "procurement_budget_blocked_rows": row["procurement_budget_blocked_rows"],
                "supplier_terms_rows": row["supplier_terms_rows"],
                "open_purchase_order_lines": row["open_purchase_order_lines"],
            },
            "procurement_value": row["procurement_value"],
            "error_message": row["error_message"],
        })

    return {
        "returned": len(summaries),
        "limit": limit,
        "filters": {
            "run_id": run_id.strip() if run_id is not None else None,
            "source": source_name.strip() if source_name is not None else None,
        },
        "runs": summaries,
    }
