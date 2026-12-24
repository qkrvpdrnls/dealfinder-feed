#!/usr/bin/env python3
"""Refresh official trim starting prices, without using lease example prices."""
import argparse
import concurrent.futures
import html
import json
import re
from datetime import date
from pathlib import Path
from html.parser import HTMLParser
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "trims.json"
OFFERS = ROOT / "offers.json"
KIA = ROOT / "kia-trim-prices.json"
REPORT = ROOT / "trim-msrp-report.json"
REVIEWED = ROOT / "reviewed-trim-prices.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def trim_key(s):
    return norm(re.sub(r"\s+(AWD|FWD|RWD|4WD|2WD)\s*$", "", s or "", flags=re.I))


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
        return r.read(16_000_000).decode("utf-8", "replace")


def row(brand, model, year, trim, price, source, variant=None):
    return dict(brand=brand, model=model, modelYear=year, trim=trim, variant=variant,
                baseMsrpUsd=price, msrpLabel="Starting MSRP", rangeNote=None,
                namedInOffer=True, snapshotDate=date.today().isoformat(), source=source,
                reviewFlag="Official trim starting MSRP. Options and destination may be additional.",
                highlights=None)


def amount(s):
    return float(s.replace(",", ""))


def hyundai(model, year):
    slug = model.lower().replace(" ", "-")
    url = f"https://www.hyundaiusa.com/us/en/vehicles/{slug}/sel"
    page = ""
    for suffix in ("sel", "se", "s", "limited"):
        url = f"https://www.hyundaiusa.com/us/en/vehicles/{slug}/{suffix}"
        try:
            page = fetch(url)
            if 'data-trim-name=' in page:
                break
        except OSError:
            continue
    results = []
    for m in re.finditer(r'<button\b(?=[^>]*\bclass="ttbs-trim(?:\s|"))[^>]*>.*?</button>', page, re.S):
        block = m.group()
        name = re.search(r'data-trim-name="([^"]+)"', block)
        yr = re.search(r'data-price-year="(\d{4})"', block)
        price = re.search(r'class="ttbs-trim-price-value"[^>]*>\s*\$([\d,]+)', block)
        if name and yr and int(yr.group(1)) == year and price and 'data-price-label="msrp"' in block:
            results.append(row("Hyundai", model, year, html.unescape(name.group(1)), amount(price.group(1)), url))
    return results


def mazda(model, year):
    slug = model.lower().removeprefix("mazda ").replace(" ", "-")
    url = f"https://www.mazdausa.com/vehicles/{year}/{slug}/compare-vehicle-specs-and-trims"
    page = fetch(url)
    results = []
    cards = re.split(r'(?=<div class="musa-compare-trims-card"[^>]*data-compare-trim-card)', page)
    for card in cards[1:]:
        name = re.search(r'\baria-label="([^"]+)"', card[:700])
        price = re.search(r'class="musa-compare-trims-card__price-text"[^>]*>\s*Starting at \$([\d,]+)', card)
        if name and price:
            results.append(row("Mazda", model, year, html.unescape(name.group(1)), amount(price.group(1)), url))
    return results


KIA_MODELS = {
    "carnival": "Carnival MPV", "carnival-hev": "Carnival MPV Hybrid",
    "ev6": "EV6", "ev9": "EV9", "k4": "K4", "k4-hatchback": "K4 Hatchback",
    "k5": "K5", "niro-ev": "Niro EV", "niro-hev": "Niro", "seltos": "Seltos",
    "sorento": "Sorento", "sorento-hev": "Sorento Hybrid", "sorento-phev": "Sorento Plug-in Hybrid",
    "sportage": "Sportage", "sportage-hev": "Sportage Hybrid", "sportage-phev": "Sportage Plug-in Hybrid",
    "telluride": "Telluride", "telluride-hev": "Telluride Hybrid"
}
KIA_PREFIX = {"carnival-hev": "Carnival HEV", "niro-hev": "Niro",
              "sorento-hev": "Sorento HEV", "sorento-phev": "Sorento PHEV",
              "sportage-hev": "Sportage HEV", "sportage-phev": "Sportage PHEV",
              "telluride-hev": "Telluride HEV"}


