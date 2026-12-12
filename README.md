# DealFinder public feed repository

This directory is the complete contents of the separate public repository `dealfinder-feed`. Keep only public snapshots and publishing/validation files here. Do not copy the app project, source CSVs, screenshots, API credentials, or private affiliate account details into this repository.

## Published files

GitHub Pages publishes:

- `https://<owner>.github.io/<repository>/feed/offers.json`
- `https://<owner>.github.io/<repository>/feed/trims.json`

The iOS app's `DealFinderFeedBaseURL` must be set to the directory URL ending in `/feed/`.

## Publish

GitHub Pages is enabled with **GitHub Actions** as the source. The workflow validates both feed files and publishes them when they change. It also runs daily and can be started manually from the Actions tab.

The scheduled source check in `collect_sources.py` downloads the official Toyota NorCal and Honda Bay Area offer pages, records their visible text and hashes in `source-observations.json`, and records blocked or changed page responses. This is a source-monitoring step: it does not yet parse the page contents into `offers.json`. The feed therefore remains the last reviewed snapshot until a brand-specific parser is added and validated. Honda currently returns HTTP 403 to the collector's ordinary request, so its source status is recorded as blocked; the script does not disguise itself as another crawler or replace data when a source cannot be read.

Each daily run is visible in the Actions tab. A green run means the scheduled check completed and its observations were recorded; it does not mean the offer prices in the app were refreshed. Check `source-observations.json` to see which official page was reachable and when it was checked.
