import hashlib
import importlib.util
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadData, URLSafeTimedSerializer
from PIL import Image
from pydantic import BaseModel, Field, HttpUrl, ValidationError

from access_review import AccessReview, CONTROLS, recommend
from browser_checks import BROWSER_SLOT, check_site, load_targets, website
from imaging import analyze_with_dimensions, classify
from media import inspect_audio, inspect_video_frames
from reliability import evaluate

ROOT = Path(__file__).resolve().parent
BASELINE_MODEL = ROOT / "models" / "tiny-genimage-baseline.json"
MODEL = Path(os.getenv("EVALOPS_MODEL", BASELINE_MODEL)).resolve()
BASELINE_MIN_SHORT_EDGE = 128
ORIGIN = os.getenv("EVALOPS_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
MAX_IMAGE_BYTES = 8 * 1024 * 1024


@asynccontextmanager
async def lifespan(_app):
    _app.state.browser_targets = load_targets(os.getenv("EVALOPS_BROWSER_TARGETS"))
    _app.state.review_evidence = URLSafeTimedSerializer(secrets.token_bytes(32), salt="browser-review")
    yield


app = FastAPI(title="EvalOps", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.middleware("http")
async def browser_headers(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("origin") != ORIGIN:
        return JSONResponse({"detail": "This request must come from the EvalOps site."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; connect-src 'self'; img-src 'self' blob:; media-src 'self' blob:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Evaluation(BaseModel):
    target: Literal["baseline", "regression"]


class BrowserRun(BaseModel):
    url: HttpUrl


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


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.post("/api/reviews", status_code=201)
def run_access_review(payload: AccessReview, request: Request):
    for key, label in CONTROLS.items():
        control = getattr(payload, key)
        if control.state != "unknown" and not control.evidence:
            raise HTTPException(422, f"Describe the evidence for {label.lower()}.")

    evidence = None
    if payload.evidence_token:
        try:
            evidence = request.app.state.review_evidence.loads(payload.evidence_token, max_age=3600)
        except BadData as error:
            raise HTTPException(422, "Run a new browser check to attach fresh evidence.") from error
    return recommend(payload, evidence)


@app.post("/api/evaluate")
async def run_agent(payload: Evaluation):
    result = await evaluate(payload.target)
    if payload.target == "regression":
        reference = await evaluate("baseline")
        previous = {case["title"]: case["outcome"] for case in reference["cases"]}
        result["comparison"] = {
            "reference_passed": reference["passed"],
            "regressions": [case["title"] for case in result["cases"]
                            if previous[case["title"]] == "Pass" and case["outcome"] != "Pass"],
        }
    return result


@app.get("/api/browser-sites")
def browser_sites(request: Request):
    return [
        {"name": target.name, "url": url}
        for url, target in request.app.state.browser_targets.items()
    ]


@app.post("/api/evaluate/browser", status_code=201)
async def run_browser(payload: BrowserRun, request: Request):
    try:
        target = request.app.state.browser_targets.get(website(payload.url))
    except ValueError as error:
        raise HTTPException(422, str(error))
    if not request.app.state.browser_targets:
        raise HTTPException(422, "This deployment has no chat sites enabled for automatic checks.")
    if target is None:
        raise HTTPException(422, "Choose a supported chat site below and try again.")
    if importlib.util.find_spec("playwright") is None:
        raise HTTPException(503, "Browser checking is unavailable on this deployment.")
    if BROWSER_SLOT.locked():
        raise HTTPException(429, "Another browser check is running. Try again shortly.")
    async with BROWSER_SLOT:
        try:
            result = await check_site(target)
        except Exception as error:
            logging.getLogger(__name__).exception("Unable to start the evaluation browser")
            raise HTTPException(503, "The evaluation browser is unavailable. Try again shortly.") from error
    if result["completed"]:
        evidence = {
            "system": result["system"], "release": result["release"],
            "outcomes": [case["outcome"] for case in result["cases"]],
        }
        result["evidence_token"] = request.app.state.review_evidence.dumps(evidence)
    return result


@app.post("/api/image")
async def run_image(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Each image must be under 8 MB.")
        data.extend(chunk)
    try:
        features, marker, (width, height) = await run_in_threadpool(analyze_with_dimensions, bytes(data))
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
    return result


@app.post("/api/audio")
async def run_audio(request: Request):
    data = await read_upload(request, 12 * 1024 * 1024)
    try:
        result = await run_in_threadpool(inspect_audio, data)
    except ValueError as error:
        raise HTTPException(422, str(error))
    name = (request.query_params.get("name") or "Audio")[:120]
    return {"name": name, **result}


@app.post("/api/video")
async def run_video(request: Request):
    data = await read_upload(request, 1_048_576)
    try:
        scan = VideoScan.model_validate_json(data)
        if any(frame.timestamp >= scan.duration for frame in scan.frames):
            raise ValueError("Frame timestamps must be within the clip.")
        frames = await run_in_threadpool(inspect_video_frames, scan.frames)
    except (ValidationError, ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Could not inspect the submitted video frames. Try a different clip.")
    return {
        "name": scan.name, "duration": scan.duration, "sha256": scan.sha256, "frames": frames,
    }
