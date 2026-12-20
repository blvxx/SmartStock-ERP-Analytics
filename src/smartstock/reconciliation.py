"""Row-count reconciliation for the required source entities."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

CORE_ENTITIES = ("sales", "products", "warehouses", "inventory")


def _non_negative_count(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a non-negative integer")
    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a non-negative integer") from exc
    if count != value or count < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return count


def build_row_reconciliation(
    *,
    source_rows: Mapping[str, int],
    accepted_rows: Mapping[str, int],
    validation_rejected_rows: Mapping[str, int],
    reference_rejected_rows: Mapping[str, int] | None = None,
    optional_inputs: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build a privacy-safe count balance for all required source entities.

    Validation and reference rejections are separate stages. The accepted count
    is the number of rows remaining after both stages. Optional procurement
    inputs are reported separately because the pipeline fails their validation
    as a whole; it does not persist row-level reject counts for those files.
    """
    reference_rejected_rows = reference_rejected_rows or {}
    entities: dict[str, dict[str, Any]] = {}

    for entity in CORE_ENTITIES:
        if entity not in source_rows or entity not in accepted_rows or entity not in validation_rejected_rows:
            raise ValueError(f"Missing reconciliation counts for {entity}")

        source = _non_negative_count(source_rows[entity], f"{entity}.source_rows")
        accepted = _non_negative_count(accepted_rows[entity], f"{entity}.accepted_rows")
        validation_rejected = _non_negative_count(
            validation_rejected_rows[entity],
            f"{entity}.validation_rejected_rows",
        )
        reference_rejected = _non_negative_count(
            reference_rejected_rows.get(entity, 0),
            f"{entity}.reference_rejected_rows",
        )
        rejected = validation_rejected + reference_rejected
        unaccounted = source - accepted - rejected
        entities[entity] = {
            "source_rows": source,
            "accepted_rows": accepted,
            "validation_rejected_rows": validation_rejected,
            "reference_rejected_rows": reference_rejected,
            "rejected_rows": rejected,
            "unaccounted_rows": unaccounted,
            "balanced": unaccounted == 0,
        }

    totals = {
        key: sum(row[key] for row in entities.values())
        for key in (
            "source_rows",
            "accepted_rows",
            "validation_rejected_rows",
            "reference_rejected_rows",
            "rejected_rows",
            "unaccounted_rows",
        )
    }
    totals["balanced"] = all(row["balanced"] for row in entities.values()) and (
        totals["source_rows"] == totals["accepted_rows"] + totals["rejected_rows"]
    )

    optional: dict[str, dict[str, Any]] = {}
    for filename, value in (optional_inputs or {}).items():
        if isinstance(value, Mapping):
            required_counts = {
                "source_rows", "accepted_rows", "validation_rejected_rows", "rejected_by_reason"
            }
            missing = required_counts - set(value)
            if missing:
                raise ValueError(f"Missing optional input counts for {filename}: {sorted(missing)}")
            source = _non_negative_count(value["source_rows"], f"{filename}.source_rows")
            accepted = _non_negative_count(value["accepted_rows"], f"{filename}.accepted_rows")
            validation_rejected = _non_negative_count(
                value["validation_rejected_rows"], f"{filename}.validation_rejected_rows"
            )
            rejected_by_reason = value["rejected_by_reason"]
            if not isinstance(rejected_by_reason, Mapping):
                raise ValueError(f"{filename}.rejected_by_reason must be a mapping")
            reason_counts = {
                str(reason): _non_negative_count(count, f"{filename}.{reason}")
                for reason, count in sorted(rejected_by_reason.items())
            }
            if any(not reason.strip() for reason in reason_counts):
                raise ValueError(f"{filename}.rejected_by_reason keys must be non-empty")
            unaccounted = source - accepted - validation_rejected
            optional[filename] = {
                "rows_read": source,
                "source_rows": source,
                "accepted_rows": accepted,
                "validation_rejected_rows": validation_rejected,
                "rejected_rows": validation_rejected,
                "rejected_by_reason": reason_counts,
                "unaccounted_rows": unaccounted,
                "balanced": unaccounted == 0,
                "included_in_core_totals": False,
                "row_level_reject_counts_available": True,
                "validation_note": (
                    "Row rejection counts are grouped by reason code. Source cell values "
                    "remain in the immutable batch archive and are not copied into this snapshot."
                ),
            }
        else:
            optional[filename] = {
                "rows_read": _non_negative_count(value, f"{filename}.rows_read"),
                "included_in_core_totals": False,
                "row_level_reject_counts_available": False,
                "validation_note": (
                    "Legacy reconciliation snapshot: optional row-level rejection counts "
                    "were not captured."
                ),
            }

    return {
        "version": 2,
        "scope": "required_core_source_entities",
        "entities": entities,
        "summary": totals,
        "optional_inputs": optional,
    }
