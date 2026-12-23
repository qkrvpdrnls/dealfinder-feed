#!/usr/bin/env python3
"""Mark Honda and Toyota offers as serving the shared Bay Area ZIP region."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
COVERAGE_PATH = ROOT / "zip-coverage.json"
DEFAULT_OFFERS_PATH = ROOT / "offers.json"
REPRESENTATIVE_ZIPS = {"94103", "94063", "95112", "94601", "94520", "94901", "94559", "94590", "95401"}


def main() -> int:
    offers_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_OFFERS_PATH
    coverage = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
    offers = json.loads(offers_path.read_text(encoding="utf-8"))
    region_id = coverage.get("regionId")
    zip_to_counties = coverage.get("zipToCounties")
    if not isinstance(region_id, str) or not region_id or not isinstance(zip_to_counties, dict) or not zip_to_counties:
        raise ValueError("zip-coverage.json has no usable region mapping")

    changed = 0
    for offer in offers:
        brand = offer.get("brand")
        verified = set(offer.get("verifiedZips") or [])
        if brand in {"Honda", "Toyota"} and offer.get("offerType") != "certified_used":
            if not (verified & set(zip_to_counties)):
                raise ValueError(f"{brand} offer has no source-checked ZIP in {region_id}")
            if offer.get("coverageRegionId") != region_id:
                offer["coverageRegionId"] = region_id
                changed += 1
        elif brand in {"Hyundai", "Kia"} and offer.get("offerType") != "certified_used":
            # Extend coverage only for rows proven identical in all nine county
            # representative ZIPs. ZIP-specific rows remain limited to their
            # verifiedZips, as with Mazda.
            if REPRESENTATIVE_ZIPS.issubset(verified) and set(verified).issubset(set(zip_to_counties)):
                if offer.get("coverageRegionId") != region_id:
                    offer["coverageRegionId"] = region_id
                    changed += 1

    offers_path.write_text(json.dumps(offers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Applied {region_id} coverage to {changed} offers (Honda/Toyota and nine-ZIP-identical Hyundai/Kia rows) across {len(zip_to_counties)} ZIP codes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
