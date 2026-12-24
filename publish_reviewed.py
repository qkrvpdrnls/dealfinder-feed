#!/usr/bin/env python3
"""Build a static feed from explicitly reviewed, publication-authorized facts only."""
import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
HOSTS = {
    "Honda": {"automobiles.honda.com", "www.honda.com"},
    "Toyota": {"www.toyota.com"},
    "Mazda": {"www.mazdausa.com"},
    "Hyundai": {"www.hyundaiusa.com"},
    "Kia": {"www.kia.com"},
}
OFFER_FIELDS = set("""snapshotDate brand region model modelYear appliesModelYears trim drivetrain
offerType programName eligibility conditionsSummary monthlyUsd termMonths dueAtSigningUsd
milesPerYear aprPct aprTiers cashUsd trimScope scopeText trimCount expiresOn verifiedZips
coverageRegionId sourceUrl securityDepositRequired securityDepositUsd firstPaymentIncluded
paymentCount""".split())
TRIM_FIELDS = set("brand model modelYear trim variant baseMsrpUsd msrpLabel snapshotDate source".split())


def fingerprint(kind, row):
    payload = json.dumps([kind, row], ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def day(value):
    if not isinstance(value, str):
        raise ValueError("Expected YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    require(value == parsed.isoformat(), "Date must use YYYY-MM-DD")
    return parsed


def official(url, brand):
    if not isinstance(url, str):
        return False
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.hostname in HOSTS.get(brand, set()) and parsed.port in (None, 443) and not parsed.username and not parsed.password


def require(test, message):
    if not test:
        raise ValueError(message)


def positive(value):
    return type(value) in (int, float) and 0 < value < 1e9


def validate_row(kind, row, coverage, today):
    require(isinstance(row, dict), "Row must be an object")
    allowed = OFFER_FIELDS if kind == "offers" else TRIM_FIELDS
    require(not (set(row) - allowed), f"Unexpected {kind} fields: {set(row) - allowed}")
    brand = row.get("brand")
    require(brand in HOSTS, "Unknown brand")
    for key in ("model", "trim") if kind == "trims" else ("model", "region"):
        require(isinstance(row.get(key), str) and 0 < len(row[key]) <= 100, f"Invalid {key}")
    require(day(row.get("snapshotDate")) <= today, "Snapshot date is in the future")
    if kind == "trims":
        require(row.get("variant") is None or isinstance(row["variant"], str) and len(row["variant"]) <= 80, "Invalid trim variant")
        require(type(row.get("modelYear")) is int, "Trim needs modelYear")
        require(positive(row.get("baseMsrpUsd")), "Invalid MSRP")
        require(row.get("msrpLabel") in {"Starting MSRP", "Base MSRP", "Trim base MSRP"}, "Only base MSRP is allowed")
        require(official(row.get("source"), brand), "Trim source must be an official HTTPS URL")
        return
    for key in ("trim", "drivetrain", "trimScope", "coverageRegionId"):
        value = row.get(key)
        require(value is None or isinstance(value, str) and len(value) <= 100, f"Invalid {key}")
    for key in ("modelYear", "termMonths", "milesPerYear", "trimCount", "paymentCount"):
        value = row.get(key)
        require(value is None or type(value) is int and value > 0, f"Invalid {key}")
    years = row.get("appliesModelYears")
    require(years is None or isinstance(years, list) and all(type(y) is int and y > 1900 for y in years), "Invalid model years")
    for key in ("monthlyUsd", "dueAtSigningUsd", "aprPct", "cashUsd", "securityDepositUsd"):
        value = row.get(key)
        require(value is None or type(value) in (int, float) and 0 <= value < 1e9, f"Invalid {key}")
    require(row.get("aprPct") is None or row["aprPct"] <= 100, "Invalid APR")
    for key in ("firstPaymentIncluded", "securityDepositRequired"):
        require(row.get(key) is None or type(row[key]) is bool, f"Invalid {key}")
    tiers = row.get("aprTiers")
    require(tiers is None or isinstance(tiers, list), "Invalid APR tiers")
    for tier in tiers or []:
        require(isinstance(tier, dict) and not (set(tier) - {"aprPct", "termMin", "termMax"}), "Invalid APR tier fields")
        require(type(tier.get("aprPct")) in (int, float) and 0 <= tier["aprPct"] <= 100, "Invalid tier APR")
        require(type(tier.get("termMin")) is int and type(tier.get("termMax")) is int and
                0 < tier["termMin"] <= tier["termMax"], "Invalid tier term")
    require(official(row.get("sourceUrl"), brand), "Offer source must be an official HTTPS URL")
    require(row.get("offerType") in {"lease", "finance", "cash"}, "Unsupported offer type")
    require(day(row.get("expiresOn")) >= day(row["snapshotDate"]), "Invalid offer expiration")
    zips = row.get("verifiedZips")
    require(isinstance(zips, list) and zips and all(isinstance(z, str) and len(z) == 5 and z.isdigit() for z in zips), "Invalid verified ZIPs")
    if row.get("coverageRegionId"):
        require(row["coverageRegionId"] == coverage["regionId"] and all(z in coverage["zipToCounties"] for z in zips), "Invalid regional coverage")
    for key, limit in (("programName", 80), ("eligibility", 240), ("conditionsSummary", 400), ("scopeText", 120)):
        value = row.get(key)
        require(value is None or isinstance(value, str) and len(value) <= limit, f"{key} must be a short reviewed summary")
    require(bool(row.get("conditionsSummary")), "Conditions summary is required")
    if row["offerType"] == "lease":
        require(positive(row.get("monthlyUsd")) and type(row.get("dueAtSigningUsd")) in (int, float) and 0 <= row["dueAtSigningUsd"] < 1e9, "Lease needs payment and due at signing")
        require(type(row.get("termMonths")) is int and row["termMonths"] > 0, "Lease needs term")
        require(type(row.get("paymentCount")) is int and row["paymentCount"] > 0, "Lease needs payment count")
        require(type(row.get("firstPaymentIncluded")) is bool, "Lease needs first-payment inclusion status")
        require(type(row.get("securityDepositRequired")) is bool, "Lease needs security-deposit status")
        if row["securityDepositRequired"]:
            require(positive(row.get("securityDepositUsd")), "Required security deposit needs amount")
    elif row["offerType"] == "finance":
        require((type(row.get("aprPct")) in (int, float) and 0 <= row["aprPct"] <= 100) or bool(row.get("aprTiers")), "Finance needs APR or tiers")
        require(positive(row.get("termMonths")) or bool(row.get("aprTiers")), "Finance needs term information")
    else:
        require(positive(row.get("cashUsd")), "Cash needs amount")


def build(inputs, approvals, coverage, today):
    output = {"offers": [], "trims": []}
    for kind in output:
        require(isinstance(inputs[kind], list) and isinstance(approvals.get(kind), dict), f"Invalid {kind} input")
        seen = set()
        for row in inputs[kind]:
            digest = fingerprint(kind, row)
            require(digest not in seen, f"Duplicate {kind} row {digest}")
            seen.add(digest)
            approval = approvals[kind].get(digest)
            require(isinstance(approval, dict), f"Missing approval for {kind} {digest}")
            require(approval.get("authorizedForPublicApp") is True and approval.get("termsReviewed") is True,
                    f"Permission and terms review required for {digest}")
            require(isinstance(approval.get("rightsReference"), str) and bool(approval["rightsReference"].strip()),
                    f"Nonconfidential rights reference required for {digest}")
            if kind == "offers" and row.get("coverageRegionId"):
                require(approval.get("regionalCoverageReviewed") is True, f"Regional coverage review required for {digest}")
            reviewed = day(approval.get("reviewedOn"))
            require(day(row.get("snapshotDate")) <= reviewed <= today, f"Invalid review date for {digest}")
            require(day(approval.get("reviewValidUntil")) >= reviewed and day(approval.get("rightsValidUntil")) >= reviewed,
                    f"Invalid approval validity for {digest}")
            validate_row(kind, row, coverage, today)
            if min(day(approval["reviewValidUntil"]), day(approval["rightsValidUntil"])) < today:
                continue
            if kind == "offers" and day(row["expiresOn"]) < today:
                continue
            published = dict(row)
            published["publicationValidUntil"] = min(day(approval["reviewValidUntil"]), day(approval["rightsValidUntil"])).isoformat()
            output[kind].append(published)
    for offer in output["offers"]:
        offer["sourceFile"] = "Reviewed official offer"
        offer["publicationApproved"] = True
        matches = [t for t in output["trims"] if all(t.get(k) == offer.get(k) for k in ("brand", "model", "modelYear", "trim"))]
        drive = offer.get("drivetrain")
        if drive:
            matches = [t for t in matches if not t.get("variant") or t["variant"].upper() == drive.upper()]
        elif len({t.get("variant") for t in matches}) > 1:
            matches = []
        if len(matches) == 1:
            trim = matches[0]
            offer.update(linkedMsrpUsd=trim["baseMsrpUsd"], linkedMsrpLabel="Starting MSRP",
                         linkedMsrpSource=trim["source"], linkedMsrpCheckedOn=trim["snapshotDate"],
                         linkedMsrpValidUntil=trim["publicationValidUntil"])
    return output


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    parser.add_argument("--fingerprint", choices=["offers", "trims"])
    parser.add_argument("--hash-file", type=Path, help="Fingerprint a private JSON array without publishing it")
    args = parser.parse_args()
    if args.hash_file:
        require(bool(args.fingerprint), "--hash-file requires --fingerprint")
    if args.fingerprint:
        rows = json.loads(args.hash_file.read_text(encoding="utf-8")) if args.hash_file else read(f"reviewed-{args.fingerprint}.json")
        for row in rows:
            print(fingerprint(args.fingerprint, row))
        return
    today = datetime.now(timezone.utc).date()
    coverage = read("zip-coverage.json")
    inputs = {k: read(f"reviewed-{k}.json") for k in ("offers", "trims")}
    output = build(inputs, read("publication-approvals.json"), coverage, today)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, data in {**output, "zip-coverage": coverage}.items():
        (args.output_dir / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Published {len(output['offers'])} approved offers and {len(output['trims'])} approved trim prices.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise SystemExit(f"Publication blocked: {exc}") from exc
