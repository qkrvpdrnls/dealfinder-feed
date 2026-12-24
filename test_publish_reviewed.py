import copy
import unittest
from datetime import date

from publish_reviewed import build, fingerprint

TODAY = date(2026, 12, 25)
COVERAGE = {"regionId": "bay", "zipToCounties": {"94103": ["San Francisco"]}}
OFFER = {
    "snapshotDate": "2026-12-24", "brand": "Toyota", "region": "Test region",
    "model": "Test model", "modelYear": 2027, "trim": "Test trim",
    "offerType": "lease", "monthlyUsd": 300, "termMonths": 36,
    "dueAtSigningUsd": 3000, "paymentCount": 36, "firstPaymentIncluded": True,
    "securityDepositRequired": False, "conditionsSummary": "Qualified lessees; taxes and fees extra.",
    "expiresOn": "2027-01-04", "verifiedZips": ["94103"], "coverageRegionId": "bay",
    "sourceUrl": "https://www.toyota.com/norcal/deals-incentives/"
}
APPROVAL = {
    "authorizedForPublicApp": True, "termsReviewed": True, "regionalCoverageReviewed": True,
    "rightsReference": "test permission", "reviewedOn": "2026-12-24",
    "reviewValidUntil": "2027-01-03", "rightsValidUntil": "2027-12-31"
}


def run_build(offer=None, approval=None, today=TODAY):
    offer = copy.deepcopy(offer or OFFER)
    approvals = {"offers": {fingerprint("offers", offer): approval or APPROVAL}, "trims": {}}
    return build({"offers": [offer], "trims": []}, approvals, COVERAGE, today)


class PublisherTests(unittest.TestCase):
    def test_approved(self):
        result = run_build()["offers"][0]
        self.assertTrue(result["publicationApproved"])
        self.assertEqual(result["publicationValidUntil"], "2027-01-03")

    def test_missing_approval(self):
        with self.assertRaises(ValueError):
            build({"offers": [OFFER], "trims": []}, {"offers": {}, "trims": {}}, COVERAGE, TODAY)

    def test_changed_content_needs_new_approval(self):
        changed = {**OFFER, "monthlyUsd": 301}
        with self.assertRaises(ValueError):
            build({"offers": [changed], "trims": []},
                  {"offers": {fingerprint("offers", OFFER): APPROVAL}, "trims": {}}, COVERAGE, TODAY)

    def test_expired_review_removed(self):
        self.assertEqual(run_build(today=date(2027, 1, 4))["offers"], [])

    def test_expired_offer_removed(self):
        self.assertEqual(run_build(today=date(2027, 1, 5))["offers"], [])

    def test_prose_and_unofficial_links_rejected(self):
        for changes in ({"notes": "full text"}, {"sourceUrl": "https://example.com/offer"},
                        {"securityDepositRequired": None}, {"firstPaymentIncluded": None}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                run_build({**OFFER, **changes})

    def test_malformed_swift_fields_rejected(self):
        for changes in ({"modelYear": "2027"}, {"appliesModelYears": ["2027"]},
                        {"aprTiers": [{"aprPct": 1, "termMin": "12", "termMax": 24}]},
                        {"aprTiers": [{"aprPct": 1, "termMin": 12, "termMax": 24, "notes": "text"}]},
                        {"expiresOn": "20270104"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                run_build({**OFFER, **changes})

    def test_regional_review_required(self):
        with self.assertRaises(ValueError):
            run_build(approval={**APPROVAL, "regionalCoverageReviewed": False})

    def test_zero_apr(self):
        finance = {**OFFER, "offerType": "finance", "aprPct": 0}
        self.assertEqual(run_build(finance)["offers"][0]["aprPct"], 0)

    def test_empty_feed(self):
        self.assertEqual(build({"offers": [], "trims": []}, {"offers": {}, "trims": {}}, COVERAGE, TODAY),
                         {"offers": [], "trims": []})


if __name__ == "__main__":
    unittest.main()
