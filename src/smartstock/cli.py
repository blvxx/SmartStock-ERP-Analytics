from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import DATA_DIR, DATABASE_URL, DEMO_SEED
from .database_backup import backup_database, restore_database
from .demo_data import generate_demo_data
from .etl import run_etl
from .operations import list_etl_run_summaries
from .storage import get_engine, restore_source_batch, upgrade_schema


def main():
    parser = argparse.ArgumentParser(description="SmartStock ERP analytics CLI")
    parser.add_argument(
        "command",
        choices=[
            "generate", "migrate", "run", "all", "restore", "history",
            "db-backup", "db-restore",
        ],
    )
    parser.add_argument("--batch-id", help="Source batch ID to restore")
    parser.add_argument("--output", type=Path, help="New destination file for a database backup")
    parser.add_argument("--backup", type=Path, help="Verified database backup file to restore")
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Explicitly allow replacing an existing SQLite or PostgreSQL database during restore",
    )
    parser.add_argument(
        "--source-name", default="1c_export",
        help="Stable source identifier for watermark checkpointing (default: 1c_export)",
    )
    parser.add_argument(
        "--watermark",
        help="ISO-8601 source cursor covered by this extract, including timezone (e.g. 2026-12-04T20:00:00Z)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DATA_DIR.parent / "restored_batches",
        help="Directory for restored source packages",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum ETL history rows to show (1-100)",
    )
    parser.add_argument("--run-id", help="Show one exact ETL run by UUID")
    parser.add_argument("--source", help="Filter ETL history by source name")
    args = parser.parse_args()
    if args.command == "db-backup":
        if not args.output:
            parser.error("db-backup requires --output")
        try:
            result = backup_database(DATABASE_URL, args.output)
        except (OSError, RuntimeError, ValueError) as exc:
            parser.error(str(exc))
        print(
            f"Verified {result['dialect']} backup: {result['path']} "
            f"({result['size_bytes']} bytes)"
        )
    if args.command == "db-restore":
        if not args.backup:
            parser.error("db-restore requires --backup")
        try:
            result = restore_database(
                DATABASE_URL, args.backup, replace_existing=args.replace_existing
            )
        except (OSError, RuntimeError, ValueError) as exc:
            parser.error(str(exc))
        print(f"Restored {result['dialect']} database from {args.backup}")
    if args.command == "migrate":
        upgrade_schema(DATABASE_URL)
        print("Database migrations applied.")
    if args.command == "history":
        upgrade_schema(DATABASE_URL)
        engine = get_engine(DATABASE_URL)
        try:
            try:
                summary = list_etl_run_summaries(
                    engine,
                    limit=args.limit,
                    run_id=args.run_id,
                    source_name=args.source,
                )
            except ValueError as exc:
                parser.error(str(exc))
            print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        finally:
            engine.dispose()
    if args.command == "restore":
        if not args.batch_id:
            parser.error("restore requires --batch-id")
        engine = get_engine(DATABASE_URL)
        try:
            target = args.output_dir / args.batch_id
            restored = restore_source_batch(engine, args.batch_id, target)
            print(f"Restored {len(restored)} files to {target}")
            for item in restored:
                print(f"{item['file']}: {item['size_bytes']} bytes sha256={item['sha256']}")
        finally:
            engine.dispose()
    if args.command in ("generate", "all"):
        frames = generate_demo_data(DATA_DIR, seed=DEMO_SEED)
        print("Generated:", {key: len(frame) for key, frame in frames.items()})
    if args.command in ("run", "all"):
        print(run_etl(
            DATA_DIR, DATABASE_URL,
            source_name=args.source_name if args.watermark else None,
            watermark=args.watermark,
        ))


if __name__ == "__main__":
    main()
