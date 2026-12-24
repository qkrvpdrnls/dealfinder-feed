#!/usr/bin/env python3
"""Link only official trim starting prices to offers."""
import argparse
from collections import defaultdict
from datetime import date
from collect_trim_msrp import CATALOG, OFFERS, REPORT, norm, trim_key, read, write, refresh


def drive(value):
    import re
    m = re.search(r"\b(AWD|FWD|RWD|4WD|2WD)\b", value or "", re.I)
    return m.group(1).upper() if m else ""


def link(offers, catalog):
    index = defaultdict(list)
    for row in catalog:
        if row.get("msrpLabel") not in ("Starting MSRP", "Base MSRP", "Trim base MSRP"):
            continue
        index[(norm(row["brand"]), norm(row["model"]), row.get("modelYear"), trim_key(row.get("trim")))].append(row)

    def find(offer, model, trim):
        matches = index.get((norm(offer["brand"]), norm(model), offer["modelYear"], trim_key(trim)), [])
        offered_drive = drive(offer.get("drivetrain")) or drive(trim)
        toyota_fwd = {"prius", "corolla", "corollahybrid", "grandhighlanderhybrid"}
        toyota_awd = {"c-hr", "corollacrosshybrid"}
        if offer["brand"] == "Toyota":
            if offered_drive == "2WD" and norm(model) in toyota_fwd:
                offered_drive = "FWD"
            if offered_drive == "4WD" and norm(model) in {norm(x) for x in toyota_awd}:
                offered_drive = "AWD"
        if offered_drive:
            matches = [r for r in matches if not drive(r.get("variant")) or drive(r.get("variant")) == offered_drive]
        elif len({drive(r.get("variant")) for r in matches if drive(r.get("variant"))}) > 1:
            return None
        if len({r.get("baseMsrpUsd") for r in matches if r.get("baseMsrpUsd")}) != 1:
            return None
        return next(r for r in matches if r.get("baseMsrpUsd"))

    count = 0
    for offer in offers:
        for field in ("leasePriceUsd", "leasePriceLabel", "leasePriceNote"):
            offer.pop(field, None)
        for field in ("linkedMsrpUsd", "linkedMsrpLabel", "linkedMsrpSource", "linkedMsrpCheckedOn", "linkedTrimMsrps", "linkedMsrpNote"):
            offer[field] = None
        model, trim = offer.get("model"), offer.get("trim")
        if offer.get("brand") == "Kia" and not trim and model and model.startswith("Niro "):
            model, trim = "Niro", model[5:]
        if not trim or not offer.get("modelYear"):
            continue
        trims = [t.strip() for t in trim.split(",") if t.strip()]
        if len(trims) > 1:
            found = [find(offer, model, t) for t in trims]
            if all(found):
                offer["linkedTrimMsrps"] = [{"trim": t, "msrpUsd": r["baseMsrpUsd"]} for t, r in zip(trims, found)]
                offer["linkedMsrpSource"] = found[0].get("source")
                offer["linkedMsrpCheckedOn"] = found[0].get("snapshotDate")
                count += 1
            continue
        row = find(offer, model, trim)
        if not row:
            continue
        offer.update(linkedMsrpUsd=row["baseMsrpUsd"], linkedMsrpLabel="Starting MSRP",
                     linkedMsrpSource=row.get("source"), linkedMsrpCheckedOn=row.get("snapshotDate"))
        if "2-row configuration" in (row.get("reviewFlag") or ""):
            offer["linkedMsrpNote"] = row["reviewFlag"]
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annual", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.force:
        refresh()
    elif args.annual and not REPORT.exists():
        refresh()
    elif args.annual:
        report = read(REPORT)
        if not str(report.get("_meta", {}).get("checkedOn", "")).startswith(str(date.today().year)):
            refresh()
    offers = read(OFFERS)
    count = link(offers, read(CATALOG))
    write(OFFERS, offers)
    print(f"Linked official trim MSRP to {count} of {len(offers)} offers.")


if __name__ == "__main__":
    main()
