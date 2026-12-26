"""Operator entry point. Dry-run unless explicitly executing one reviewed run."""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambda" / "collector"))
from snapshot_cleanup import cleanup


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--date", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--retention-days", type=int, default=7)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--review", help="Digest from a matching dry-run")
    args = parser.parse_args(argv)
    day = date.fromisoformat(args.date)
    if day.isoformat() != args.date or day >= datetime.now(timezone.utc).date():
        parser.error("Provide a past date in YYYY-MM-DD format")
    if args.execute and not (args.run_id and args.review):
        parser.error("--execute requires --run-id and --review")
    if args.review and not args.execute:
        parser.error("--review requires --execute")

    expected = os.environ.get("EXPECTED_ACCOUNT_ID", "")
    if not re.fullmatch(r"[0-9]{8}6337", expected):
        parser.error("Set EXPECTED_ACCOUNT_ID from trusted workload configuration")
    session = boto3.Session(profile_name="finops", region_name="ap-southeast-2")
    config = Config(connect_timeout=3, read_timeout=10,
                    retries={"mode": "standard", "total_max_attempts": 3})
    if session.client("sts", config=config).get_caller_identity()["Account"] != expected:
        raise RuntimeError("Unexpected workload account")
    table = session.resource("dynamodb", config=config).Table("finguard-dev-cost-history")
    writer = session.client("dynamodb", config=config) if args.execute else None
    reports = cleanup(table, args.date, args.retention_days, args.run_id,
                      writer=writer, review=args.review)
    print(json.dumps({"dry_run": not args.execute, "date": args.date,
                      "retention_days": args.retention_days, "runs": reports}))


if __name__ == "__main__":
    try:
        main()
    except (ClientError, BotoCoreError, RuntimeError, ValueError) as error:
        sys.exit(f"Cleanup stopped ({type(error).__name__}). Verify inputs and repeat dry-run.")
