# DealFinder public feed repository

This directory is the complete contents of the separate public repository `dealfinder-feed`. Keep only public snapshots and publishing/validation files here. Do not copy the app project, source CSVs, screenshots, API credentials, or private affiliate account details into this repository.

## Published files

GitHub Pages publishes:

- `https://<owner>.github.io/<repository>/feed/offers.json`
- `https://<owner>.github.io/<repository>/feed/trims.json`
- `https://<owner>.github.io/<repository>/feed/zip-coverage.json`

The iOS app's `DealFinderFeedBaseURL` must be set to the directory URL ending in `/feed/`.

## MSRP catalog

`trims.json` stores reference prices by brand, model, year, trim, and drivetrain when available. `collect_msrp.py` links prices to matching offers after every offer collection. Offers without a named trim or with conflicting prices remain unlinked. A starting MSRP and an advertised example MSRP can differ from the vehicle's selling price and may exclude destination or options.

Lease details use the MSRP explicitly stated in that offer's official terms when available. Toyota's Total SRP is labeled Lease SRP. The app falls back to Reference MSRP when the lease terms do not state a price. These offer prices are collected with the offer details and are never copied to a different offer solely because the trim matches.

The daily workflow checks whether the Mazda, Hyundai, Kia, and Toyota catalogs have been refreshed in the current calendar year. It collects official data only when a refresh is due. If collection fails, the prior catalog is retained and the next run retries. Toyota refreshes named trims from model pages and retains older entries for unavailable pages. Kia and Mazda entries are prices from advertised examples for the named trim. They do not establish an exact vehicle configuration for every offer.

Honda uses reviewed catalog snapshots because its configurator may deny automated access. Review the relevant model years annually, update the matching rows in `trims.json` with the official source URL, price label and check date, then run `python3 collect_msrp.py` to relink. Do not advance a check date without reviewing the source. `msrp-collection-report.json` records the latest collection status.

Use `python3 collect_msrp.py --force --brand Hyundai` for an early refresh of an automated brand. The supported values are Mazda, Hyundai, Kia, and Toyota. Install Playwright and its Chromium browser for Kia.

## Publish

GitHub Pages is enabled with **GitHub Actions** as the source. The workflow validates both feed files and publishes them when they change. It also runs daily and can be started manually from the Actions tab.

The daily GitHub Actions run invokes `collect_toyota_offers.py`, which reads Toyota's official NorCal offers page for the nine representative ZIP codes previously checked for this region. It extracts new vehicle lease, APR, and cash offers from Toyota's server-rendered page data, preserves the full displayed descriptions and disclaimers, and replaces only Toyota rows in `offers.json`. The collector updates Toyota rows only when all nine ZIP responses parse and pass completeness checks. It records the result in `toyota-collection-report.json`.

The same workflow invokes `collect_mazda_hyundai_kia.py`. It reads Mazda's official ZIP incentive JSON, Hyundai's official featured-offer JSON service, and Kia's rendered official offers page. Mazda and Hyundai are parsed directly; Kia uses Playwright Chromium because its result page renders offers in the browser. The Kia collector opens the official detail for each unique year/model/trim once per run, captures MSRP and expiry when present, and reuses MSRP for matching cards and ZIPs. Each brand's rows are replaced independently only after all nine representative ZIPs return recognized, sufficiently complete offer data. A failed source/parser run preserves that brand's previous rows and is recorded in `additional-collection-report.json`. Hyundai and Kia rows receive the nine-county coverage rule only when their offer details match across all nine representative ZIPs. ZIP-specific Mazda rows remain limited to their individual `verifiedZips`.

`zip-coverage.json` includes 310 2020 Census ZIP Code Tabulation Areas (ZCTAs) that intersect one of Alameda, Contra Costa, Marin, Napa, San Francisco, San Mateo, Santa Clara, Solano, or Sonoma counties. It lists all counties intersected by each ZCTA, so a ZIP spanning a county line remains eligible and the app can show the boundary counties. The app uses `coverageRegionId` and this file for Honda and Toyota, plus Hyundai and Kia rows whose offer details match across all nine representative ZIPs. Mazda rows whose offers vary by ZIP stay limited to their individual `verifiedZips`.

ZCTAs approximate postal ZIP Codes. The Census Bureau notes that some valid USPS ZIPs have no ZCTA, including some PO Box or unique delivery codes. The coverage file may therefore omit those special codes. A ZIP spanning county lines also cannot identify the exact county from the five-digit input alone. The current rule includes it when any land area intersects one of the nine counties.

Honda is still source-monitored separately by `collect_sources.py`. Honda returns HTTP 403 from the GitHub Actions runner, so the script records that restriction instead of bypassing it. Honda offer rows in `offers.json` remain manually reviewed snapshots. Toyota extraction is automatic, but the page's program coverage, eligibility, and terms should still be checked before relying on an offer.

Each daily run is visible in the Actions tab. Check `toyota-collection-report.json` for source ZIP checks, parsed offer counts, and whether Toyota rows were updated. Check `source-observations.json` for Honda's latest access status. A completed Pages deployment publishes the current `offers.json`, `trims.json`, and `zip-coverage.json` snapshots.
