import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import app


PAYLOAD = {
    "mode": "response",
    "task": "Private task",
    "reference": "Private reference marker",
    "candidates": [{"name": "Private candidate label", "text": "Private input marker"},
                   {"name": "Other", "text": "42"}],
    "rules": [{"criterion": "correctness", "match": "exact", "expected": ["42", "Private expected marker"]}],
}


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "DATABASE_URL": "", "EVALOPS_DB_PATH": str(Path(directory) / "reports.sqlite3"),
            "EVALOPS_REQUIRE_POSTGRES": "0",
        }))

    def client(self):
        return TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN})

    def test_history_survives_restart_and_is_scoped_and_minimized(self):
        with self.client() as first:
            self.assertEqual(first.get("/healthz").json(), {"status": "ok"})
            page = first.get("/")
            self.assertIn("HttpOnly", page.headers["set-cookie"])
            self.assertIn("SameSite=strict", page.headers["set-cookie"])
            self.assertIn("An AI Agent Evaluation and Reliability Framework", page.text)
            self.assertEqual(first.get("/api/history").json(), [])
            self.assertEqual(first.post("/api/evaluations", json=PAYLOAD, headers={
                "Origin": "https://different.example",
            }).status_code, 403)
            report = first.post("/api/evaluations", json=PAYLOAD)
            self.assertEqual(report.status_code, 200)
            report_id = report.json()["id"]
            self.assertTrue(report_id)
            self.assertEqual(len(report.json()["report"]["results"]), 2)
            self.assertIn("Private input marker", report.text)
            self.assertIn("Private expected marker", report.text)
            cookies = first.cookies
            with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as second:
                second.get("/")
                self.assertEqual(second.get("/api/history").json(), [])
                self.assertEqual(second.get(f"/api/history/{report_id}").status_code, 404)
                self.assertEqual(second.delete("/api/history").status_code, 204)
            saved = first.get(f"/api/history/{report_id}")
            self.assertEqual(saved.status_code, 200)
            self.assertNotIn("Private", saved.text)
        with self.client() as restarted:
            restarted.cookies.update(cookies)
            self.assertEqual(restarted.get("/api/history").json()[0]["id"], report_id)
            self.assertEqual(restarted.delete("/api/history").status_code, 204)
            self.assertEqual(restarted.get("/api/history").json(), [])

    def test_opt_out_and_bad_input(self):
        with self.client() as client:
            result = client.post("/api/evaluations", json={**PAYLOAD, "save": False})
            self.assertEqual(result.status_code, 200)
            self.assertIsNone(result.json()["id"])
            self.assertEqual(client.get("/api/history").json(), [])
            self.assertEqual(client.post("/api/evaluations", content=b"x" * 160001).status_code, 413)
            self.assertEqual(client.post("/api/evaluations", json={"mode": "invalid"}).status_code, 422)
            self.assertEqual(client.post("/api/evaluate/browser", json={}).status_code, 404)

    def test_media_small_image_cutoff_and_trained_classifier(self):
        with self.client() as client:
            def upload(width, height):
                buffer = io.BytesIO()
                Image.new("RGB", (width, height), color="gray").save(buffer, "PNG")
                response = client.post("/api/image?name=sample.png", content=buffer.getvalue())
                self.assertEqual(response.status_code, 200)
                return response.json()

            small = upload(480, 96)
            self.assertEqual((small["width"], small["height"]), (480, 96))
            self.assertEqual(small["score_min_short_edge"], 128)
            self.assertIsNone(small["score"])
            self.assertEqual(small["verdict"], "Inconclusive")
            self.assertEqual(len(small["features"]), 10)
            boundary = upload(128, 480)
            self.assertIsNone(boundary["score_min_short_edge"])
            self.assertIsNotNone(boundary["score"])
            self.assertEqual(client.post("/api/image", content=b"not an image").status_code, 422)
