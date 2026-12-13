#!/usr/bin/env python3
"""Collect visible offer-card text from official OEM pages for review.

This intentionally writes source observations, not offers.json. The OEM pages
have different and changing presentation formats; publishing parsed prices
without an independently validated mapping could silently misstate a deal.
"""

from __future__ import annotations

import hashlib
import asyncio
import json
import re
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "source-observations.json"
SOURCES = [
    {
        "brand": "Toyota",
        "region": "Toyota NorCal dealer region",
        "verifiedZips": ["94103"],
        "url": "https://www.toyota.com/norcal/deals-incentives/?zipcode=94103",
    },
    *[
        {
            "brand": "Honda",
            "region": "Honda Bay Area",
            "verifiedZips": [zip_code],
            "url": f"https://automobiles.honda.com/tools/current-offers?zipcode={zip_code}",
        }
        for zip_code in ("94103", "95112", "94590")
    ],
]


class VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            value = re.sub(r"\s+", " ", data).strip()
            if value:
                self.parts.append(value)


def fetch(source: dict[str, object]) -> dict[str, object]:
    url = str(source["url"])
    # Identify this collector honestly; if an OEM declines access, report it.
    host = urlparse(url).hostname or "unknown"
    request = Request(
        url,
        headers={
            "User-Agent": f"DealFinderOfferMonitor/1.0 (+https://github.com/qkrvpdrnls/dealfinder-feed; contact via repository issues)",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.8",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read(12_000_000)
            charset = response.headers.get_content_charset() or "utf-8"
        parser = VisibleText()
        parser.feed(raw.decode(charset, errors="replace"))
        text = " ".join(parser.parts).casefold()
        markers = ("lease", "apr", "cash", "offer") if source["brand"] == "Toyota" else ("current offers", "lease", "finance", "see all offers")
        if sum(marker in text for marker in markers) < 2:
            return {
                **source,
                "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "unrecognized-page",
                "httpStatus": 200,
                "host": host,
                "contentSha256": hashlib.sha256(raw).hexdigest(),
                "visibleText": [],
                "error": "The page loaded, but expected official offer markers were not found.",
            }
        return {
            **source,
            "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "fetched",
            "httpStatus": 200,
            "host": host,
            "contentSha256": hashlib.sha256(raw).hexdigest(),
            "visibleText": parser.parts,
            "error": None,
        }
    except HTTPError as exc:
        status, reason = exc.code, str(exc.reason)
    except (URLError, TimeoutError, OSError) as exc:
        status, reason = None, str(exc)
    return {
        **source,
        "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "blocked" if status in {401, 403, 429} else "unavailable",
        "httpStatus": status,
        "host": host,
        "contentSha256": None,
        "visibleText": [],
        "error": reason,
    }


async def fetch_honda_in_browser(source: dict[str, object], browser) -> dict[str, object]:
    """Load Honda's client-rendered offers through a regular Chromium page."""
    url = str(source["url"])
    host = urlparse(url).hostname or "unknown"
    page = await browser.new_page(locale="en-US")
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        status = response.status if response else None
        # Honda puts a ZIP/location gate over this client-rendered page. The
        # URL supplies the ZIP; opening the gate reveals the public offer list.
        gate = page.get_by_role("button", name=re.compile("zipgate|zip code|edit zipcode", re.I))
        if await gate.count():
            await gate.first.click(timeout=10_000)
        await page.get_by_text("CURRENT OFFERS", exact=False).wait_for(state="visible", timeout=30_000)
        await page.locator("body").get_by_text("CR-V", exact=True).wait_for(state="visible", timeout=30_000)
        visible = await page.locator("body").inner_text(timeout=20_000)
        if not re.search(r"\b(?:Lease|Finance|Special Program)\b", visible, re.I):
            raise RuntimeError("Honda page loaded without visible offer cards")
        parts = [re.sub(r"\s+", " ", line).strip() for line in visible.splitlines() if line.strip()]
        encoded = visible.encode("utf-8")
        return {
            **source,
            "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "fetched",
            "httpStatus": status,
            "host": host,
            "contentSha256": hashlib.sha256(encoded).hexdigest(),
            "visibleText": parts,
            "error": None,
        }
    except Exception as exc:
        return {
            **source,
            "checkedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "blocked" if "403" in str(exc) or "forbidden" in str(exc).lower() else "unavailable",
            "httpStatus": locals().get("status"),
            "host": host,
            "contentSha256": None,
            "visibleText": [],
            "error": str(exc)[:400],
        }
    finally:
        await page.close()


def main() -> int:
    async def collect_all() -> list[dict[str, object]]:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            observations = []
            for source in SOURCES:
                if source["brand"] == "Honda":
                    observations.append(await fetch_honda_in_browser(source, browser))
                else:
                    observations.append(fetch(source))
                await asyncio.sleep(2)
            await browser.close()
        return observations

    observations = asyncio.run(collect_all())
    payload = {
        "schemaVersion": 1,
        "collectedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Source observations for review only. These are not parsed offer records and are not published as app data.",
        "sources": observations,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in observations:
        print(f"{item['brand']}: {item['status']} (HTTP {item['httpStatus']}) — {item['url']}")
    # The observation record may contain a partial run; it never replaces offers.json.
    if not any(item["status"] == "fetched" for item in observations):
        print("No official source was reachable; existing offers.json was left untouched.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
