#!/usr/bin/env python3
"""Prepare one human-reviewed row in a private staging directory."""
import argparse
import json
import os
import shlex
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from publish_reviewed import ROOT, day, fingerprint, read, require, validate_row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=["offers", "trims"], required=True)
    parser.add_argument("--input", type=Path, required=True, help="Private JSON array of candidates")
    parser.add_argument("--index", type=int, required=True, help="One-based row number")
    parser.add_argument("--output-dir", type=Path, required=True, help="New or empty private staging directory")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    require(output != ROOT and ROOT not in output.parents, "Stage outside the public feed directory")
    require(not output.exists() or not any(output.iterdir()), "Use an empty staging directory")
    rows = json.loads(args.input.read_text(encoding="utf-8"))
    require(isinstance(rows, list) and 1 <= args.index <= len(rows), "Invalid row number")
    today = datetime.now(timezone.utc).date()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "review.json"
        path.write_text(json.dumps(rows[args.index - 1], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        subprocess.run([*shlex.split(os.environ.get("EDITOR", "vi")), str(path)], check=True)
        row = json.loads(path.read_text(encoding="utf-8"))
    validate_row(args.kind, row, read("zip-coverage.json"), today)
    print("Confirm only after checking the official source, required disclosures and publication rights.")
    require(input("Authorized for public commercial app display and redistribution? Type YES: ") == "YES", "Permission not confirmed")
    require(input("Terms, dates, fees and eligibility reviewed? Type YES: ") == "YES", "Terms not confirmed")
    regional = False
    if args.kind == "offers" and row.get("coverageRegionId"):
        regional = input("Entire regional ZIP scope verified? Type YES: ") == "YES"
        require(regional, "Regional scope not confirmed")
    reference = input("Nonconfidential permission reference: ").strip()
    require(bool(reference), "Permission reference required")
    review_until = input("Review valid through (YYYY-MM-DD): ").strip()
    rights_until = input("Rights valid through (YYYY-MM-DD): ").strip()
    require(day(review_until) >= today and day(rights_until) >= today, "Validity must not be in the past")
    require(day(row["snapshotDate"]) <= today, "Invalid snapshot date")
    approval = {
        "authorizedForPublicApp": True, "termsReviewed": True,
        "rightsReference": reference, "reviewedOn": today.isoformat(),
        "reviewValidUntil": review_until, "rightsValidUntil": rights_until
    }
    if regional:
        approval["regionalCoverageReviewed"] = True
    existing = read(f"reviewed-{args.kind}.json")
    approvals = read("publication-approvals.json")
    digest = fingerprint(args.kind, row)
    if not any(fingerprint(args.kind, item) == digest for item in existing):
        existing.append(row)
    approvals[args.kind][digest] = approval
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    files = {f"reviewed-{args.kind}.json": existing, "publication-approvals.json": approvals}
    for name, data in files.items():
        target = output / name
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        target.chmod(0o600)
    print(f"Prepared {len(files)} files in {output}. Review before copying to the public repository.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Staging blocked: {exc}") from exc
