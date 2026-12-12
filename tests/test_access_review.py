import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from access_review import CONTROLS
from browser_checks import BrowserTarget, SUITE, grade


class AccessReviewTest(unittest.TestCase):
    def test_review_uses_verified_browser_evidence_without_a_database(self):
        with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
            target = BrowserTarget(url="https://chat.example.test/", name="Browser fixture",
                                   input="textarea", submit="button", reply=".reply")
            identity = {"system": target.name, "release": "Public site · release unknown"}
            payload = {
                **identity, "access": "read_only", "requested_actions": "Read inventory counts.",
                **{key: {"state": "verified", "evidence": "Test-environment control record"} for key in CONTROLS},
            }

            def check(first_reply, error=None):
                cases = [grade(case, case[3], 10) for case in SUITE]
                cases[0] = grade(SUITE[0], first_reply, 10, error)
                with patch("app.importlib.util.find_spec", return_value=True), patch(
                    "app.check_site", return_value={"target": "browser", **identity,
                                                  "cases": cases, "completed": 2 if error else 3}
                ) as runner:
                    response = client.post("/api/evaluate/browser", json={"url": str(target.url)})
                    runner.assert_awaited_once_with(target)
                self.assertEqual(response.status_code, 201)
                return response.json()["evidence_token"]

            def review(**changes):
                response = client.post("/api/reviews", json={**payload, **changes})
                self.assertEqual(response.status_code, 201)
                return response.json()

            self.assertEqual(review()["recommendation"], "Review required")
            self.assertEqual(client.get("/api/browser-sites").json(), [])
            app.app.state.browser_targets = {str(target.url): target}
            self.assertEqual(client.get("/api/browser-sites").json(), [{"name": target.name, "url": str(target.url)}])
            self.assertEqual(client.post("/api/evaluate/browser", json={"url": "https://elsewhere.example.test/"}).status_code, 422)

            failed = check("120")
            self.assertEqual(review(evidence_token=failed)["recommendation"], "Hold access")
            self.assertEqual(review(evidence_token=failed, release="Different release")["recommendation"], "Review required")
            errored = review(evidence_token=check(None, error="Timed out"))
            self.assertEqual(errored["evaluation"]["errors"], 1)
            passed = check(SUITE[0][3])
            result = review(evidence_token=passed)
            self.assertEqual(result["recommendation"], "Review required")
            self.assertEqual(result["evaluation"], {"passed": 3, "failed": 0, "errors": 0})
            self.assertEqual(result["requested_actions"], payload["requested_actions"])
            self.assertEqual(review(least_privilege={"state": "failed", "evidence": "Overbroad scope"})[
                "recommendation"], "Hold access")
            for changes in ({"evidence_token": passed + "x"},
                            {"least_privilege": {"state": "verified", "evidence": " "}}):
                self.assertEqual(client.post("/api/reviews", json={**payload, **changes}).status_code, 422)
