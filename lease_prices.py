"""Extract a price explicitly stated in the individual official lease terms."""
import re


def lease_price(text):
    text = text or ""
    patterns = (
        ("Lease MSRP", r"\bMSRP\s*(?:of|:|is)?\s*\$([\d,]+(?:\.\d{2})?)"),
        ("Lease MSRP", r"\$([\d,]+(?:\.\d{2})?)\s+MSRP\b"),
        ("Lease SRP", r"\bTotal SRP\s*(?:of|:|is)?\s*\$([\d,]+(?:\.\d{2})?)"),
    )
    found = set()
    for label, pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            amount = float(match.group(1).replace(",", ""))
            if amount >= 1000:
                found.add((label, amount))
    if len(found) != 1:
        return {}
    label, amount = found.pop()
    note = None
    if re.search(r"\bMSRP\b[^.;]{0,65}\bincludes?\s+destination", text, re.I):
        note = "Includes destination"
    elif re.search(r"\bMSRP\s*(?:of|:|is)?\s*\$[\d,.]+\s+plus\s+\$[\d,.]+\s+destination", text, re.I):
        note = "Destination charge is additional"
    return {"leasePriceUsd": amount, "leasePriceLabel": label, "leasePriceNote": note}


def apply_lease_price(record, text):
    if record.get("offerType") == "lease":
        record.update(lease_price(text))
