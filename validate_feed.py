#!/usr/bin/env python3
"""Fail closed when a DealFinder snapshot is malformed or incomplete."""

import json
import sys
from datetime import date
from pathlib import Path


def fail(message: str) -> None:
    print(f"Feed validation failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_array(path: Path, required: set[str]) -> list[dict]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read {path}: {exc}")
    if not isinstance(value, list) or not value:
        fail(f"{path} must contain a non-empty JSON array")
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            fail(f"{path}[{index}] must be an object")
        missing = required - row.keys()
        if missing:
            fail(f"{path}[{index}] missing keys: {', '.join(sorted(missing))}")
    return value


def valid_date(value: object, label: str, index: int) -> None:
    if not isinstance(value, str):
        fail(f"{label}[{index}] must be a YYYY-MM-DD string")
    try:
        date.fromisoformat(value)
    except ValueError:
        fail(f"{label}[{index}] has invalid date {value!r}")


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    offers = load_array(
        root / "data/offers.json",
        {"snapshotDate", "brand", "region", "model", "offerType", "verifiedZips", "sourceUrl"},
    )
    trims = load_array(
        root / "data/trims.json",
        {"brand", "model", "trim", "snapshotDate"},
    )
    for index, offer in enumerate(offers):
        valid_date(offer["snapshotDate"], "offers", index)
        if not all(isinstance(offer[key], str) and offer[key].strip() for key in ("brand", "region", "model")):
            fail(f"offers[{index}] has an empty brand, region, or model")
        if offer["offerType"] not in {"lease", "finance", "cash", "certified_used"}:
            fail(f"offers[{index}] has unsupported offerType {offer['offerType']!r}")
        zips = offer["verifiedZips"]
        if not isinstance(zips, list) or not zips or any(not isinstance(zip_code, str) or len(zip_code) != 5 or not zip_code.isdigit() for zip_code in zips):
            fail(f"offers[{index}] must have at least one five-digit verified ZIP")
        source_url = offer["sourceUrl"]
        if source_url is not None and source_url and (not isinstance(source_url, str) or not source_url.startswith("https://")):
            fail(f"offers[{index}] sourceUrl must be HTTPS when present")
    for index, trim in enumerate(trims):
        valid_date(trim["snapshotDate"], "trims", index)
        if not all(isinstance(trim[key], str) and trim[key].strip() for key in ("brand", "model", "trim")):
            fail(f"trims[{index}] has an empty brand, model, or trim")
    print(f"Validated {len(offers)} offers and {len(trims)} trims.")


if __name__ == "__main__":
    main()
