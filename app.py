import hashlib
import logging
import os
from asyncio import CancelledError, Semaphore, create_task, sleep
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field, ValidationError

from evaluation import EvaluationRequest, evaluate
from history import COOKIE, STORE_ERRORS, TTL, History, new_token, valid_token
from imaging import analyze_with_fft, classify
from media import inspect_audio, inspect_video_frames

ROOT = Path(__file__).resolve().parent
BASELINE_MODEL = ROOT / "models" / "tiny-genimage-baseline.json"
MODEL = Path(os.getenv("EVALOPS_MODEL", BASELINE_MODEL)).resolve()
BASELINE_MIN_SHORT_EDGE = 128
ORIGIN = (os.getenv("EVALOPS_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8000").rstrip("/")
MAX_IMAGE_BYTES = 8 * 1024 * 1024


async def maintain_history(app):
    while True:
        await sleep(3600 if app.state.history_ready else 30)
        try:
            if not app.state.history_ready:
                await run_in_threadpool(app.state.history.prepare)
            await run_in_threadpool(app.state.history.purge)
        except STORE_ERRORS:
            logging.getLogger(__name__).warning("History maintenance is temporarily unavailable")
        else:
            app.state.history_ready = True


@asynccontextmanager
async def lifespan(_app):
    database_url = os.getenv("DATABASE_URL")
    path = Path(os.getenv("EVALOPS_DB_PATH", ROOT / "data" / "history.sqlite3"))
    enabled = bool(database_url) or os.getenv("EVALOPS_REQUIRE_POSTGRES") != "1"
    _app.state.history = History(database_url, path) if enabled else None
    _app.state.history_ready = False
    _app.state.media_slots = Semaphore(2)
    cleanup = None
    if _app.state.history:
        try:
            await run_in_threadpool(_app.state.history.prepare)
            await run_in_threadpool(_app.state.history.purge)
        except STORE_ERRORS:
            logging.getLogger(__name__).warning("Could not initialize evaluation history")
        else:
            _app.state.history_ready = True
        cleanup = create_task(maintain_history(_app))
    try:
        yield
    finally:
        if cleanup:
            cleanup.cancel()
            with suppress(CancelledError):
                await cleanup

app = FastAPI(title="EvalOps", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.middleware("http")
async def browser_headers(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("origin") != ORIGIN:
        return JSONResponse({"detail": "This request must come from the EvalOps site."}, status_code=403)
    if request.method == "POST" and request.url.path in {"/api/image", "/api/audio", "/api/video"}:
        slots = request.app.state.media_slots
        if slots.locked():
            return JSONResponse({"detail": "Media analysis is busy. Try again shortly."}, status_code=429)
        async with slots:
            response = await call_next(request)
    else:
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


def history_cookie(response, token):
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True,
                        secure=ORIGIN.startswith("https://"), samesite="strict", path="/")
    response.headers["Cache-Control"] = "no-store"


@app.get("/")
def index(request: Request):
    response = FileResponse(ROOT / "static" / "index.html")
    if request.app.state.history_ready and not valid_token(request.cookies.get(COOKIE)):
        history_cookie(response, new_token())
    return response


@app.post("/api/evaluations")
async def run_evaluation(request: Request, response: Response):
    data = await read_upload(request, 160_000)
    try:
        payload = EvaluationRequest.model_validate_json(data)
        report = await run_in_threadpool(evaluate, payload)
    except ValidationError as error:
        first = error.errors(include_input=False, include_context=False, include_url=False)[0]
        field = " → ".join(map(str, first["loc"]))
        raise HTTPException(422, f"{field + ': ' if field else ''}{first['msg']}") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    store = request.app.state.history if request.app.state.history_ready else None
    result = {"report": report, "id": None, "history_available": store is not None}
    if payload.save and store:
        token = valid_token(request.cookies.get(COOKIE)) or new_token()
        try:
            result["id"] = await run_in_threadpool(store.save, token, report)
        except STORE_ERRORS:
            result["history_available"] = False
            logging.getLogger(__name__).warning("Could not save evaluation history")
        else:
            history_cookie(response, token)
    return result


def history_operation(request, operation, *args):
    store = request.app.state.history
    if not request.app.state.history_ready:
        raise HTTPException(503, "History storage is currently unavailable.")
    try:
        return getattr(store, operation)(*args)
    except STORE_ERRORS as error:
        raise HTTPException(503, "History storage is temporarily unavailable.") from error


@app.get("/api/history")
def history_list(request: Request):
    if not request.app.state.history_ready:
        raise HTTPException(503, "History storage is currently unavailable.")
    token = valid_token(request.cookies.get(COOKIE))
    return history_operation(request, "list", token) if token else []


@app.get("/api/history/{report_id}")
def history_detail(report_id: str, request: Request):
    token = valid_token(request.cookies.get(COOKIE))
    found = history_operation(request, "get", token, report_id) if token and len(report_id) == 32 else None
    if not found:
        raise HTTPException(404, "Report not found.")
    return found


@app.delete("/api/history", status_code=204)
def history_clear(request: Request):
    if token := valid_token(request.cookies.get(COOKIE)):
        history_operation(request, "clear", token)
    return Response(status_code=204)


@app.post("/api/image")
async def run_image(request: Request):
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
    result = {"name": filename, "fft": fft, "features": features, "metadata_marker": marker,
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
