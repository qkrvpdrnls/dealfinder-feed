# DealFinder public feed repository

This directory is the complete contents of the separate public repository `dealfinder-feed`. Keep only public snapshots and publishing/validation files here. Do not copy the app project, source CSVs, screenshots, API credentials, or private affiliate account details into this repository.

## Published files

GitHub Pages publishes:

- `https://<owner>.github.io/<repository>/feed/offers.json`
- `https://<owner>.github.io/<repository>/feed/trims.json`
- `https://<owner>.github.io/<repository>/feed/zip-coverage.json`

The iOS app's `DealFinderFeedBaseURL` must be set to the directory URL ending in `/feed/`.

## Publish

GitHub Pages is enabled with **GitHub Actions** as the source. The workflow validates both feed files and publishes them when they change. It also runs daily and can be started manually from the Actions tab.

The daily GitHub Actions run invokes `collect_toyota_offers.py`, which reads Toyota's official NorCal offers page for the nine representative ZIP codes previously checked for this region. It extracts new vehicle lease, APR, and cash offers from Toyota's server-rendered page data, preserves the full displayed descriptions and disclaimers, and replaces only Toyota rows in `offers.json`. The collector updates Toyota rows only when all nine ZIP responses parse and pass completeness checks. It records the result in `toyota-collection-report.json`.

The same workflow invokes `collect_mazda_hyundai_kia.py`. It reads Mazda's official ZIP incentive JSON, Hyundai's official featured-offer JSON service, and Kia's rendered official offers page. Mazda and Hyundai are parsed directly; Kia uses Playwright Chromium because its result page renders offers in the browser. Each brand's rows are replaced independently only after all nine representative ZIPs return recognized, sufficiently complete offer data. A failed source/parser run preserves that brand's previous rows and is recorded in `additional-collection-report.json`. ZIP checks do not automatically assign the nine-county coverage rule to these brands; the app can only show their offers for the ZIPs in `verifiedZips` until regional coverage is established.

`zip-coverage.json` provides one ZIP coverage rule for both Honda and Toyota. It includes 310 2020 Census ZIP Code Tabulation Areas (ZCTAs) that intersect one of Alameda, Contra Costa, Marin, Napa, San Francisco, San Mateo, Santa Clara, Solano, or Sonoma counties. It lists all counties intersected by each ZCTA, so a ZIP spanning a county line remains eligible and the app can show the boundary counties. The nine representative Toyota ZIPs and three source-checked Honda ZIPs stay in each offer's `verifiedZips` field. The iOS app uses `coverageRegionId` and the shared coverage file to decide which ZIPs can see those offers.

ZCTAs approximate postal ZIP Codes. The Census Bureau notes that some valid USPS ZIPs have no ZCTA, including some PO Box or unique delivery codes. The coverage file may therefore omit those special codes. A ZIP spanning county lines also cannot identify the exact county from the five-digit input alone. The current rule includes it when any land area intersects one of the nine counties.

Honda is still source-monitored separately by `collect_sources.py`. Honda returns HTTP 403 from the GitHub Actions runner, so the script records that restriction instead of bypassing it. Honda offer rows in `offers.json` remain manually reviewed snapshots. Toyota extraction is automatic, but the page's program coverage, eligibility, and terms should still be checked before relying on an offer.

Each daily run is visible in the Actions tab. Check `toyota-collection-report.json` for source ZIP checks, parsed offer counts, and whether Toyota rows were updated. Check `source-observations.json` for Honda's latest access status. A completed Pages deployment publishes the current `offers.json`, `trims.json`, and `zip-coverage.json` snapshots.
