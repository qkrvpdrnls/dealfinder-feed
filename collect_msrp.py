#!/usr/bin/env python3
"""Refresh the reference MSRP catalog annually and link exact trim matches."""
import argparse
import json
import re
from collections import defaultdict
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

import collect_mazda_hyundai_kia as collectors
from lease_prices import apply_lease_price

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "trims.json"
OFFERS = ROOT / "offers.json"
REPORT = ROOT / "msrp-collection-report.json"
AUTO = {"Mazda", "Hyundai", "Kia", "Toyota"}


def read(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", (value or "").casefold())


def trim_key(value):
    # Some cards include the drivetrain at the end of the trim name.
    value = re.sub(r"\s+(AWD|FWD|RWD|4WD|2WD)\s*$", "", value or "", flags=re.I)
    return norm(value)


def drive(value):
    match = re.search(r"\b(AWD|FWD|RWD|4WD|2WD)\b", value or "", re.I)
    return match.group(1).upper() if match else ""


def record_from_offer(row, amount, label):
    trim = row.get("trim")
    if not trim or norm(trim) in {"all", "alltrims"} or not row.get("modelYear") or not amount or amount < 1000:
        return None
    return {
        "brand": row["brand"], "model": row["model"], "modelYear": row["modelYear"],
        "trim": trim, "variant": row.get("drivetrain") or drive(trim) or None,
        "baseMsrpUsd": amount, "msrpLabel": label, "rangeNote": None,
        "namedInOffer": True, "snapshotDate": date.today().isoformat(),
        "source": row.get("sourceUrl"),
        "reviewFlag": "Reference price from an official offer. Destination and options may differ.",
        "highlights": None,
    }


class ToyotaPrices(HTMLParser):
    """Read the trim name and its base MSRP from Toyota's vehicle cards."""
    def __init__(self):
        super().__init__()
        self.prices = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag != "div" or "data-model-grade" not in a or "data-modal-content-json" not in a:
            return
        try:
            detail = json.loads(a["data-modal-content-json"])["0"]
            if "Base MSRP" not in " ".join(detail["specsDescription"]):
                return
            amount = collectors.number(detail["specsLabel"][0])
            if amount and amount >= 1000:
                self.prices.append((a["data-model-grade"], amount))
        except (KeyError, ValueError, TypeError):
            return


def collect_toyota():
    offers = [r for r in read(OFFERS, []) if r["brand"] == "Toyota" and r.get("trim") and r.get("modelYear")]
    groups = defaultdict(list)
    for offer in offers:
        groups[(offer["model"], offer["modelYear"])].append(offer)
    result = []
    for (model, year), group in groups.items():
        base = model.replace(" i-FORCE MAX", "").removeprefix("Toyota ")
        slug = norm(base)
        url = f"https://www.toyota.com/{slug}/{year}/"
        try:
            req = Request(url, headers={"User-Agent": "DealFinderOfferMonitor/1.0"})
            with urlopen(req, timeout=30) as response:
                page = response.read(12_000_000).decode("utf-8", "replace")
                if f"data-year=\"{year}\"" not in page:
                    raise ValueError("model year not found")
            parser = ToyotaPrices()
            parser.feed(page)
            for offer in group:
                matches = {price for grade, price in parser.prices if trim_key(grade) == trim_key(offer["trim"])}
                if len(matches) == 1:
                    row = record_from_offer({**offer, "sourceUrl": url}, matches.pop(), "Trim base MSRP")
                    if row:
                        row["variant"] = None
                        result.append(row)
        except (OSError, ValueError) as exc:
            print(f"Toyota {model} {year}: {exc}")
    return result


def collect_brand(brand):
    if brand == "Toyota":
        return collect_toyota()
    if brand == "Hyundai":
        rows = collectors.parse_hyundai("94103", collect_msrp=True)
    elif brand == "Mazda":
        rows = collectors.parse_mazda("94103", collect_msrp=True)
    else:
        collectors.KIA_MSRP_CACHE.clear()
        rows = collectors.parse_kia("94103", collect_msrp=True)
    candidates = []
    for row in rows:
        amount = row.get("msrpUsd") if brand != "Mazda" else None
        label = "Advertised example MSRP"
        if brand == "Mazda":
            match = re.search(r"MSRP of\s*\$([\d,]+(?:\.\d{2})?)", row.get("notes") or "", re.I)
            if match:
                amount = collectors.number(match.group(1))
                label = "Advertised example MSRP before destination"
        candidate = record_from_offer(row, amount, label)
        if candidate:
            candidates.append(candidate)
    # Different prices for the same displayed configuration are ambiguous.
    groups = defaultdict(list)
    for row in candidates:
        key = (norm(row["model"]), row["modelYear"], trim_key(row["trim"]), row["variant"] or "")
        groups[key].append(row)
    return [group[0] for group in groups.values()
            if len({r["baseMsrpUsd"] for r in group}) == 1]


def seed_kia_from_checked_details():
    """Import only prices actually present in previously captured Kia details."""
    catalog = read(CATALOG, [])
    if any(row["brand"] == "Kia" for row in catalog):
        return
    candidates = []
    for offer in read(OFFERS, []):
        if offer.get("brand") != "Kia":
            continue
        match = re.search(r"Offer shown based on .{0,180}?\$([\d,]+(?:\.\d{2})?)\s+MSRP\b",
                          offer.get("notes") or "", re.I)
        if not match:
            continue
        row = record_from_offer(offer, collectors.number(match.group(1)), "Advertised example MSRP")
        if row:
            row["snapshotDate"] = offer["snapshotDate"]
            candidates.append(row)
    groups = defaultdict(list)
    for row in candidates:
        groups[(norm(row["model"]), row["modelYear"], trim_key(row["trim"]), row["variant"])].append(row)
    rows = [group[0] for group in groups.values()
            if len({r["baseMsrpUsd"] for r in group}) == 1]
    if rows:
        write(CATALOG, catalog + rows)
        report = read(REPORT, {})
        report["Kia"] = {"status": "updated", "checkedOn": max(r["snapshotDate"] for r in rows),
                         "count": len(rows), "source": "Previously checked official offer details"}
        write(REPORT, report)


def refresh(only=None, force=False):
    catalog = read(CATALOG, [])
    report = read(REPORT, {})
    for brand in sorted(AUTO):
        if only and brand not in only:
            continue
        previous = report.get(brand, {})
        if not force and previous.get("checkedOn", "")[:4] == str(date.today().year) and previous.get("status") == "updated":
            continue
        try:
            rows = collect_brand(brand)
            if len(rows) < 3:
                raise ValueError(f"only {len(rows)} usable configurations")
            if brand == "Toyota":
                # Keep previously reviewed trims when a model page is unavailable.
                keys = {(norm(r["model"]), r["modelYear"], trim_key(r["trim"])) for r in rows}
                catalog = [r for r in catalog if r["brand"] != brand or
                           (norm(r["model"]), r.get("modelYear"), trim_key(r["trim"])) not in keys] + rows
            else:
                catalog = [r for r in catalog if r["brand"] != brand] + rows
            report[brand] = {"status": "updated", "checkedOn": date.today().isoformat(), "count": len(rows)}
        except Exception as exc:
            report[brand] = {**previous, "status": "preserved", "lastAttempt": date.today().isoformat(), "error": str(exc)[:300]}
            print(f"{brand}: preserved previous catalog: {exc}")
    for brand in ("Honda",):
        dates = [r.get("snapshotDate") for r in catalog if r["brand"] == brand and r.get("snapshotDate")]
        report.setdefault(brand, {"status": "manual review", "checkedOn": max(dates) if dates else None})
    write(CATALOG, catalog)
    write(REPORT, report)


def link(offers, catalog):
    index = defaultdict(list)
    for row in catalog:
        key = (norm(row["brand"]), norm(row["model"]), row.get("modelYear"), trim_key(row.get("trim")))
        index[key].append(row)
    count = 0
    for offer in offers:
        if offer.get("offerType") == "lease" and not offer.get("leasePriceUsd"):
            apply_lease_price(offer, offer.get("notes"))
            if (not offer.get("leasePriceUsd") and offer.get("brand") == "Honda"
                    and offer.get("msrpUsd") and "MSRP includes" in (offer.get("notes") or "")):
                offer.update(leasePriceUsd=offer["msrpUsd"], leasePriceLabel="Lease MSRP",
                             leasePriceNote="Includes destination" if "includes destination" in offer["notes"].lower() else None)
        # These brands use the annual catalog. Earlier Kia snapshots also
        # reused one card's MSRP across other cards.
        if offer.get("brand") in {"Kia", "Hyundai"}:
            offer["msrpUsd"] = None
        for field in ("linkedMsrpUsd", "linkedMsrpLabel", "linkedMsrpSource", "linkedMsrpCheckedOn"):
            offer[field] = None
        # An offer may omit its trim or year. Never infer a price from the model alone.
        if not offer.get("trim") or norm(offer["trim"]) in {"all", "alltrims"} or not offer.get("modelYear"):
            continue
        key = (norm(offer["brand"]), norm(offer["model"]), offer["modelYear"], trim_key(offer["trim"]))
        matches = index.get(key, [])
        offered_drive = drive(offer.get("drivetrain")) or drive(offer.get("trim"))
        if offered_drive:
            matches = [r for r in matches if not drive(r.get("variant")) or drive(r.get("variant")) == offered_drive]
        else:
            variants = {drive(r.get("variant")) for r in matches if drive(r.get("variant"))}
            if len(variants) > 1:
                continue
        prices = {r.get("baseMsrpUsd") for r in matches if r.get("baseMsrpUsd")}
        if len(prices) != 1:
            continue
        row = next(r for r in matches if r.get("baseMsrpUsd"))
        offer.update(linkedMsrpUsd=row["baseMsrpUsd"],
                     linkedMsrpLabel=row.get("msrpLabel") or "Starting MSRP",
                     linkedMsrpSource=row.get("source"),
                     linkedMsrpCheckedOn=row.get("snapshotDate"))
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annual", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--brand", action="append", choices=sorted(AUTO))
    parser.add_argument("--seed-kia", action="store_true")
    args = parser.parse_args()
    if args.seed_kia:
        seed_kia_from_checked_details()
    if args.annual or args.force:
        refresh(set(args.brand) if args.brand else None, args.force)
    offers = read(OFFERS, [])
    count = link(offers, read(CATALOG, []))
    write(OFFERS, offers)
    print(f"Linked reference MSRP to {count} of {len(offers)} offers.")


if __name__ == "__main__":
    main()
