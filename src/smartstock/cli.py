from __future__ import annotations

import argparse
from pathlib import Path

from .config import DATA_DIR, DATABASE_URL, DEMO_SEED
from .demo_data import generate_demo_data
from .etl import run_etl
from .storage import get_engine, restore_source_batch, upgrade_schema


def main():
    parser = argparse.ArgumentParser(description="SmartStock ERP analytics CLI")
    parser.add_argument("command", choices=["generate", "migrate", "run", "all", "restore"])
    parser.add_argument("--batch-id", help="Source batch ID to restore")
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
    args = parser.parse_args()
    if args.command == "migrate":
        upgrade_schema(DATABASE_URL)
        print("Database migrations applied.")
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
