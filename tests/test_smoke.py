import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import app


class WorkspaceTest(unittest.TestCase):
    def test_bundled_classifier_preserves_signals_on_small_images(self):
        old_db, old_model = app.DB, app.MODEL
        try:
            with tempfile.TemporaryDirectory() as directory:
                app.DB = Path(directory) / "test.sqlite3"
                app.MODEL = app.BASELINE_MODEL
                with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
                    client.post("/api/signup", json={
                        "email": "image-review@example.test", "password": "test-password-123",
                    })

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
                    self.assertEqual(small["fft"]["side"], 96)
                    self.assertEqual(len(small["fft"]["grayscale"]), 4 * 96 * 96 // 3)
                    saved = client.get(f"/api/runs/{small['id']}").json()["result"]
                    self.assertEqual(saved["score_min_short_edge"], 128)
                    self.assertNotIn("fft", saved)

                    boundary = upload(128, 480)
                    self.assertIsNone(boundary["score_min_short_edge"])
                    self.assertIsNotNone(boundary["score"])
        finally:
            app.DB, app.MODEL = old_db, old_model

    def test_diagnostics_save_to_the_right_account(self):
        old_db, old_model = app.DB, app.MODEL
        try:
            with tempfile.TemporaryDirectory() as directory:
                app.DB = Path(directory) / "test.sqlite3"
                app.MODEL = Path(directory) / "missing-model.json"
                with TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client:
                    self.assertEqual(client.get("/").status_code, 200)
                    self.assertEqual(client.get("/api/runs").status_code, 401)
                    self.assertEqual(client.post("/api/signup", headers={"Origin": "https://different.example"},
                                                 json={}).status_code, 403)
                    first = {"email": "first@example.test", "password": "test-password-123"}
                    self.assertEqual(client.post("/api/signup", json=first).status_code, 201)
                    baseline = client.post("/api/evaluate", json={"target": "baseline"}).json()
                    self.assertEqual((baseline["passed"], baseline["total"]), (12, 12))
                    regression = client.post("/api/evaluate", json={"target": "regression"}).json()
                    self.assertEqual((regression["passed"], regression["total"]), (8, 12))
                    self.assertEqual(regression["comparison"]["reference_run_id"], baseline["id"])
                    self.assertEqual(len(regression["comparison"]["regressions"]), 4)
                    self.assertEqual(client.post("/api/image", content=b"not an image").status_code, 422)
                    with io.BytesIO() as image_buffer:
                        Image.new("RGB", (96, 96), color="gray").save(image_buffer, "PNG")
                        response = client.post("/api/image?name=sample.png", content=image_buffer.getvalue())
                    self.assertEqual(response.status_code, 200)
                    image = response.json()
                    self.assertEqual(image["verdict"], "Inconclusive")
                    self.assertIsNone(image["score"])
                    self.assertEqual(len(image["features"]), 10)
                    self.assertEqual(len(client.get("/api/runs").json()), 3)
                    self.assertEqual(client.post("/api/logout").status_code, 204)
                    self.assertEqual(client.get("/api/runs").status_code, 401)
                    self.assertEqual(client.post("/api/signup", json={
                        "email": "other@example.test", "password": "test-password-456"
                    }).status_code, 201)
                    self.assertEqual(client.get("/api/runs").json(), [])
                    self.assertEqual(client.get(f"/api/runs/{image['id']}").status_code, 404)
                    client.post("/api/logout")
                    self.assertEqual(client.post("/api/login", json=first).status_code, 200)
                    self.assertEqual(client.get(f"/api/runs/{image['id']}").status_code, 200)
        finally:
            app.DB, app.MODEL = old_db, old_model


if __name__ == "__main__":
    unittest.main()
