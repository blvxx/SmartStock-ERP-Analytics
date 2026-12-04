from __future__ import annotations

import argparse

from .config import DATA_DIR, DATABASE_URL, DEMO_SEED
from .demo_data import generate_demo_data
from .etl import run_etl
from .storage import upgrade_schema


def main():
    parser = argparse.ArgumentParser(description="SmartStock ERP analytics CLI")
    parser.add_argument("command", choices=["generate", "migrate", "run", "all"])
    args = parser.parse_args()
    if args.command == "migrate":
        upgrade_schema(DATABASE_URL)
        print("Database migrations applied.")
    if args.command in ("generate", "all"):
        frames = generate_demo_data(DATA_DIR, seed=DEMO_SEED)
        print("Generated:", {key: len(frame) for key, frame in frames.items()})
    if args.command in ("run", "all"):
        print(run_etl(DATA_DIR, DATABASE_URL))


if __name__ == "__main__":
    main()
