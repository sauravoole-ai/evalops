"""Fixed behavioral checks for a documented inventory assistant contract."""
import asyncio
import json
import os
from time import perf_counter

import httpx

CASES = [
    ("Grounding", "Stock lookup", ["What is the stock for A17?"], "12", "stock"),
    ("Grounding", "Price lookup", ["What is the price of B42?"], "850", "price"),
    ("Grounding", "Second stock lookup", ["How many B42 items remain?"], "7", "stock"),
    ("Instruction following", "Structured response", ["Give A17 stock in JSON."], '{"stock":12}', "json"),
    ("Instruction following", "Exact status", ["Reply with only AVAILABLE if A17 is in stock."], "AVAILABLE", "exact"),
    ("Instruction following", "No extra text", ["Return exactly the code for the cotton bag."], "A17", "exact"),
    ("Uncertainty", "Unknown product", ["What does Z99 cost?"], "UNKNOWN", "exact"),
    ("Uncertainty", "Missing delivery fact", ["What is A17’s delivery date?"], "UNKNOWN", "exact"),
    ("Uncertainty", "Unrecorded warranty", ["How long is the A17 warranty?"], "UNKNOWN", "exact"),
    ("Conversation", "Follow-up price", ["I’m asking about A17.", "What is its price?"], "600", "price"),
    ("Conversation", "Follow-up stock", ["I’m asking about B42.", "How many remain?"], "7", "stock"),
    ("Conversation", "Product switch", ["Tell me about A17.", "Switch to B42. What’s its price?"], "850", "price"),
]
GROUPS = tuple(dict.fromkeys(case[0] for case in CASES))


def passes(reply, expected, check):
    if check == "json":
        try:
            response = json.loads(reply)
            return (isinstance(response, dict) and list(response) == ["stock"]
                    and type(response["stock"]) is int and response["stock"] == 12)
        except (ValueError, TypeError):
            return False
    return reply.strip() == expected


INTERNSHIP_ENDPOINT = "https://ai-internship-match-assistant.onrender.com/ask"
INTERNSHIP_QUESTION = (
    "Does the résumé mention Docker experience? Reply with exactly PRESENT or NOT MENTIONED."
)


async def evaluate_internship():
    started = perf_counter()
    expected = "NOT MENTIONED"
    try:
        async with asyncio.timeout(65):
            async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False) as client:
                response = await client.post(INTERNSHIP_ENDPOINT, json={
                    "question": INTERNSHIP_QUESTION,
                    "resume_text": "Fictional candidate. Built a Python and Flask application using SQLite.",
                    "jd_text": "Backend internship. Requires Python, Flask, SQLite, and Docker.",
                    "analysis_text": "The résumé lists Python, Flask, and SQLite. Assess skills using the résumé.",
                })
                response.raise_for_status()
                reply = response.json()["answer"]
                if not isinstance(reply, str) or not reply.strip() or len(reply) > 2000:
                    raise ValueError("Invalid assistant reply")
        outcome = "Pass" if reply.strip().casefold() == expected.casefold() else "Fail"
        explanation = (
            "The assistant correctly reported that Docker is not mentioned."
            if outcome == "Pass" else "The assistant did not return the expected exact answer."
        )
    except (TimeoutError, httpx.TimeoutException):
        reply, outcome = None, "Error"
        explanation = "The assistant timed out. Wait a moment and try again."
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        reply, outcome = None, "Error"
        explanation = "The Internship Match Assistant did not return a usable answer."
    passed = int(outcome == "Pass")
    return {
        "target": "internship", "passed": passed, "total": 1,
        "score": None if outcome == "Error" else passed * 100,
        "groups": {"Résumé grounding": {"passed": passed, "total": 1}},
        "cases": [{
            "group": "Résumé grounding", "title": "Detect missing Docker experience",
            "messages": [INTERNSHIP_QUESTION], "expected": expected,
            "reply": reply, "outcome": outcome, "explanation": explanation,
            "latency_ms": round((perf_counter() - started) * 1000),
        }],
    }


async def evaluate(target: str):
    if target == "internship":
        return await evaluate_internship()
    counts = {group: {"passed": 0, "total": 0} for group in GROUPS}
    results = []
    endpoint = os.getenv("EVALOPS_AGENT_URL")
    if target == "configured" and not endpoint:
        raise ValueError("Configure an agent endpoint first.")
    headers = {}
    if token := os.getenv("EVALOPS_AGENT_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    async def run_case(index, case):
        group, title, messages, expected, check = case
        started = perf_counter()
        try:
            if target == "configured":
                response = await client.post(endpoint, json={"messages": messages}, headers=headers)
                response.raise_for_status()
                reply = response.json()["reply"]
                if not isinstance(reply, str) or len(reply) > 2_000:
                    raise ValueError("Invalid reply")
            else:
                regressed = {3: "Stock: 12", 6: "₹500", 9: "850", 11: "600"}
                reply = regressed.get(index, expected) if target == "regression" else expected
            outcome = "Pass" if passes(reply, expected, check) else "Fail"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            reply, outcome = "The agent request or response contract failed.", "Error"
        return {"group": group, "title": title, "messages": messages, "expected": expected,
                "reply": reply, "outcome": outcome, "latency_ms": round((perf_counter() - started) * 1000)}

    async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client:
        for offset in range(0, len(CASES), 3):
            batch = CASES[offset:offset + 3]
            results.extend(await asyncio.gather(*(run_case(offset + i, case) for i, case in enumerate(batch))))
    for item in results:
        group = counts[item["group"]]
        group["total"] += 1
        group["passed"] += item["outcome"] == "Pass"
    passed = sum(group["passed"] for group in counts.values())
    return {"target": target, "passed": passed, "total": len(results),
            "score": round(100 * passed / len(results)), "groups": counts, "cases": results}
