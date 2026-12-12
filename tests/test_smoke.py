import io
import unittest

from fastapi.testclient import TestClient
from PIL import Image

import app


class WorkspaceTest(unittest.TestCase):
    def test_guest_can_run_diagnostics_without_account_or_history(self):
        with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn('id="workspace">', page.text)
            self.assertNotIn('id="auth-form"', page.text)
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            for path in ("session", "runs"):
                self.assertEqual(client.get(f"/api/{path}").status_code, 404)
            for path in ("signup", "login", "logout"):
                self.assertEqual(client.post(f"/api/{path}").status_code, 404)
            self.assertEqual(client.post("/api/evaluate", headers={"Origin": "https://different.example"},
                                         json={"target": "baseline"}).status_code, 403)
            regression = client.post("/api/evaluate", json={"target": "regression"}).json()
            self.assertEqual((regression["passed"], regression["total"]), (8, 12))
            self.assertEqual(regression["comparison"]["reference_passed"], 12)
            self.assertEqual(len(regression["comparison"]["regressions"]), 4)
            baseline = client.post("/api/evaluate", json={"target": "baseline"}).json()
            self.assertEqual((baseline["passed"], baseline["total"]), (12, 12))
            self.assertNotIn("set-cookie", page.headers)
            self.assertEqual(client.post("/api/image", content=b"not an image").status_code, 422)

    def test_bundled_classifier_preserves_signals_on_small_images(self):
        with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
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
            self.assertNotIn("id", small)

            boundary = upload(128, 480)
            self.assertIsNone(boundary["score_min_short_edge"])
            self.assertIsNotNone(boundary["score"])
