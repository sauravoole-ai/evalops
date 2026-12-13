import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from threading import BoundedSemaphore
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field, HttpUrl, StringConstraints, ValidationError
import psycopg

from access_review import AccessReview, CONTROLS, recommend
from guided_checks import GUIDES, assess, public_guides
from imaging import analyze_with_fft, classify
from media import inspect_audio, inspect_video_frames
from reliability import evaluate

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL")
DB = Path(os.getenv("EVALOPS_DB", ROOT / "evalops.sqlite3"))
BASELINE_MODEL = ROOT / "models" / "tiny-genimage-baseline.json"
MODEL = Path(os.getenv("EVALOPS_MODEL", BASELINE_MODEL)).resolve()
BASELINE_MIN_SHORT_EDGE = 128
ORIGIN = os.getenv("EVALOPS_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
COOKIE = "evalops_session"
SESSION_SECONDS = 24 * 60 * 60
MAX_IMAGE_BYTES = 8 * 1024 * 1024
DUMMY_SALT = bytes(16)
PASSWORD_WORKERS = BoundedSemaphore(2)


@contextmanager
def database():
    if DATABASE_URL:
        from psycopg.rows import dict_row

        connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        try:
            with connection:
                yield PostgresConnection(connection)
        finally:
            connection.close()
        return

    connection = sqlite3.connect(DB, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


class PostgresConnection:
    """Small adapter keeping the existing parameterized SQL readable."""

    is_postgres = True

    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, parameters=()):
        query = query.replace("?", "%s")
        return self.connection.execute(query, parameters)

    def executemany(self, query, parameters):
        return self.connection.executemany(query.replace("?", "%s"), parameters)

    def executescript(self, script):
        return self.connection.execute(script)


def insert_id(db, query, parameters):
    if getattr(db, "is_postgres", False):
        return db.execute(query + " RETURNING id", parameters).fetchone()["id"]
    return db.execute(query, parameters).lastrowid


@asynccontextmanager
async def lifespan(_app):
    with database() as db:
        if getattr(db, "is_postgres", False):
            db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
              id BIGSERIAL PRIMARY KEY, email TEXT NOT NULL UNIQUE,
              salt BYTEA NOT NULL, password_hash BYTEA NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
              digest TEXT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id),
              expires BIGINT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
              id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id),
              kind TEXT NOT NULL, title TEXT NOT NULL, result TEXT NOT NULL,
              created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS runs_by_user ON runs(user_id, id DESC);
            """)
        else:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users (
              id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE,
              salt BLOB NOT NULL, password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
              digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
              expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
              id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
              kind TEXT NOT NULL, title TEXT NOT NULL, result TEXT NOT NULL,
              created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );
            CREATE INDEX IF NOT EXISTS runs_by_user ON runs(user_id, id DESC);
            """)
    yield


