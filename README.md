# DealFinder reviewed feed

The publisher reads only manually reviewed facts. It does not fetch manufacturer websites or bypass access restrictions. GitHub Actions builds and deploys the approved feed on changes and once daily. The daily run removes expired offers and approvals. No API keys or private permission documents belong in this public repository.

## Review and publish

1. Obtain permission covering commercial consumer-app display and redistribution of the specific data. Retain the evidence privately. Verify the source, dates, trim, drivetrain, eligibility, ZIP scope, fees, exclusions and required advertising disclosures. A public webpage or a link does not grant permission.
2. Prepare a JSON array privately using the field names in `publish_reviewed.py` (`OFFER_FIELDS` or `TRIM_FIELDS`). Write short factual summaries in your own words. Do not copy descriptions or full terms. Do not put unapproved candidates in this repository.
3. For leases, confirm the payment count, term, amount due, first-payment inclusion and security-deposit status. Include material conditions in `conditionsSummary`. For each offer, use the official HTTPS listing or detail URL and an actual `snapshotDate` and `expiresOn`. Omit `coverageRegionId` unless the entire region has been verified. Never infer all ZIPs from a single ZIP.
4. Fingerprint the private file with `python3 publish_reviewed.py --fingerprint offers --hash-file /path/to/reviewed.json` (use `trims` for prices). Each line corresponds to a row in order.
5. Copy only authorized rows to `reviewed-offers.json` or `reviewed-trims.json`. Add each hash under `offers` or `trims` in `publication-approvals.json`. Include `authorizedForPublicApp: true`, `termsReviewed: true`, `rightsReference` (a nonconfidential reference), `reviewedOn`, `reviewValidUntil` and `rightsValidUntil` as YYYY-MM-DD dates. For regional coverage also set `regionalCoverageReviewed: true` only after confirming it.
6. Run `python3 -m unittest -v test_publish_reviewed.py` and `python3 publish_reviewed.py --output-dir /tmp/dealfinder-preview`. Review the output before committing the reviewed inputs and approvals to GitHub. The workflow deploys to Pages automatically.

Any change to a row changes its fingerprint and requires a fresh approval. Expired approvals are excluded. Missing approvals and invalid rows block the build. Revocation requires removing the approved row or updating the input and approval records, then redeploying. Public Git history may retain earlier content. Never put confidential evidence in these files.

The publisher links MSRP only when a separately approved trim row matches brand, model, year, trim and any specified drivetrain. It does not use lease example MSRP. Add new official domains to the host allowlist only after checking ownership and permission. A URL check and a short-field limit cannot verify rights or legal compliance.

## Optional local review helper

From this directory, run `EDITOR=nano python3 stage_review.py --kind offers --input ../review-workspace/offer-candidates.json --index 1 --output-dir ../review-workspace/staged`. This opens the selected candidate for editing and asks for explicit confirmation of permission and terms. The candidate is a draft and is not evidence of permission. Use `--kind trims` with a separate private trim array for MSRP. The helper writes reviewed files into a private staging directory. It does not upload or approve anything automatically. Copy the staged files into the public feed repository only after checking their contents. Start from the latest repository inputs to avoid overwriting other approvals.

## App and deployment

The app reads `/feed/offers.json`, `/feed/trims.json` and `/feed/zip-coverage.json`. It refreshes on launch and on pull-to-refresh. It rejects older unapproved snapshots and hides expired offers. An empty approved feed is valid.

This checkout starts with no approved rows. Existing historical data has not been granted publication permission by this project. Keep private review material outside the public repository. The previous collectors are no longer run by the workflow.

Review lease and finance advertising disclosures with qualified counsel before release. See the FTC's [consumer lease advertising guidance](https://www.ftc.gov/business-guidance/resources/advertising-consumer-leases). Links alone may not satisfy required disclosures.
