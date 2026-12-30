"""CLI entrypoint for reproducible synthetic data seeding and validation."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR.parent / ".env")
load_dotenv(BACKEND_DIR / ".env")

from app.core.config import get_settings  # noqa: E402
from app.seeding.config import SeedConfig, SeedProfile  # noqa: E402
from app.seeding.runner import run_seed  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI flags for synthetic seeding."""
    parser = argparse.ArgumentParser(
        description="SupportIQ synthetic commerce and support data seeding CLI."
    )
    parser.add_argument(
        "--profile",
        type=SeedProfile,
        choices=list(SeedProfile),
        default=SeedProfile.STANDARD,
        help="Dataset size profile (small, standard, large).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Reproducible random seed.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and validate in memory without writing to PostgreSQL.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate existing PostgreSQL data quality without inserting.",
    )
    return parser.parse_args(argv)


async def _main_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    config = SeedConfig.from_env(profile=args.profile, seed=args.seed)
    report = await run_seed(
        settings,
        config,
        dry_run=args.dry_run,
        validate_only=args.validate_only,
    )
    payload = {
        "profile": report.profile,
        "seed": report.seed,
        "dry_run": report.dry_run,
        "validate_only": report.validate_only,
        "duration_seconds": report.duration_seconds,
        "passed": report.quality_report.passed,
        "counts": report.quality_report.counts,
        "failures": report.quality_report.failures,
    }
    print(json.dumps(payload, indent=2))
    return 0 if report.quality_report.passed else 1


def main() -> int:
    """Run the seeding CLI."""
    args = parse_args()
    return asyncio.run(_main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