def kia_rows():
    results = []
    for item in read(KIA):
        slug = item["slug"]
        if slug not in KIA_MODELS or not item["source"].startswith("https://www.kiamedia.com/"):
            continue
        prefix = KIA_PREFIX.get(slug, KIA_MODELS[slug].replace(" MPV", ""))
        name = item["name"]
        trim = name[len(prefix):].strip() if name.lower().startswith(prefix.lower() + " ") else name
        d = re.search(r"\b(AWD|FWD|RWD|4WD|2WD)\b", item["description"], re.I)
        record = row("Kia", KIA_MODELS[slug], item["year"], trim, item["price"],
                     item["source"], d.group().upper() if d else None)
        record["snapshotDate"] = item["checkedOn"]
        results.append(record)
    return results


class ToyotaPrices(HTMLParser):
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
            price = re.search(r"\$?([\d,]+)", detail["specsLabel"][0])
            if price and amount(price.group(1)) >= 1000:
                self.prices.append((a["data-model-grade"], amount(price.group(1))))
        except (KeyError, TypeError, ValueError):
            pass


def toyota(model, year):
    url = f"https://www.toyota.com/{norm(model.replace(' i-FORCE MAX', ''))}/{year}/"
    page = fetch(url)
    if f'data-year="{year}"' not in page:
        return []
    parser = ToyotaPrices()
    parser.feed(page)
    return [row("Toyota", model, year, trim, price, url) for trim, price in parser.prices]


def refresh():
    old = read(CATALOG)
    offers = read(OFFERS)
    catalog = []
    for r in old:
        # Preserve previously reviewed Honda and Toyota base/starting prices.
        if r["brand"] not in ("Honda", "Toyota"):
            continue
        label = r.get("msrpLabel")
        if label not in ("Starting MSRP", "Trim base MSRP") and not (
            r["brand"] == "Toyota" and "Base MSRP" in (r.get("reviewFlag") or "")
        ):
            continue
        catalog.append({**r, "msrpLabel": label or "Base MSRP"})
    targets = sorted({(r["brand"], r["model"], r["modelYear"]) for r in offers
                      if r["brand"] in ("Mazda", "Hyundai", "Toyota") and r.get("modelYear")})
    def collect(target):
        brand, model, year = target
        try:
            rows = {"Hyundai": hyundai, "Mazda": mazda, "Toyota": toyota}[brand](model, year)
            return target, rows, None
        except (OSError, ValueError) as exc:
            return target, [], str(exc)[:180]
    report = {"_meta": {"checkedOn": date.today().isoformat()}}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for target, rows, error in pool.map(collect, targets):
            if not rows:
                brand, model, year = target
                catalog.extend(r for r in old if r["brand"] == brand and norm(r["model"]) == norm(model)
                               and r.get("modelYear") == year
                               and r.get("msrpLabel") in ("Starting MSRP", "Base MSRP", "Trim base MSRP"))
            if rows:
                brand, model, year = target
                catalog = [r for r in catalog if not (r["brand"] == brand and norm(r["model"]) == norm(model)
                                                       and r.get("modelYear") == year)]
            catalog.extend(rows)
            report[" ".join(map(str, target))] = {"count": len(rows), "error": error}
    catalog.extend(kia_rows())
    if REVIEWED.exists():
        reviewed = read(REVIEWED)
        reviewed_keys = {(r["brand"], norm(r["model"]), r["modelYear"], trim_key(r["trim"])) for r in reviewed}
        catalog = [r for r in catalog if (r["brand"], norm(r["model"]), r.get("modelYear"), trim_key(r.get("trim"))) not in reviewed_keys]
        catalog.extend(reviewed)
    write(CATALOG, catalog)
    write(REPORT, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.refresh:
        refresh()