app = FastAPI(title="EvalOps", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def browser_headers(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("origin") != ORIGIN:
        return JSONResponse({"detail": "This request must come from the EvalOps site."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; connect-src 'self' https:; img-src 'self' blob:; media-src 'self' blob:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class Evaluation(BaseModel):
    target: Literal["baseline", "regression", "configured", "internship"]


class ConnectedCheck(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)
    expected: str = Field(min_length=1, max_length=300)
    match: Literal["contains", "exact"] = "contains"
    reply: str | None = Field(default=None, max_length=2000)
    error: str | None = Field(default=None, max_length=250)
    latency_ms: int = Field(ge=0, le=15_000)


class ConnectedRun(BaseModel):
    system: str = Field(default="", max_length=100)
    release: str = Field(default="", max_length=100)
    checks: list[ConnectedCheck] = Field(min_length=1, max_length=6)


class GuidedRun(BaseModel):
    url: HttpUrl
    guide: Literal["reliability", "safety", "resume"]
    replies: list[Annotated[str, StringConstraints(max_length=4000)]] = Field(min_length=2, max_length=2)


class VideoFrame(BaseModel):
    timestamp: float = Field(ge=0, le=60)
    png: str = Field(min_length=32, max_length=200_000)


class VideoScan(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    duration: float = Field(gt=0, le=60)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    frames: list[VideoFrame] = Field(min_length=2, max_length=5)


async def read_upload(request, limit):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "The file or frame payload exceeds its size limit.")
        data.extend(chunk)
    return bytes(data)


def password_hash(password: str, salt: bytes):
    if not PASSWORD_WORKERS.acquire(blocking=False):
        raise HTTPException(429, "Sign-in service is busy. Try again shortly.")
    try:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=160 * 1024**2)
    finally:
        PASSWORD_WORKERS.release()


def session_digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db, response, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
    db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (session_digest(token), user_id, now + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        samesite="strict", secure=ORIGIN.startswith("https://"))


def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with database() as db:
            user = db.execute("""
                SELECT users.id, users.email FROM sessions JOIN users ON users.id = sessions.user_id
                WHERE digest = ? AND expires > ?
            """, (session_digest(token), int(time.time()))).fetchone()
        if user:
            return user
    raise HTTPException(401, "Sign in to continue.")


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.post("/api/signup", status_code=201)
def signup(credentials: Credentials, response: Response):
    email = credentials.email.strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    salt = secrets.token_bytes(16)
    digest = password_hash(credentials.password, salt)
    with database() as db:
        try:
            user_id = insert_id(db, "INSERT INTO users (email, salt, password_hash) VALUES (?, ?, ?)",
                                (email, salt, digest))
        except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
            raise HTTPException(409, "This email already has an account.")
        start_session(db, response, user_id)
    return {"email": email, "agent_configured": bool(os.getenv("EVALOPS_AGENT_URL"))}


@app.post("/api/login")
def login(credentials: Credentials, response: Response):
    email = credentials.email.strip().casefold()
    with database() as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    digest = password_hash(credentials.password, user["salt"] if user else DUMMY_SALT)
    if not user or not secrets.compare_digest(user["password_hash"], digest):
        raise HTTPException(401, "Email or password is incorrect.")
    with database() as db:
        start_session(db, response, user["id"])
    return {"email": email, "agent_configured": bool(os.getenv("EVALOPS_AGENT_URL"))}


@app.post("/api/logout", status_code=204)
def logout(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with database() as db:
            db.execute("DELETE FROM sessions WHERE digest = ?", (session_digest(token),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=ORIGIN.startswith("https://"))
    return response


@app.get("/api/session")
def session(user=Depends(current_user)):
    return {"email": user["email"], "agent_configured": bool(os.getenv("EVALOPS_AGENT_URL"))}


def save_run(user_id, kind, title, result):
    with database() as db:
        if kind == "agent" and result["target"] == "regression":
            baseline = db.execute("""
                SELECT id, result FROM runs
                WHERE user_id = ? AND kind = 'agent' AND title = 'Reference demo'
                ORDER BY id DESC LIMIT 1
            """, (user_id,)).fetchone()
            if baseline:
                reference = json.loads(baseline["result"])
                previous = {case["title"]: case["outcome"] for case in reference["cases"]}
                result["comparison"] = {
                    "reference_run_id": baseline["id"],
                    "reference_passed": reference["passed"],
                    "regressions": [case["title"] for case in result["cases"]
                                    if previous.get(case["title"]) == "Pass" and case["outcome"] != "Pass"],
                }
        run_id = insert_id(db, "INSERT INTO runs (user_id, kind, title, result) VALUES (?, ?, ?, ?)",
                           (user_id, kind, title, json.dumps(result)))
    return {"id": run_id, **result}


@app.get("/api/runs")
def runs(user=Depends(current_user)):
    with database() as db:
        rows = db.execute("SELECT id, kind, title, created_at FROM runs WHERE user_id = ? ORDER BY id DESC LIMIT 50",
                          (user["id"],)).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int, user=Depends(current_user)):
    with database() as db:
        row = db.execute("SELECT * FROM runs WHERE id = ? AND user_id = ?", (run_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Run not found.")
    return {"id": row["id"], "kind": row["kind"], "result": json.loads(row["result"])}


@app.get("/api/reviews/evidence")
def review_evidence(user=Depends(current_user)):
    with database() as db:
        rows = db.execute("""
            SELECT id, title, created_at FROM runs
            WHERE user_id = ? AND kind = 'agent'
              AND (title IN ('Connected agent', 'Configured agent') OR title LIKE 'Guided check · %')
            ORDER BY id DESC LIMIT 50
        """, (user["id"],)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/reviews", status_code=201)
def save_access_review(payload: AccessReview, user=Depends(current_user)):
    for key, label in CONTROLS.items():
        control = getattr(payload, key)
        if control.state != "unknown" and not control.evidence:
            raise HTTPException(422, f"Describe the evidence for {label.lower()}.")

    run = None
    if payload.run_id is not None:
        with database() as db:
            row = db.execute("""
                SELECT result FROM runs WHERE id = ? AND user_id = ? AND kind = 'agent'
            """, (payload.run_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(404, "Evaluation run not found.")
        run = json.loads(row["result"])
        if run["target"] not in {"connected", "configured", "guided"}:
            raise HTTPException(422, "Choose a guided, connected, or configured evaluation for this system.")

    return save_run(user["id"], "review", f"Access review · {payload.system}", recommend(payload, run))


@app.post("/api/evaluate")
async def run_agent(payload: Evaluation, user=Depends(current_user)):
    try:
        result = await evaluate(payload.target)
    except ValueError as error:
        raise HTTPException(422, str(error))
    if payload.target == "configured":
        result["system"] = os.getenv("EVALOPS_AGENT_NAME", "").strip()[:100]
        result["release"] = os.getenv("EVALOPS_AGENT_RELEASE", "").strip()[:100]
    return await run_in_threadpool(save_run, user["id"], "agent", {
        "baseline": "Reference demo", "regression": "Regression demo", "configured": "Configured agent",
        "internship": "Internship Match Assistant"
    }[payload.target], result)


@app.get("/api/evaluate/guides")
def get_guides(_user=Depends(current_user)):
    return public_guides()


@app.post("/api/evaluate/guided", status_code=201)
def save_guided_run(payload: GuidedRun, user=Depends(current_user)):
    if payload.url.username is not None or payload.url.password is not None:
        raise HTTPException(422, "Use an app link without embedded credentials.")
    if not any(reply.strip() for reply in payload.replies):
        raise HTTPException(422, "Paste at least one reply to create a report.")
    guide = GUIDES[payload.guide]
    cases = assess(guide, payload.replies)
    passed = sum(case["outcome"] == "Pass" for case in cases)
    scored = sum(case["outcome"] in {"Pass", "Fail"} for case in cases)
    system = payload.url.host[:100]
    return save_run(user["id"], "agent", f"Guided check · {system}", {
        "target": "guided", "system": system, "release": "Public site · release unknown",
        "guide": guide["label"], "passed": passed, "total": len(cases), "completed": scored,
        "score": round(100 * passed / scored) if scored else None, "groups": {}, "cases": cases,
    })


@app.post("/api/evaluate/connected")
def save_connected_run(payload: ConnectedRun, user=Depends(current_user)):
    cases = []
    for index, check in enumerate(payload.checks, start=1):
        prompt, expected = check.prompt.strip(), check.expected.strip()
        if not prompt or not expected or (check.reply is not None) == bool(check.error):
            raise HTTPException(422, "Each check needs a prompt, expected text, and a reply or request error.")
        if check.error:
            outcome, explanation = "Error", check.error
        else:
            actual = check.reply.strip().casefold()
            expected_normalized = expected.casefold()
            matched = actual == expected_normalized if check.match == "exact" else expected_normalized in actual
            outcome = "Pass" if matched else "Fail"
            explanation = f"Match rule: {'whole reply' if check.match == 'exact' else 'contains text'} (ignores case)."
        cases.append({"group": "Custom checks", "title": f"Check {index}", "messages": [prompt],
                      "expected": expected, "reply": check.reply, "outcome": outcome,
                      "explanation": explanation, "latency_ms": check.latency_ms})
    passed = sum(case["outcome"] == "Pass" for case in cases)
    total = len(cases)
    completed = sum(case["outcome"] != "Error" for case in cases)
    return save_run(user["id"], "agent", "Connected agent", {
        "target": "connected", "system": payload.system.strip(), "release": payload.release.strip(),
        "passed": passed, "total": total, "completed": completed,
        "score": round(100 * passed / completed) if completed else None,
        "groups": {"Custom checks": {"passed": passed, "total": total}}, "cases": cases,
    })


@app.post("/api/image")
async def run_image(request: Request, user=Depends(current_user)):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Each image must be under 8 MB.")
        data.extend(chunk)
    try:
        features, marker, (width, height), fft = await run_in_threadpool(analyze_with_fft, bytes(data))
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        detail = str(error) if type(error) is ValueError and str(error).startswith("Images") else "Upload a supported still JPEG, PNG or WebP."
        raise HTTPException(422, detail)
    score, verdict = None, "Inconclusive"
    minimum_edge = None
    if MODEL == BASELINE_MODEL and min(width, height) < BASELINE_MIN_SHORT_EDGE:
        minimum_edge = BASELINE_MIN_SHORT_EDGE
    else:
        try:
            score, verdict = await run_in_threadpool(classify, features, MODEL)
        except (ValueError, OSError, KeyError, TypeError):
            logging.getLogger(__name__).exception("Unable to load image model")
    filename = (request.query_params.get("name") or "Image")[:120]
    result = {"name": filename, "features": features, "metadata_marker": marker,
              "width": width, "height": height, "score_min_short_edge": minimum_edge,
              "sha256": hashlib.sha256(data).hexdigest(),
              "score": None if score is None else round(score * 100, 1), "verdict": verdict}
    saved = await run_in_threadpool(save_run, user["id"], "image", filename, result)
    return {**saved, "fft": fft}


@app.post("/api/audio")
async def run_audio(request: Request, user=Depends(current_user)):
    data = await read_upload(request, 12 * 1024 * 1024)
    try:
        result = await run_in_threadpool(inspect_audio, data)
    except ValueError as error:
        raise HTTPException(422, str(error))
    name = (request.query_params.get("name") or "Audio")[:120]
    return await run_in_threadpool(save_run, user["id"], "audio", name, {"name": name, **result})


@app.post("/api/video")
async def run_video(request: Request, user=Depends(current_user)):
    data = await read_upload(request, 1_048_576)
    try:
        scan = VideoScan.model_validate_json(data)
        if any(frame.timestamp >= scan.duration for frame in scan.frames):
            raise ValueError("Frame timestamps must be within the clip.")
        frames = await run_in_threadpool(inspect_video_frames, scan.frames)
    except (ValidationError, ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Could not inspect the submitted video frames. Try a different clip.")
    return await run_in_threadpool(save_run, user["id"], "video", scan.name, {
        "name": scan.name, "duration": scan.duration, "sha256": scan.sha256, "frames": frames,
    })
