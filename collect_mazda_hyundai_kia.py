#!/usr/bin/env python3
"""Collect Mazda, Hyundai, and Kia offers from their public official pages.

Each brand is committed independently and only when all representative ZIPs
produce a recognized, non-empty result. The script deliberately does not infer
county-wide ZIP coverage from these representative checks.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import date, datetime, timezone
from html import unescape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lease_prices import apply_lease_price

ROOT = Path(__file__).resolve().parent
OFFERS_PATH = ROOT / "offers.json"
REPORT_PATH = ROOT / "additional-collection-report.json"
ZIPS = ("94103", "94063", "95112", "94601", "94520", "94901", "94559", "94590", "95401")
UA = "DealFinderOfferMonitor/1.0 (+https://github.com/qkrvpdrnls/dealfinder-feed)"
MAZDA_CODES = ("26CX5", "27CX5", "26C30", "27C30", "26C50", "27C50", "26C70", "27C70", "26C90", "27C90", "26C9P", "27C9P", "26M3S", "27M3S", "26M3H", "27M3H", "26MX5", "27MX5", "26MXR", "27MXR")
BRAND_REGION = {"Mazda": "Mazda official ZIP-specific offers", "Hyundai": "Hyundai official ZIP-specific offers", "Kia": "Kia official ZIP-specific offers"}
KIA_MSRP_CACHE: dict[str, float | None] = {}


def fetch_json(url: str) -> object:
    req = Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/plain,*/*", "Accept-Language": "en-US,en;q=0.8"})
    with urlopen(req, timeout=45) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        return json.loads(response.read(20_000_000).decode("utf-8", "replace"))


def number(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, (float, int)):
        return float(value)
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(value))
    return float(match.group().replace(",", "")) if match else None


def integer(value: object) -> int | None:
    parsed = number(value)
    return int(parsed) if parsed is not None else None


def parse_date(value: object) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def clean(value: object) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", unescape(text)).strip()


def without_msrp(text: str) -> str:
    text = re.sub(r"\bMSRP\s*(?:of|:|is)?\s*\$[\d,]+(?:\.\d{2})?", "MSRP", text, flags=re.I)
    return re.sub(r"\$[\d,]+(?:\.\d{2})?\s+MSRP\b", "MSRP", text, flags=re.I)


def blank(brand: str, zip_code: str, model: str, year: int, kind: str, name: str, source: str, expires: object, notes: str, trim: str | None = None, drivetrain: str | None = None) -> dict:
    return {"snapshotDate": date.today().isoformat(), "brand": brand, "region": BRAND_REGION[brand], "model": model, "modelYear": year, "trim": trim, "drivetrain": drivetrain, "offerType": kind, "programName": name, "eligibility": None, "monthlyUsd": None, "termMonths": None, "dueAtSigningUsd": None, "milesPerYear": None, "aprPct": None, "aprTiers": [], "cashUsd": None, "trimScope": "named" if trim else None, "scopeText": trim, "trimCount": None, "expiresOn": parse_date(expires), "expiresSource": "official offer detail" if parse_date(expires) else None, "reviewFlag": "Auto-collected from the official brand source; confirm eligibility and dealer availability.", "verifiedZips": [zip_code], "msrpUsd": None, "netCapCostUsd": None, "residualUsd": None, "totalPaymentsUsd": None, "excessMileFeeUsd": None, "notes": notes or None, "baseMsrpUsd": None, "baseMsrpNote": None, "sourceFile": f"{brand} official offers", "sourceUrl": source}


def parse_hyundai(zip_code: str, collect_msrp: bool = False) -> list[dict]:
    base = "https://www.hyundaiusa.com/var/hyundai/services/incentiveAws.featuredOfferByZip.service"
    url = base + "?" + urlencode({"brand": "Hyundai", "zip": zip_code})
    payload = fetch_json(url)
    roots = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(roots, list) or not roots:
        raise ValueError("Hyundai featured-offer API returned no data")
    result: list[dict] = []
    for root in roots:
        for year_group in root.get("years", []):
            for vehicle in year_group.get("vehicles", []):
                model = str(vehicle.get("modelName") or "").strip()
                year = integer(vehicle.get("modelYear") or year_group.get("modelYear"))
                if not model or year is None:
                    continue
                cards = vehicle.get("cardOrder") or {}
                if not isinstance(cards, dict):
                    continue
                seen = set()
                for offer in cards.values():
                    if not isinstance(offer, dict) or not offer.get("visible"):
                        continue
                    typ = str(offer.get("offerType") or "").upper()
                    kind = {"LEASE": "lease", "APR": "finance", "CASH": "cash"}.get(typ)
                    if not kind:
                        continue
                    key = json.dumps(offer, sort_keys=True)
                    if key in seen:
                        continue
                    seen.add(key)
                    raw_notes = clean(offer.get("offerDetails") or offer.get("disclaimer") or offer.get("shortDescription"))
                    notes = raw_notes
                    if not collect_msrp:
                        notes = without_msrp(notes)
                    rec = blank("Hyundai", zip_code, model, year, kind, str(offer.get("offerDisplayName") or typ.title()), url, offer.get("endDate"), notes, clean(offer.get("trimName")) or None, clean(offer.get("drivetrainName")) or None)
                    apply_lease_price(rec, raw_notes)
                    rec["eligibility"] = clean(offer.get("shortDescription")) or None
                    rec["monthlyUsd"] = number(offer.get("monthlyPayment")) if kind == "lease" else None
                    rec["termMonths"] = integer(offer.get("term")) if kind in {"lease", "finance"} else None
                    rec["dueAtSigningUsd"] = number(offer.get("dueAtSigning")) if kind == "lease" else None
                    rec["aprPct"] = number(offer.get("apr")) if kind == "finance" else None
                    rec["cashUsd"] = number(offer.get("price")) if kind == "cash" else None
                    rec["milesPerYear"] = integer(offer.get("offerMileage"))
                    if collect_msrp:
                        rec["msrpUsd"] = number(offer.get("msrp"))
                    rec["sourceUrl"] = "https://www.hyundaiusa.com/us/en/offers?zipCode=" + zip_code
                    # Some APR/cash records use explicit nested fields rather than card headline fields.
                    if kind == "finance" and rec["aprPct"] is None:
                        rec["aprPct"] = number(offer.get("rate"))
                    if kind == "cash" and rec["cashUsd"] is None:
                        rec["cashUsd"] = number(offer.get("rebateAmount") or offer.get("savings"))
                    if (kind == "lease" and rec["monthlyUsd"] is None) or (kind == "finance" and rec["aprPct"] is None) or (kind == "cash" and rec["cashUsd"] is None):
                        raise ValueError(f"Hyundai {kind} offer lacked its displayed price: {model} {year} {offer.get('header')}")
                    result.append(rec)
    if len(result) < 10:
        raise ValueError(f"only {len(result)} Hyundai offers parsed")
    return result


def parse_mazda(zip_code: str, collect_msrp: bool = False) -> list[dict]:
    result: list[dict] = []
    for code in MAZDA_CODES:
        url = f"https://www.mazdausa.com/api/incentives/{zip_code}/{code}/4"
        payload = fetch_json(url)
        body = payload.get("body", {}) if isinstance(payload, dict) else {}
        regional = body.get("regionalIncentives") if isinstance(body, dict) else None
        if not isinstance(regional, dict):
            raise ValueError(f"Mazda response layout not recognized for {code}")
        year = 2000 + int(code[:2])
        for group, nested_key, kind in (("leaseOffers", "leaseOffers", "lease"), ("purchaseOffers", "purchaseOffers", "finance"), ("specialOffersWithVehicles", "specialOffers", "cash")):
            blocks = regional.get(group) or []
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                model = clean(block.get("modelName")) or clean(block.get("carlineCode"))
                for offer in block.get(nested_key, []) or []:
                    if offer.get("isDuplicate"):
                        continue
                    headline = clean(offer.get("header"))
                    # Mazda may place customer cash inside its lease or purchase
                    # group; classify from the public card label, not its container.
                    actual_kind = "cash" if re.search(r"\b(?:lease|customer|bonus|apr) cash\b", headline, re.I) else kind
                    disclaimer = clean(offer.get("dealerDisclaimer") or offer.get("disclaimer"))
                    detail_text = clean(offer.get("leaseDescription") or offer.get("leaseDetail") or offer.get("purchaseDescription") or offer.get("description"))
                    source = "https://www.mazdausa.com/shopping-tools/special-offers-and-incentives?zipCode=" + zip_code
                    trim_label = clean(offer.get("trimAndTransmission") or offer.get("image", {}).get("alt"))
                    trim_match = re.search(r"\d{4}\s+Mazda\s+.+?\s+(.+?)(?:\s*\((?:AWD|FWD|RWD|2WD|4WD)|$)", trim_label, re.I)
                    drivetrain_match = re.search(r"\b(AWD|FWD|RWD|2WD|4WD)\b", trim_label, re.I)
                    notes = " ".join(x for x in (detail_text, disclaimer) if x)
                    rec = blank("Mazda", zip_code, model, year, actual_kind, headline or clean(offer.get("incentiveName")), source, offer.get("expirationDate"), notes if collect_msrp else without_msrp(notes), trim_match.group(1).strip() if trim_match else None, drivetrain_match.group(1).upper() if drivetrain_match else None)
                    apply_lease_price(rec, disclaimer)
                    rec["eligibility"] = clean(offer.get("incentiveType")) or None
                    # Mazda's API exposes full term/payment data in its structured card fields.
                    rec["monthlyUsd"] = number(offer.get("monthlyPayment")) if actual_kind == "lease" else None
                    rec["termMonths"] = integer(offer.get("leaseTerm") or offer.get("aprTerm") or offer.get("termMonths") or offer.get("term")) if actual_kind in {"lease", "finance"} else None
                    rec["dueAtSigningUsd"] = number(offer.get("dueAtSigning")) if actual_kind == "lease" else None
                    rec["aprPct"] = number(offer.get("apr")) if actual_kind == "finance" else None
                    rec["cashUsd"] = number(offer.get("cashAmount") or offer.get("rebateAmount")) if actual_kind == "cash" else None
                    rec["milesPerYear"] = integer(re.search(r"\b([\d,]+) miles per year", disclaimer, re.I).group(1)) if re.search(r"\b([\d,]+) miles per year", disclaimer, re.I) else None
                    if actual_kind == "lease":
                        m = re.search(r"\$([\d,]+)\s*/\s*Month", headline, re.I)
                        if rec["monthlyUsd"] is None and m: rec["monthlyUsd"] = number(m.group(1))
                        m = re.search(r"for\s+(\d+)\s+months", disclaimer, re.I)
                        if rec["termMonths"] is None and m: rec["termMonths"] = integer(m.group(1))
                        m = re.search(r"\$([\d,]+)\s+due at lease signing", detail_text, re.I)
                        if rec["dueAtSigningUsd"] is None and m: rec["dueAtSigningUsd"] = number(m.group(1))
                    elif actual_kind == "finance":
                        m = re.search(r"([\d.]+)%\s*APR", headline, re.I)
                        if rec["aprPct"] is None and m: rec["aprPct"] = number(m.group(1))
                        m = re.search(r"(\d+)\s+months", detail_text or disclaimer, re.I)
                        if rec["termMonths"] is None and m: rec["termMonths"] = integer(m.group(1))
                    else:
                        m = re.search(r"\$([\d,]+)", headline)
                        if rec["cashUsd"] is None and m: rec["cashUsd"] = number(m.group(1))
                    if (actual_kind == "lease" and None in (rec["monthlyUsd"], rec["termMonths"], rec["dueAtSigningUsd"])) or (actual_kind == "finance" and rec["aprPct"] is None) or (actual_kind == "cash" and rec["cashUsd"] is None):
                        raise ValueError(f"Mazda {actual_kind} offer missing price/term: {code}: {headline}")
                    result.append(rec)
    return result


def parse_kia(zip_code: str, collect_msrp: bool = False) -> list[dict]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ValueError("Kia collection requires Python package playwright") from exc
    result: list[dict] = []
    # Omitting seriesId is Kia's public "All models" selection. Passing the
    # literal value "All" is rejected by its client router and returns no cards.
    source = f"https://www.kia.com/us/en/offers/result?offers=3%2C2%2C1%2C4&year=All&zipCode={zip_code}"
    with sync_playwright() as p:
        import os
        browser = p.chromium.launch(headless=True, executable_path=os.environ.get("DEALFINDER_CHROMIUM"))
        page = browser.new_page()
        page.goto(source, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector(".offer", timeout=60000)
        page.wait_for_timeout(2500)
        # The cookie notice is an ARIA dialog too, so dismiss it before reading
        # the offer modal. Rejecting optional cookies leaves only required ones.
        reject_cookies = page.get_by_role("button", name="Reject All", exact=True)
        if reject_cookies.count() and reject_cookies.first.is_visible():
            reject_cookies.first.click(timeout=5000, force=True)
        cards = page.locator(".offer").evaluate_all("""nodes => nodes.map(card => ({
            kind: card.querySelector('.offer__type')?.innerText?.trim() || '',
            model: card.querySelector('.offer__model-name')?.innerText?.trim() || '',
            title: card.querySelector('.offer__title')?.innerText?.trim() || '',
            description: card.querySelector('.offer__description')?.innerText?.trim() || ''
        }))""")
        for index, card in enumerate(cards):
            kind_text = card["kind"].strip().lower()
            kind = {"lease": "lease", "finance": "finance", "cash": "cash"}.get(kind_text)
            model_text = card["model"].strip()
            title = card["title"].strip()
            description = card["description"].strip()
            if not kind or not model_text or not title:
                continue
            match = re.search(r"\b(20\d{2})\b\s+(.+)", model_text)
            if not match: continue
            year, rest = int(match.group(1)), match.group(2).strip()
            models = ("Carnival MPV Hybrid", "Sportage Plug-in Hybrid", "Sorento Plug-in Hybrid", "Telluride Hybrid", "Carnival MPV", "Sportage Hybrid", "Sorento Hybrid", "Niro Plug-in Hybrid", "Niro EV", "Sportage", "Sorento", "Telluride", "Seltos Hybrid", "Seltos", "EV3", "EV6", "EV9", "K4 Hatchback", "K4", "K5")
            base = next((candidate for candidate in models if rest.casefold().startswith(candidate.casefold())), None)
            model = base or rest
            trim = rest[len(base):].strip() if base else None
            msrp_key = json.dumps([year, model, trim], ensure_ascii=False, separators=(",", ":"))
            detail = ""
            expires_on = None
            # Kia repeats lease cards with different terms. Read one official
            # detail per exact year/model/trim and reuse its MSRP across those
            # cards and the nine ZIP checks. Cash-only cards stay summary-only.
            should_open_details = kind in {"lease", "finance"} and msrp_key not in KIA_MSRP_CACHE
            if should_open_details:
                detail_button = page.locator(".offer").nth(index).locator(".offer__details-cta")
                if detail_button.count():
                    # The card's detail span can sit beneath a full-card anchor.
                    detail_button.click(timeout=10000, force=True)
                    dialog = page.locator(".modal-dialog:visible").last
                    try:
                        dialog.wait_for(state="visible", timeout=8000)
                        detail = dialog.inner_text(timeout=10000).strip()
                    except Exception:
                        detail = ""
                    close = page.locator(".modal-dialog:visible .modal-close").last
                    if close.count() and close.is_visible():
                        close.click(timeout=5000, force=True)
                msrp_match = re.search(r"\$([\d,]+(?:\.\d{2})?)\s+MSRP\b", detail, re.I) if collect_msrp else None
                expiry_match = re.search(r"(?:take delivery by|offer ends|offer expires on)\s+([A-Za-z]+\s+\d{1,2},\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})", detail, re.I)
                KIA_MSRP_CACHE[msrp_key] = number(msrp_match.group(1)) if collect_msrp and msrp_match else None
                expires_on = parse_date(expiry_match.group(1)) if expiry_match else None
            msrp = KIA_MSRP_CACHE.get(msrp_key)
            all_text = " ".join((title, description, detail))
            notes = clean(detail or description)
            rec = blank("Kia", zip_code, model, year, kind, title, source, expires_on, notes if collect_msrp else without_msrp(notes), trim or None)
            # Only the card whose detail was opened can use its MSRP.
            apply_lease_price(rec, detail)
            # Only the annual collector uses the detail observed on this card.
            rec["msrpUsd"] = msrp if collect_msrp and detail else None
            rec["eligibility"] = clean(description) or None
            if kind == "lease":
                m = re.search(r"\$([\d,]+)\s*/?mo", all_text, re.I); rec["monthlyUsd"] = number(m.group(1)) if m else None
                m = re.search(r"(\d+)\s+months?", all_text, re.I); rec["termMonths"] = integer(m.group(1)) if m else None
                m = re.search(r"\$([\d,]+)\s+(?:due|at signing)", all_text, re.I); rec["dueAtSigningUsd"] = number(m.group(1)) if m else None
                m = re.search(r"([\d,]+)\s*miles\s*(?:per year|/yr)", all_text, re.I); rec["milesPerYear"] = integer(m.group(1)) if m else None
            elif kind == "finance":
                m = re.search(r"([\d.]+)%\s*APR", all_text, re.I); rec["aprPct"] = number(m.group(1)) if m else None
                m = re.search(r"(\d+)\s+months?", all_text, re.I); rec["termMonths"] = integer(m.group(1)) if m else None
            else:
                m = re.search(r"\$([\d,]+)", title); rec["cashUsd"] = number(m.group(1)) if m else None
            rec["sourceUrl"] = source
            if (kind == "lease" and rec["monthlyUsd"] is None) or (kind == "finance" and rec["aprPct"] is None) or (kind == "cash" and rec["cashUsd"] is None):
                raise ValueError(f"Kia {kind} offer missing displayed amount: {model_text}: {title}")
            result.append(rec)
        browser.close()
    if len(result) < 5:
        raise ValueError(f"only {len(result)} Kia offers parsed")
    return result


COLLECTORS = {"Mazda": parse_mazda, "Hyundai": parse_hyundai, "Kia": parse_kia}


def signature(record: dict) -> str:
    ignored = {"snapshotDate", "verifiedZips", "sourceUrl"}
    if record.get("brand") == "Kia":
        # Kia detail modals are opened once per year/model/trim, so identical
        # cards from the other ZIPs may lack the same detail notes/expiry text.
        # Their visible offer price, term, due amount, trim, and MSRP still
        # define the same program and are used for identity.
        ignored |= {"notes", "expiresOn", "expiresSource", "leasePriceUsd", "leasePriceLabel", "leasePriceNote"}
    return json.dumps({k: v for k, v in record.items() if k not in ignored}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def main() -> int:
    offers = json.loads(OFFERS_PATH.read_text(encoding="utf-8"))
    report = {"schemaVersion": 1, "collectedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "brands": {}}
    failed = False
    for brand, collector in COLLECTORS.items():
        by_signature: dict[str, dict] = {}
        sources = []
        okay = True
        for zip_code in ZIPS:
            try:
                rows = collector(zip_code)
                for row in rows:
                    key = signature(row)
                    if key in by_signature:
                        by_signature[key]["verifiedZips"].append(zip_code)
                        for field in ("leasePriceUsd", "leasePriceLabel", "leasePriceNote"):
                            if row.get(field) is not None and by_signature[key].get(field) is None:
                                by_signature[key][field] = row[field]
                    else:
                        by_signature[key] = row
                sources.append({"zip": zip_code, "status": "parsed", "offers": len(rows)})
                time.sleep(0.3)
            except Exception as exc:
                okay = False
                failed = True
                sources.append({"zip": zip_code, "status": "unavailable", "offers": 0, "error": str(exc)[:500]})
                print(f"{brand} {zip_code}: {exc}", file=sys.stderr)
        rows = list(by_signature.values())
        old_count = sum(row.get("brand") == brand for row in offers)
        safe = okay and len(rows) >= 5 and len(rows) <= 800 and all(x["status"] == "parsed" for x in sources)
        report["brands"][brand] = {"status": "updated" if safe else "not-updated", "verifiedZips": list(ZIPS), "offerCount": len(rows) if safe else old_count, "previousOfferCount": old_count, "offersWithMsrp": sum(row.get("msrpUsd") is not None for row in rows) if safe else None, "sources": sources, "message": "Official ZIP responses parsed and rows replaced." if safe else "At least one ZIP/parser check failed; existing brand rows were preserved."}
        for row in rows: row["verifiedZips"] = sorted(set(row["verifiedZips"]))
        if safe:
            offers = [row for row in offers if row.get("brand") != brand] + rows
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OFFERS_PATH.write_text(json.dumps(offers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({b: {"status": r["status"], "offerCount": r["offerCount"]} for b, r in report["brands"].items()}, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
