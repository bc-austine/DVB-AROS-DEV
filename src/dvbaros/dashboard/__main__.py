"""CLI entry point: ``python -m dvbaros.dashboard status``."""

from __future__ import annotations

import argparse
import sys

from dvbaros.dashboard.status import open_existing_database, render_status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dvbaros.dashboard")
    subparsers = parser.add_subparsers(dest="command", required=True)
    status_parser = subparsers.add_parser("status", help="show local MVP status")
    status_parser.add_argument(
        "--database",
        default="./data/dvbaros.db",
        help="path to an existing SQLite database",
    )
    status_parser.add_argument(
        "--task-id", default=None, help="focus evidence and checkpoints on one task"
    )
    args = parser.parse_args(argv)

    try:
        database = open_existing_database(args.database)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        print(render_status(database, task_id=args.task_id))
    finally:
        database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
