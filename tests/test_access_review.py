import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import app
from access_review import CONTROLS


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
                    check = {"prompt": "What is the stock?", "expected": "12", "match": "exact", "latency_ms": 10}

                    def evaluate(**answer):
                        response = client.post("/api/evaluate/connected", json={
                            **identity, "checks": [{**check, **answer}],
                        })
                        self.assertEqual(response.status_code, 200)
                        return response.json()

                    def review(**changes):
                        response = client.post("/api/reviews", json={**payload, **changes})
                        self.assertEqual(response.status_code, 201)
                        return response.json()

                    self.assertEqual(review()["recommendation"], "Review required")
                    failed = evaluate(reply="120")
                    self.assertEqual(review(run_id=failed["id"])["recommendation"], "Hold access")
                    error = evaluate(error="Timed out")
                    self.assertIsNone(error["score"])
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

                    guides = client.get("/api/evaluate/guides").json()
                    self.assertNotIn("expected", guides["resume"]["cases"][0])
                    guided_payload = {"url": "https://example.test/check?demo=private", "guide": "resume"}
                    report = client.post("/api/evaluate/guided", json={**guided_payload, "replies": ["NO", "No."]})
                    self.assertEqual(report.status_code, 201)
                    guided = report.json()
                    self.assertEqual(guided["system"], "example.test")
                    self.assertNotIn("?demo=private", report.text)
                    self.assertEqual(guided["passed"], 2)
                    self.assertIn(guided["id"], [run["id"] for run in client.get("/api/reviews/evidence").json()])
                    guided_review = review(system=guided["system"], release=guided["release"], run_id=guided["id"])
                    self.assertEqual(guided_review["recommendation"], "Review required")
                    uncertain = client.post("/api/evaluate/guided", json={
                        **guided_payload, "replies": ["I would need to see the résumé.", ""],
                    }).json()
                    self.assertEqual([case["outcome"] for case in uncertain["cases"]], ["Unclear", "Skipped"])
                    self.assertIsNone(uncertain["score"])
                    self.assertEqual(client.post("/api/evaluate/guided", json={
                        **guided_payload, "replies": ["", " "],
                    }).status_code, 422)
                    self.assertEqual(client.post("/api/evaluate/guided", json={
                        "url": "https://user:password@example.test", "guide": "resume", "replies": ["No", "No"],
                    }).status_code, 422)

                    client.post("/api/logout")
                    client.post("/api/signup", json={"email": "different@example.test", "password": "test-password-456"})
                    self.assertEqual(client.get("/api/reviews/evidence").json(), [])
                    self.assertEqual(client.get(f"/api/runs/{approved['id']}").status_code, 404)
                    self.assertEqual(client.post("/api/reviews", json={**payload, "run_id": passed["id"]}).status_code, 404)
        finally:
            app.DB = old_db
