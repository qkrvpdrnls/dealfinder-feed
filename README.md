# DealFinder public feed repository

This directory is the complete contents of the separate public repository `dealfinder-feed`. Keep only public snapshots and publishing/validation files here. Do not copy the app project, source CSVs, screenshots, API credentials, or private affiliate account details into this repository.

## Published files

GitHub Pages publishes:

- `https://<owner>.github.io/<repository>/feed/offers.json`
- `https://<owner>.github.io/<repository>/feed/trims.json`

The iOS app's `DealFinderFeedBaseURL` must be set to the directory URL ending in `/feed/`.

## Publish

GitHub Pages is enabled with **GitHub Actions** as the source. The workflow validates both feed files and publishes them when they change. It also runs daily and can be started manually from the Actions tab.

The daily GitHub Actions run invokes `collect_toyota_offers.py`, which reads Toyota's official NorCal offers page for the nine ZIP codes previously checked for this region. It extracts new vehicle lease, APR, and cash offers from Toyota's server-rendered page data, preserves the full displayed descriptions and disclaimers, and replaces only Toyota rows in `offers.json`. The collector updates the feed only when all nine ZIP responses parse and pass completeness checks; otherwise it leaves the previous feed intact. It records the result in `toyota-collection-report.json`.

Honda is still source-monitored separately by `collect_sources.py`. Honda returns HTTP 403 from the GitHub Actions runner, so the script records that restriction instead of bypassing it. Honda offer rows in `offers.json` remain manually reviewed snapshots. Toyota extraction is automatic, but the page's program coverage, eligibility, and terms should still be checked before relying on an offer.

Each daily run is visible in the Actions tab. Check `toyota-collection-report.json` for ZIP coverage, parsed offer counts, and whether Toyota rows were updated. Check `source-observations.json` for Honda's latest access status. A completed Pages deployment publishes the current `offers.json` and `trims.json` snapshots.
