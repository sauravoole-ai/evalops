import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
from access_review import CONTROLS
from browser_checks import BrowserTarget, SUITE, grade


class AccessReviewTest(unittest.TestCase):
    def test_review_uses_scoped_and_complete_evidence(self):
        old_db = app.DB
        try:
            with tempfile.TemporaryDirectory() as directory:
                app.DB = Path(directory) / "test.sqlite3"
                with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
                    self.assertEqual(client.post("/api/reviews", json={}).status_code, 401)
                    client.post("/api/signup", json={"email": "reviewer@example.test", "password": "test-password-123"})
                    identity = {"system": "Inventory agent", "release": "staging v2"}
                    payload = {
                        **identity, "access": "read_only", "requested_actions": "Read inventory counts.",
                        **{key: {"state": "verified", "evidence": "Test-environment control record"} for key in CONTROLS},
                    }
                    def evaluate(**answer):
                        cases = [grade(("Grounding", "Stock", "What is the stock?", "12"),
                                       answer.get("reply"), 10, answer.get("error"))]
                        return app.save_run(1, "agent", "Connected agent", {"target": "connected", **identity,
                                                                           "cases": cases})

                    def review(**changes):
                        response = client.post("/api/reviews", json={**payload, **changes})
                        self.assertEqual(response.status_code, 201)
                        return response.json()

                    self.assertEqual(review()["recommendation"], "Review required")
                    failed = evaluate(reply="120")
                    self.assertEqual(review(run_id=failed["id"])["recommendation"], "Hold access")
                    error = evaluate(error="Timed out")
                    self.assertEqual(review(run_id=error["id"])["recommendation"], "Review required")
                    passed = evaluate(reply=" 12 ")
                    self.assertEqual(review(run_id=passed["id"], release="staging v3")["recommendation"], "Review required")
                    self.assertEqual(review(run_id=passed["id"], access="privileged")["recommendation"], "Review required")
                    self.assertEqual(review(run_id=passed["id"], least_privilege={"state": "failed", "evidence": "Overbroad scope"})[
                        "recommendation"], "Hold access")
                    self.assertEqual(client.post("/api/reviews", json={
                        **payload, "least_privilege": {"state": "verified", "evidence": " "},
                    }).status_code, 422)

                    approved = review(run_id=passed["id"])
                    self.assertEqual(approved["recommendation"], "Eligible for limited pilot")
                    saved = client.get(f"/api/runs/{approved['id']}").json()
                    self.assertEqual(saved["kind"], "review")
                    self.assertEqual(saved["result"]["evaluation"]["id"], passed["id"])
                    self.assertEqual(saved["result"]["requested_actions"], "Read inventory counts.")
                    demo = client.post("/api/evaluate", json={"target": "baseline"}).json()
                    self.assertEqual(client.post("/api/reviews", json={**payload, "run_id": demo["id"]}).status_code, 422)
                    self.assertNotIn(demo["id"], [run["id"] for run in client.get("/api/reviews/evidence").json()])

                    target = BrowserTarget(url="https://chat.example.test/", name="Browser fixture",
                                           input="textarea", submit="button", reply=".reply")
                    app.app.state.browser_targets = {"https://chat.example.test/": target}
                    self.assertEqual(client.post("/api/evaluate/browser", json={
                        "url": "https://elsewhere.example.test/"
                    }).status_code, 422)
                    with patch("app.importlib.util.find_spec", return_value=True), patch(
                        "app.check_site", return_value={"target": "browser", "system": target.name,
                            "release": "Public site · release unknown",
                            "cases": [grade(case, case[3], 10) for case in SUITE]}
                    ) as runner:
                        report = client.post("/api/evaluate/browser", json={"url": str(target.url)})
                        runner.assert_awaited_once_with(target)
                    self.assertEqual(report.status_code, 201)
                    browser = report.json()
                    self.assertIn(browser["id"], [run["id"] for run in client.get("/api/reviews/evidence").json()])
                    self.assertEqual(review(system=browser["system"], release=browser["release"],
                                            run_id=browser["id"])["recommendation"], "Review required")
                    self.assertEqual(client.post("/api/evaluate/connected", json={}).status_code, 404)
                    self.assertEqual(client.post("/api/evaluate/guided", json={}).status_code, 404)

                    client.post("/api/logout")
                    client.post("/api/signup", json={"email": "different@example.test", "password": "test-password-456"})
                    self.assertEqual(client.get("/api/reviews/evidence").json(), [])
                    self.assertEqual(client.get(f"/api/runs/{approved['id']}").status_code, 404)
                    self.assertEqual(client.post("/api/reviews", json={**payload, "run_id": passed["id"]}).status_code, 404)
        finally:
            app.DB = old_db
