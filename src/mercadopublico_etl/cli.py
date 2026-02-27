from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from mercadopublico_etl.runtime.settings_loader import load_settings


def _print_settings(settings: Any) -> None:
    """
    Best-effort pretty print for Settings objects.
    Supports pydantic v2 (model_dump) and generic objects.
    """
    print("\n=== SETTINGS DUMP ===")

    if hasattr(settings, "model_dump"):
        data = settings.model_dump()
        for k, v in data.items():
            print(f"{k}: {v}")
    elif isinstance(settings, dict):
        for k, v in settings.items():
            print(f"{k}: {v}")
    else:
        # Fallback: show public attributes only
        for k in dir(settings):
            if k.startswith("_"):
                continue
            try:
                v = getattr(settings, k)
            except Exception:
                continue
            if callable(v):
                continue
            print(f"{k}: {v}")

    print("=====================\n")


def cmd_settings_dump(_: argparse.Namespace) -> None:
    settings = load_settings()
    _print_settings(settings)


def cmd_doctor(_: argparse.Namespace) -> None:
    print("\nRunning environment checks...\n")

    # Python version check
    print(f"Python version: {sys.version}")

    # Runtime directory check
    runtime_dir = Path("runtime")
    runtime_dir.mkdir(exist_ok=True)
    print(f"Runtime directory: {runtime_dir.resolve()}")

    # Settings load check
    try:
        _ = load_settings()
        print("Settings loaded successfully.")
    except Exception as e:
        print(f"Settings error: {e}")
        sys.exit(1)

    print("\nDoctor check completed.\n")


def cmd_run(args: argparse.Namespace) -> None:
    date: str | None = args.date
    dry_run: bool = args.dry_run

    print("\n=== RUN PIPELINE ===")
    print(f"Date: {date}")
    print(f"Dry run: {dry_run}")
    print("====================\n")

    # For template v0.1.0 we still load settings even in dry-run,
    # because it's part of the "contract" (validate env/config early).
    settings = load_settings()

    # TODO: Integrate with your real pipeline runner.
    # This is intentionally a placeholder for the template.
    if dry_run:
        print("Dry run completed (no data processed).")
        return

    # Placeholder "real run"
    print("Pipeline execution placeholder (integrar lógica real aquí).")
    # Example:
    # run_pipeline(settings=settings, date=date)
    _ = settings  # keep variable used to avoid lint warnings in some setups


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mp-etl",
        description="Mercado Público ETL - Template Oficial v0.1.0",
    )

    subparsers = parser.add_subparsers(dest="command")

    # settings dump
    settings_parser = subparsers.add_parser("settings", help="Settings operations")
    settings_sub = settings_parser.add_subparsers(dest="subcommand")

    settings_dump_parser = settings_sub.add_parser("dump", help="Print loaded settings")
    settings_dump_parser.set_defaults(func=cmd_settings_dump)

    # doctor
    doctor_parser = subparsers.add_parser(
        "doctor", help="Validate environment and configuration"
    )
    doctor_parser.set_defaults(func=cmd_doctor)

    # run
    run_parser = subparsers.add_parser("run", help="Execute ETL pipeline")
    run_parser.add_argument(
        "--date",
        type=str,
        help="Execution date (YYYY-MM-DD)",
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution without processing data",
    )
    run_parser.set_defaults(func=cmd_run)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
