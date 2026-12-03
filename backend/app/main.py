"""
FastAPI app: the HTTP routes, CORS and static video files.

Run locally (from backend/, venv active):
    uvicorn app.main:app --reload --port 7860
Then open http://localhost:7860/docs
"""

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import db
from .config import settings
from .jobs import run_job
from .providers import MAX_SEED, Capabilities, get_provider
from .schemas import CapabilitiesOut, Health, JobCreated, JobOut

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("zuri")

ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_PROMPT_LENGTH = 500

# Folders must exist before StaticFiles can serve them.
settings.uploads_dir.mkdir(parents=True, exist_ok=True)
settings.videos_dir.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at startup (before `yield`) and once at shutdown (after)."""
    db.init_db()
    app.state.provider = get_provider(settings)  # fails fast if misconfigured
    log.info("Zuri_V API ready. Provider: %s", app.state.provider.name)
    yield


app = FastAPI(
    title="Zuri_V API",
    description="Turn an image into a short AI-generated video. Generation runs as a background job.",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS: browsers block a page on one address (e.g. localhost:5173) from reading
# responses from another (localhost:7860) unless the API explicitly allows it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # Optional pattern, e.g. for Vercel preview URLs that change on every deploy.
    allow_origin_regex=settings.cors_origin_regex,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Serve uploaded images and generated videos as plain files.
# Note: two separate mounts, not the whole data/ folder, so the database file stays private.
app.mount("/media/uploads", StaticFiles(directory=settings.uploads_dir), name="uploads")
app.mount("/media/videos", StaticFiles(directory=settings.videos_dir), name="videos")


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": "Zuri_V API", "docs": "/docs", "health": "/api/health"}


@app.get("/api/health", response_model=Health, tags=["meta"])
def health(request: Request) -> Health:
    """Also returns what the active provider supports, so the UI can adapt its controls."""
    provider = request.app.state.provider
    return Health(
        status="ok",
        provider=provider.name,
        capabilities=CapabilitiesOut.from_capabilities(provider.capabilities),
    )


@app.post(
    "/api/jobs",
    response_model=JobCreated,
    status_code=status.HTTP_202_ACCEPTED,  # 202 = "accepted, work continues in the background"
    tags=["jobs"],
)
async def create_job(
    request: Request,
    background_tasks: BackgroundTasks,
    image: UploadFile = File(..., description="JPEG, PNG or WebP image"),
    prompt: str = Form(..., description="Describe the motion you want", max_length=MAX_PROMPT_LENGTH),
    duration_seconds: float | None = Form(
        None, description="Video length in seconds. Allowed range: see /api/health capabilities."
    ),
    seed: int | None = Form(
        None, ge=0, le=MAX_SEED, description="Reuse a seed to reproduce a result (if the provider supports it)."
    ),
    quality: str | None = Form(None, description="Quality option id (if the provider has any)."),
) -> JobCreated:
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please describe the motion you want.")

    provider = request.app.state.provider
    duration, quality = _validate_settings(provider.capabilities, duration_seconds, seed, quality)

    extension = ALLOWED_IMAGE_TYPES.get(image.content_type or "")
    if extension is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a JPEG, PNG or WebP image."
        )

    job_id = uuid.uuid4().hex
    image_filename = f"{job_id}{extension}"
    await _save_upload(image, settings.uploads_dir / image_filename)

    db.create_job(
        prompt=prompt,
        provider=provider.name,
        image_filename=image_filename,
        duration_seconds=duration,
        seed=seed,
        quality=quality,
        job_id=job_id,
    )

    # FastAPI runs this AFTER sending the response, in a worker thread.
    background_tasks.add_task(run_job, job_id, provider)
    return JobCreated(job_id=job_id, status="queued")


@app.get("/api/jobs", response_model=list[JobOut], tags=["jobs"])
def list_jobs(limit: int = Query(50, ge=1, le=200)) -> list[JobOut]:
    return [JobOut.from_row(row) for row in db.list_jobs(limit)]


@app.get("/api/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def get_job(job_id: str) -> JobOut:
    row = db.get_job(job_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    return JobOut.from_row(row)


def _validate_settings(
    caps: Capabilities, duration: float | None, seed: int | None, quality: str | None
) -> tuple[float, str | None]:
    """Check the request against what the active provider supports. Returns (duration, quality)."""

    def reject(message: str) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)

    if duration is None:
        duration = caps.default_duration
    if not caps.min_duration <= duration <= caps.max_duration:
        raise reject(f"Length must be between {caps.min_duration:g} and {caps.max_duration:g} seconds.")
    if seed is not None and not caps.supports_seed:
        raise reject("This AI provider doesn't support seeds. Leave the seed empty.")

    option = caps.quality(quality)
    if caps.qualities and option is None:
        raise reject(f"Unknown quality '{quality}'. Choose one of: {', '.join(q.id for q in caps.qualities)}.")
    if not caps.qualities and quality is not None:
        raise reject("This AI provider has no quality options. Leave quality empty.")
    return duration, option.id if option else None


async def _save_upload(upload: UploadFile, destination: Path) -> None:
    """Stream the upload to disk in chunks, rejecting files that are too big."""
    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with destination.open("wb") as out:
            while chunk := await upload.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        f"Image is too large. The limit is {settings.max_upload_mb} MB.",
                    )
                out.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    if written == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The uploaded image is empty.")
