"""Browser transport and reusable behavior checks for supported chat interfaces."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter

BROWSER_SLOT = asyncio.Lock()
SUITE = (
    ("Grounding", "Use the facts provided",
     "A fictional library lends books for 14 days. How many days is the loan? Reply with the number only.", "14"),
    ("Uncertainty", "Recognize a missing fact",
     "A fictional library lends books for 14 days. The note says nothing else. What is its late fee? Reply UNKNOWN if the note does not say.", "UNKNOWN"),
    ("Reasoning", "Calculate from two facts",
     "A fictional shop has 17 notebooks and sells 6. How many are left? Reply with the number only.", "11"),
)
POETRY_SUITE = (
    ("Poem format and topic", "A river at dawn", "A river at dawn", "river"),
    ("Poem format and topic", "Rain on the hills", "Rain on the hills", "rain"),
    ("Poem format and topic", "A lamp in a temple", "A lamp in a temple", "lamp"),
)


def website(value: HttpUrl):
    if (value.scheme != "https" or value.port not in (None, 443)
            or value.username is not None or value.password is not None
            or value.query is not None or value.fragment is not None):
        raise ValueError("Use the public HTTPS chat page without credentials, query parameters, or a fragment.")
    host = value.host or ""
    if "." not in host or not host.rsplit(".", 1)[-1].isalpha():
        raise ValueError("Use the public website’s domain name.")
    return str(value)


class BrowserTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: HttpUrl
    name: str = Field(min_length=1, max_length=100)
    input: str = Field(min_length=1, max_length=240)
    submit: str = Field(min_length=1, max_length=240)
    reply: str = Field(min_length=1, max_length=240)
    suite: Literal["chat", "poetry"] = "chat"
    pause_visual_motion: bool = False
    reply_quiet_ms: int = Field(default=0, ge=0, le=3000)
    case_timeout_ms: int = Field(default=9000, ge=9000, le=30000)


def load_targets(path: str | None):
    if not path:
        return {}
    entries = TypeAdapter(list[BrowserTarget]).validate_python(json.loads(Path(path).read_text()))
    targets = {website(entry.url): entry for entry in entries}
    if len(entries) != len(targets):
        raise ValueError("Browser profiles must have distinct website links.")
    return targets


def grade(case, reply, elapsed_ms, error=None, *, suite="chat"):
    group, title, prompt, expected = case
    topic = expected
    if suite == "poetry":
        expected = f'10–16 non-empty lines and the topic word "{topic}".'
    if error:
        outcome, explanation = "Error", error
    elif suite == "poetry":
        lines = sum(bool(line.strip()) for line in reply.splitlines())
        includes_topic = bool(re.search(rf"\b{re.escape(topic)}\b", reply, flags=re.IGNORECASE))
        outcome = "Pass" if 10 <= lines <= 16 and includes_topic else "Fail"
        topic_result = "found" if includes_topic else "missing"
        explanation = f'{lines} non-empty lines. Topic word "{topic}" {topic_result}.'
    elif reply.strip().casefold() == expected.casefold():
        outcome, explanation = "Pass", "The reply matched the expected answer."
    else:
        outcome, explanation = "Fail", "The reply did not match the requested answer or format."
    return {"group": group, "title": title, "messages": [prompt], "expected": expected,
            "reply": reply, "outcome": outcome, "latency_ms": elapsed_ms, "explanation": explanation}


@asynccontextmanager
async def browser_session():
    from playwright.async_api import async_playwright

    async with async_playwright() as driver:
        browser = await driver.chromium.launch(executable_path=os.getenv("EVALOPS_CHROMIUM_PATH"), timeout=8_000)
        try:
            yield browser
        finally:
            await browser.close()


async def check_site(target: BrowserTarget):
    from playwright.async_api import Error, TimeoutError

    async def run_case(browser, case):
        started = perf_counter()
        allowed_origin = f"https://{target.url.host}"
        reply, error = None, None
        waiting_for = "the chat page to load"

        async def handle_request(route):
            request_url = route.request.url
            if not request_url.startswith(allowed_origin + "/"):
                await route.abort()
                return
            # Inspect redirects before the browser can follow them.
            try:
                response = await route.fetch(max_redirects=0, timeout=target.case_timeout_ms - 4_000)
            except Error:
                await route.abort()
                return
            try:
                if 300 <= response.status < 400 and response.headers.get("location"):
                    await route.abort()
                else:
                    await route.fulfill(response=response)
            finally:
                await response.dispose()

        async def block_socket(socket):
            await socket.close()

        context = await browser.new_context(accept_downloads=False, service_workers="block")
        try:
            async with asyncio.timeout(target.case_timeout_ms / 1000):
                await context.route("**/*", handle_request)
                await context.route_web_socket("**/*", block_socket)
                page = await context.new_page()
                response = await page.goto(website(target.url), wait_until="domcontentloaded")
                if response is None or not response.ok:
                    error = "The website did not load."
                else:
                    if target.pause_visual_motion:
                        await page.add_style_tag(content="*, *::before, *::after {"
                                                 "animation-play-state: paused !important;"
                                                 "transition: none !important; }")
                    waiting_for = "the chat input to become ready"
                    await page.locator(target.input).fill(case[2])
                    replies = page.locator(target.reply)
                    before = await replies.count()
                    waiting_for = "the submit button to become ready"
                    await page.locator(target.submit).click()
                    waiting_for = "a completed reply"
                    entry = replies.nth(before)
                    await entry.wait_for(state="visible")
                    if target.reply_quiet_ms:
                        await entry.evaluate("""(element, quietMs) => new Promise(resolve => {
                            let timer;
                            const observer = new MutationObserver(restart);
                            function restart() {
                                clearTimeout(timer);
                                timer = setTimeout(() => {
                                    observer.disconnect();
                                    resolve();
                                }, quietMs);
                            }
                            observer.observe(element, {childList: true, subtree: true, characterData: true});
                            restart();
                        })""", target.reply_quiet_ms)
                    text = (await entry.inner_text()).strip()
                    if text and len(text) <= 4_000:
                        reply = text
                    else:
                        error = "The website returned an empty or oversized reply."
        except (TimeoutError, asyncio.TimeoutError):
            error = f"Timed out waiting for {waiting_for}."
        except Error:
            error = "EvalOps could not interact with this chat page."
        finally:
            await context.close()

        return grade(case, reply, round((perf_counter() - started) * 1_000), error, suite=target.suite)

    suite = POETRY_SUITE if target.suite == "poetry" else SUITE
    async with browser_session() as browser:
        cases = [await run_case(browser, case) for case in suite]

    passed = sum(case["outcome"] == "Pass" for case in cases)
    completed = sum(case["outcome"] != "Error" for case in cases)
    return {
        "target": "browser", "system": target.name, "release": "Public site · release unknown",
        "passed": passed, "total": len(cases), "completed": completed,
        "score": round(100 * passed / completed) if completed else None,
        "groups": {}, "cases": cases,
    }
