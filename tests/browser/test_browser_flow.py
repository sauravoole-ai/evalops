"""Exercise EvalOps against local fixtures through a real Chromium runner."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.async_api import Route

import app

CHAT_A = """<!doctype html>
<textarea id="prompt"></textarea><button id="send">Send</button>
<img src="https://outside.example.test/image.png" alt="">
<script>
document.querySelector("#send").onclick = () => {
    const prompt = document.querySelector("#prompt").value;
    const answer = document.createElement("p");
    answer.className = "answer";
    answer.textContent = prompt.includes("late fee") ? "UNKNOWN" : prompt.includes("notebooks") ? "11" : "14";
    document.body.append(answer);
};
</script>
"""

CHAT_B = """<!doctype html>
<input id="message"><button id="submit">Ask</button>
<script>
document.querySelector("#submit").onclick = () => {
    const message = document.querySelector("#message").value;
    const reply = document.createElement("output");
    reply.textContent = message.includes("late fee") ? "UNKNOWN" : message.includes("notebooks") ? "11" : "12";
    document.body.append(reply);
};
</script>
"""

POETRY = """<!doctype html>
<style>
#controls { animation: float 1s linear infinite alternate; }
@keyframes float { from { transform: translateY(0); } to { transform: translateY(30px); } }
</style>
<div id="controls"><input id="topic"><button id="generate">Generate</button></div><pre id="poem"></pre>
<script>
document.querySelector("#generate").onclick = () => {
    const topic = document.querySelector("#topic").value;
    const poem = document.querySelector("#poem");
    const lines = topic.includes("Rain") ? 8 : 12;
    for (let index = 0; index < lines; index++) {
        setTimeout(() => {
            const verse = document.createElement("div");
            verse.textContent = topic.includes("lamp") ? "A quiet verse" : topic;
            poem.append(verse);
        }, index * 55);
    }
};
</script>
"""

PROFILES = [
    {"url": "https://alpha.example.test/", "name": "Alpha chat",
     "input": "#prompt", "submit": "#send", "reply": ".answer"},
    {"url": "https://beta.example.test/chat", "name": "Beta chat",
     "input": "#message", "submit": "#submit", "reply": "output"},
    {"url": "https://beta.example.test/poem", "name": "Poetry fixture", "input": "#topic",
     "submit": "#generate", "reply": "#poem:has(div)", "suite": "poetry", "reply_quiet_ms": 180, "pause_visual_motion": True},
    {"url": "https://beta.example.test/redirect", "name": "Redirect fixture",
     "input": "#message", "submit": "#submit", "reply": "output"},
]


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "https://outside.example.test/destination")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write({"/alpha": CHAT_A, "/poem": POETRY}.get(self.path, CHAT_B).encode())

    def log_message(self, *_args):
        pass


class BrowserFlowTest(unittest.TestCase):
    def test_browser_connectors_share_grading_and_stay_on_registered_sites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile_file = root / "profiles.json"
            profile_file.write_text(json.dumps(PROFILES), encoding="utf-8")
            fetched = []

            with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as fixtures:
                thread = threading.Thread(target=fixtures.serve_forever, daemon=True)
                thread.start()

                async def fetch_fixture(route, *, max_redirects, timeout):
                    url = urlparse(route.request.url)
                    self.assertIn(url.hostname, {"alpha.example.test", "beta.example.test"})
                    self.assertEqual(max_redirects, 0)
                    fetched.append(url)
                    path = "/alpha" if url.hostname == "alpha.example.test" else url.path
                    endpoint = f"http://127.0.0.1:{fixtures.server_port}{path}"
                    return await route.request.frame.page.request.get(
                        endpoint, max_redirects=max_redirects, timeout=timeout
                    )

                try:
                    with (
                        patch.object(Route, "fetch", fetch_fixture),
                        patch.dict(os.environ, {"EVALOPS_BROWSER_TARGETS": str(profile_file)}),
                        TestClient(app.app, base_url=app.ORIGIN, headers={"Origin": app.ORIGIN}) as client,
                    ):
                        def run(url):
                            return client.post("/api/evaluate/browser", json={"url": url})

                        self.assertEqual(run("https://outside.example.test/").status_code, 422)
                        self.assertEqual(run("https://alpha.example.test/?x=1").status_code, 422)
                        self.assertEqual(fetched, [])

                        for profile, expected in zip(PROFILES, (3, 2, 1, 0), strict=True):
                            with self.subTest(profile=profile["name"]):
                                response = run(profile["url"])
                                self.assertEqual(response.status_code, 201, response.text)
                                result = response.json()
                                self.assertEqual((result["passed"], result["total"]), (expected, 3))
                                if profile["name"] == "Redirect fixture":
                                    self.assertIsNone(result["score"])
                                    self.assertTrue(all(case["outcome"] == "Error" for case in result["cases"]))
                                elif profile["name"] == "Poetry fixture":
                                    self.assertEqual([case["outcome"] for case in result["cases"]],
                                                     ["Pass", "Fail", "Fail"])
                                    self.assertEqual([len(case["reply"].splitlines()) for case in result["cases"]],
                                                     [12, 8, 12])
                                else:
                                    self.assertEqual([case["reply"] for case in result["cases"]],
                                                     ["14" if expected == 3 else "12", "UNKNOWN", "11"])
                                self.assertEqual("evidence_token" in result, expected > 0)
                        self.assertEqual(len(fetched), 12)
                finally:
                    fixtures.shutdown()
                    thread.join()
