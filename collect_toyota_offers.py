#!/usr/bin/env python3
"""Collect and normalize Toyota NorCal offers from Toyota's official page.

The collector fails closed: it replaces only Toyota rows after every configured
ZIP has returned a recognized offers payload and the normalized result passes
basic completeness checks. Honda rows are never touched.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
OFFERS_PATH = ROOT / "offers.json"
REPORT_PATH = ROOT / "toyota-collection-report.json"
REGION = "Toyota NorCal dealer region"
ZIPS = ("94103", "94063", "95112", "94601", "94520", "94901", "94559", "94590", "95401")
BASE_URL = "https://www.toyota.com/norcal/deals-incentives/"
SOURCE_FILE = "Toyota official online offers"
USER_AGENT = "DealFinderOfferMonitor/1.0 (+https://github.com/qkrvpdrnls/dealfinder-feed)"


def parse_ssr_state(html: str) -> dict:
    marker = "window.__SSR_STATE__="
    marker_start = html.find(marker)
    if marker_start < 0:
        raise ValueError("Toyota server-rendered offer data was not found")
    script_end = html.find("</script>", marker_start)
    if script_end < 0:
        raise ValueError("Toyota server-rendered offer script was incomplete")
    raw = html[marker_start + len(marker):script_end].strip().rstrip(";")
    # Toyota currently serializes undefined object properties in this state.
    raw = re.sub(r":undefined(?=[,}])", ":null", raw)
    state = json.loads(raw)
    modules = find_modules(state)
    if modules is None:
        raise ValueError("Toyota offer module layout was not recognized")
    rows = modules.get("offers")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Toyota offers module was empty")
    return {"rows": rows, "htmlSha256": hashlib.sha256(html.encode("utf-8")).hexdigest()}


def find_modules(value: object) -> dict | None:
    if isinstance(value, dict):
        if value.get("type") == "offersByType" and isinstance(value.get("offers"), list):
            return value
        for child in value.values():
            result = find_modules(child)
            if result is not None:
                return result
    elif isinstance(value, list):
        for child in value:
            result = find_modules(child)
            if result is not None:
                return result
    return None


def fetch_zip(zip_code: str) -> tuple[dict | None, dict]:
    url = f"{BASE_URL}?{urlencode({'zipcode': zip_code})}"
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.8",
        },
    )
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with urlopen(request, timeout=40) as response:
            if response.status != 200:
                raise ValueError(f"unexpected HTTP status {response.status}")
            html = response.read(15_000_000).decode(response.headers.get_content_charset() or "utf-8", errors="replace")
        parsed = parse_ssr_state(html)
        report = {
            "zip": zip_code,
            "url": url,
            "checkedAt": checked_at,
            "status": "parsed",
            "offerRows": len(parsed["rows"]),
            "contentSha256": parsed["htmlSha256"],
            "error": None,
        }
        return parsed, report
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        status = getattr(exc, "code", None)
        report = {
            "zip": zip_code,
            "url": url,
            "checkedAt": checked_at,
            "status": "blocked" if status in {401, 403, 429} else "unavailable",
            "offerRows": 0,
            "contentSha256": None,
            "error": str(exc),
        }
        return None, report


def number(value: object) -> float | None:
    if value is None:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group()) if match else None


def integer(value: object) -> int | None:
    parsed = number(value)
    return int(parsed) if parsed is not None else None


def miles_per_year(text: str) -> int | None:
    match = re.search(r"\b([0-9]{1,2}(?:,[0-9]{3})?)\s*miles\s*(?:per year|/\s*yr|annually)\b", text, re.I)
    return int(match.group(1).replace(",", "")) if match else None


def offer_to_record(offer: dict, zip_code: str, snapshot_date: str) -> dict | None:
    kind = str(offer.get("type", "")).lower()
    if kind not in {"lease", "apr", "cash"}:
        return None
    series = offer.get("series")
    if not isinstance(series, list) or len(series) != 1 or not isinstance(series[0], dict):
        raise ValueError("Toyota offer did not have one unambiguous model/year")
    vehicle = series[0]
    model_names = vehicle.get("name")
    years = vehicle.get("year")
    if not isinstance(model_names, list) or len(model_names) != 1 or not str(model_names[0]).strip():
        raise ValueError("Toyota offer model name was missing or ambiguous")
    model_year = integer(years)
    if model_year is None:
        raise ValueError("Toyota offer model year was missing")

    description = str(offer.get("description") or "").strip()
    disclaimers = offer.get("disclaimers") or []
    if not isinstance(disclaimers, list):
        disclaimers = [str(disclaimers)]
    disclaimers = [str(item).strip() for item in disclaimers if str(item).strip()]
    all_terms = "\n\n".join([description, *disclaimers]).strip()
    exp = offer.get("endDate") or {}
    expires_on = None
    if isinstance(exp, dict) and exp.get("fullYear") and exp.get("month") and exp.get("day"):
        expires_on = f"{int(exp['fullYear']):04d}-{int(exp['month']):02d}-{int(exp['day']):02d}"

    trim_label = str(offer.get("trimLabel") or "").strip()
    included_trim = str(offer.get("includedTrim") or "").strip() or None
    named_trim = re.fullmatch(r"Applies to\s+(.+)", trim_label, re.I)
    trim_count_match = re.search(r"\bApplies to\s+(\d+)\s+trims?\b", trim_label, re.I)
    trim_scope = "named" if (included_trim or (named_trim and not trim_count_match)) else ("count_only" if trim_count_match else None)
    scope_text = included_trim or (named_trim.group(1) if named_trim and not trim_count_match else None)
    trim_count = int(trim_count_match.group(1)) if trim_count_match else None
    drivetrain_match = re.search(r"\b(2WD|4WD|AWD|FWD|RWD)\b", description, re.I)
    offer_title = str(offer.get("offerTitle") or "").strip()
    offer_title_year = re.search(r"\b(20\d{2})\b", offer_title)
    review_flag = "Auto-collected from Toyota official NorCal listing; verify offer terms before purchase."
    if offer_title_year and int(offer_title_year.group(1)) != model_year:
        review_flag = "Review required: Toyota offer title conflicts with the listed model year; see official terms."
    vehicle_ids = vehicle.get("id")
    vehicle_id = vehicle_ids[0] if isinstance(vehicle_ids, list) and vehicle_ids else None
    offer_id = offer.get("id")
    source_url = BASE_URL
    if offer_id and vehicle_id:
        source_url = f"{BASE_URL}{quote(str(offer_id), safe='')}/?{urlencode({'vehicles': vehicle_id})}"
    cash = offer.get("cash") or {}
    cash_label = str(cash.get("label") or "").strip()
    program_name = cash_label if kind == "cash" and cash_label else offer_title or str(offer.get("primaryLabel") or kind.title())

    record = {
        "snapshotDate": snapshot_date,
        "brand": "Toyota",
        "region": REGION,
        "model": str(model_names[0]).strip(),
        "modelYear": model_year,
        "appliesModelYears": [model_year] if kind == "cash" else None,
        "trim": included_trim,
        "drivetrain": drivetrain_match.group(1).upper() if drivetrain_match else None,
        "offerType": "finance" if kind == "apr" else kind,
        "programName": program_name,
        "eligibility": description or None,
        "monthlyUsd": None,
        "termMonths": None,
        "dueAtSigningUsd": None,
        "milesPerYear": miles_per_year(all_terms),
        "aprPct": None,
        "aprTiers": [],
        "cashUsd": None,
        "trimScope": trim_scope,
        "scopeText": scope_text,
        "trimCount": trim_count,
        "expiresOn": expires_on,
        "expiresSource": "Toyota official offer detail data" if expires_on else None,
        "reviewFlag": review_flag,
        "verifiedZips": [zip_code],
        "msrpUsd": None,
        "netCapCostUsd": None,
        "residualUsd": None,
        "totalPaymentsUsd": None,
        "excessMileFeeUsd": None,
        "notes": all_terms or None,
        "baseMsrpUsd": None,
        "baseMsrpNote": None,
        "sourceFile": SOURCE_FILE,
        "sourceUrl": source_url,
    }
    if kind == "lease":
        lease = offer.get("lease") or {}
        record.update(
            monthlyUsd=number(lease.get("monthlyPayment")),
            termMonths=integer(lease.get("duration")),
            dueAtSigningUsd=number(lease.get("dueAtSigning")),
        )
    elif kind == "apr":
        apr = offer.get("apr") or {}
        record.update(aprPct=number(apr.get("rate")), termMonths=integer(apr.get("duration")))
    else:
        record["cashUsd"] = number(cash.get("cashAmount"))

    required_value = {
        "lease": record["monthlyUsd"] is not None and record["termMonths"] is not None and record["dueAtSigningUsd"] is not None,
        "apr": record["aprPct"] is not None and record["termMonths"] is not None,
        "cash": record["cashUsd"] is not None,
    }[kind]
    if not required_value:
        raise ValueError(f"Toyota {kind} offer is missing a required price or term")
    return record


def signature(record: dict) -> str:
    comparable = {key: value for key, value in record.items() if key not in {"verifiedZips", "snapshotDate"}}
    return json.dumps(comparable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def main() -> int:
    snapshot_date = date.today().isoformat()
    reports: list[dict] = []
    by_signature: dict[str, dict] = {}
    row_counts: list[int] = []
    for index, zip_code in enumerate(ZIPS):
        if index:
            time.sleep(1.5)
        parsed, report = fetch_zip(zip_code)
        reports.append(report)
        if parsed is None:
            continue
        try:
            records = [offer_to_record(row, zip_code, snapshot_date) for row in parsed["rows"]]
            records = [record for record in records if record is not None]
            if len(records) < 10:
                raise ValueError(f"only {len(records)} usable Toyota offers were parsed")
            row_counts.append(len(records))
            for record in records:
                key = signature(record)
                if key in by_signature:
                    by_signature[key]["verifiedZips"].append(zip_code)
                else:
                    by_signature[key] = record
        except (KeyError, TypeError, ValueError) as exc:
            report["status"] = "unrecognized-page"
            report["error"] = str(exc)

    successful = sum(report["status"] == "parsed" for report in reports)
    new_rows = list(by_signature.values())
    existing_offers = json.loads(OFFERS_PATH.read_text(encoding="utf-8"))
    old_toyota_count = sum(row.get("brand") == "Toyota" for row in existing_offers)
    old_honda = [row for row in existing_offers if row.get("brand") != "Toyota"]

    # Require a complete run across all previously verified ZIPs and a
    # plausible offer count before replacing any published Toyota records.
    safe_to_replace = (
        successful == len(ZIPS)
        and len(row_counts) == len(ZIPS)
        and len(new_rows) >= 10
        and len(new_rows) <= 500
        and all(count >= 10 for count in row_counts)
    )
    report_payload = {
        "schemaVersion": 1,
        "brand": "Toyota",
        "region": REGION,
        "collectedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "updated" if safe_to_replace else "not-updated",
        "source": BASE_URL,
        "verifiedZips": list(ZIPS),
        "successfulZipCount": successful,
        "parsedOfferCountByZip": row_counts,
        "publishedToyotaOfferCount": len(new_rows) if safe_to_replace else old_toyota_count,
        "previousToyotaOfferCount": old_toyota_count,
        "sources": reports,
        "message": "Toyota rows were replaced from the official listing." if safe_to_replace else "At least one ZIP or parser check failed; the published offers.json was left unchanged.",
    }
    REPORT_PATH.write_text(json.dumps(report_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in new_rows:
        row["verifiedZips"] = sorted(set(row["verifiedZips"]))
    print(f"Toyota sources: {successful}/{len(ZIPS)} parsed; candidate offers: {len(new_rows)}")
    if not safe_to_replace:
        print(report_payload["message"], file=sys.stderr)
        return 1

    combined = old_honda + new_rows
    OFFERS_PATH.write_text(json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated Toyota offers: {old_toyota_count} -> {len(new_rows)}; preserved {len(old_honda)} non-Toyota offers.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
