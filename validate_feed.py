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
    root = Path(__file__).resolve().parent
    offers = load_array(
        root / "offers.json",
        {"snapshotDate", "brand", "region", "model", "offerType", "verifiedZips", "sourceUrl"},
    )
    trims = load_array(
        root / "trims.json",
        {"brand", "model", "trim", "snapshotDate"},
    )
    try:
        coverage = json.loads((root / "zip-coverage.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read zip-coverage.json: {exc}")
    if not isinstance(coverage, dict) or not isinstance(coverage.get("zipToCounties"), dict) or not coverage["zipToCounties"]:
        fail("zip-coverage.json must contain a non-empty zipToCounties object")
    coverage_zips = set(coverage["zipToCounties"])
    if any(not isinstance(zip_code, str) or len(zip_code) != 5 or not zip_code.isdigit() for zip_code in coverage_zips):
        fail("zip-coverage.json contains an invalid five-digit ZIP")
    region_id = coverage.get("regionId")
    if not isinstance(region_id, str) or not region_id:
        fail("zip-coverage.json must contain a regionId")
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
        if offer["brand"] in {"Honda", "Toyota"} and offer["offerType"] != "certified_used":
            if offer.get("coverageRegionId") != region_id:
                fail(f"offers[{index}] is missing the shared ZIP coverage region")
            if not coverage_zips.intersection(zips):
                fail(f"offers[{index}] has no source-checked ZIP in the coverage region")
    for index, trim in enumerate(trims):
        valid_date(trim["snapshotDate"], "trims", index)
        if not all(isinstance(trim[key], str) and trim[key].strip() for key in ("brand", "model", "trim")):
            fail(f"trims[{index}] has an empty brand, model, or trim")
    print(f"Validated {len(offers)} offers, {len(trims)} trims, and {len(coverage_zips)} supported ZIP codes.")


if __name__ == "__main__":
    main()
