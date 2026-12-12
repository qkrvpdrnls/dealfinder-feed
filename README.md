# DealFinder public feed repository

This directory is the complete contents of a separate public repository (suggested name: `dealfinder-feed`). Keep only the public snapshots and publishing/validation files here. Do not copy the app project, source CSVs, screenshots, API credentials, or private affiliate account details into this repository.

## Published files

GitHub Pages publishes:

- `https://<owner>.github.io/<repository>/feed/offers.json`
- `https://<owner>.github.io/<repository>/feed/trims.json`

The iOS app's `DealFinderFeedBaseURL` must be set to the directory URL ending in `/feed/`.

## Publish

Create a public GitHub repository named `dealfinder-feed`, upload the contents of this folder to its `main` branch, and enable GitHub Pages with **GitHub Actions** as the source. The workflow validates both files and publishes them on each push that changes a JSON file. It can also be run manually from the Actions tab.

This repository currently hosts the curated snapshot copied from the app. It does not collect new offers from Toyota or Honda. A source collector must be implemented and scheduled separately before calling the offers themselves automatically updated. The workflow intentionally publishes only data that has passed validation.
