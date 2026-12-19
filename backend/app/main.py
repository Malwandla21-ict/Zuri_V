"""
FastAPI app: the HTTP routes, CORS and static media files (uploads, videos, edited images).

Run locally (from backend/, venv active):
    uvicorn app.main:app --reload --port 7860
Then open http://localhost:7860/docs
"""

import json
import logging
import shutil
import uuid
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import characters, db, gpu_routes, media, references, replace, usage, video_upscale
from .config import settings
from .gpu import get_gpu_manager
from .jobs import run_edit_job, run_extend_job, run_job, run_smooth_job, run_upscale_job
from .providers import MAX_SEED, Capabilities, ImageEditCapabilities, ProviderEntry, ProviderError, load_providers
from .schemas import (
    DeletedJobs,
    DeleteJobs,
    ExtendRequest,
    GpuQuotaOut,
    Health,
    JobCreated,
    JobOut,
    JobUpdate,
    ProviderOut,
    ProviderUsageOut,
    ReplacerOut,
    ReplaceQualityOut,
    SpendingOut,
    ToolsOut,
    UpscalerOut,
    UsageOut,
)
from .uploads import image_extension, save_upload
from .upscale import Upscaler, create_upscaler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("zuri")

MAX_PROMPT_LENGTH = 500
H3_MAX_PROMPT_LENGTH = 2000  # MiniMax H3's structured prompts are long
MAX_EXTENDED_SECONDS = 60  # Extend stops here: each step re-encodes, and long videos get slow

# Folders must exist before StaticFiles can serve them.
settings.uploads_dir.mkdir(parents=True, exist_ok=True)
settings.videos_dir.mkdir(parents=True, exist_ok=True)
settings.edits_dir.mkdir(parents=True, exist_ok=True)
settings.characters_dir.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at startup (before `yield`) and once at shutdown (after)."""
    db.init_db()
    app.state.providers = load_providers(settings)  # fails fast if misconfigured
    app.state.default_provider = settings.ai_provider
    app.state.upscaler = create_upscaler(settings)
    app.state.replacer = replace.create_replacer(settings)
    gpu = get_gpu_manager(settings)
    if gpu:  # checks the rented GPU every 10-30 s: setup progress, auto-stop
        gpu.start_watchdog()
    log.info(
        "Zuri_V API ready. Providers: %s (default %s)",
        ", ".join(app.state.providers),
        settings.ai_provider,
    )
    yield
    if gpu:
        gpu.shutdown()


app = FastAPI(
    title="Zuri_V API",
    description=(
        "Turn an image into a short AI-generated video, or edit an image with a text instruction. "
        "Both run as background jobs."
    ),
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
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)

# Serve uploaded images and generated videos as plain files.
# Note: two separate mounts, not the whole data/ folder, so the database file stays private.
app.mount("/media/uploads", StaticFiles(directory=settings.uploads_dir), name="uploads")
app.mount("/media/videos", StaticFiles(directory=settings.videos_dir), name="videos")
app.mount("/media/edits", StaticFiles(directory=settings.edits_dir), name="edits")
app.mount("/media/characters", StaticFiles(directory=settings.characters_dir), name="characters")

app.include_router(characters.router)
app.include_router(replace.router)
app.include_router(gpu_routes.router)
app.include_router(references.router)
app.include_router(video_upscale.router)


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": "Zuri_V API", "docs": "/docs", "health": "/api/health"}


@app.get("/api/health", response_model=Health, tags=["meta"])
def health(request: Request) -> Health:
    """Also lists the providers on offer and what each supports, so the UI can build its controls."""
    default = request.app.state.default_provider
    entries = sorted(request.app.state.providers.values(), key=lambda entry: entry.name != default)
    upscaler: Upscaler | None = request.app.state.upscaler
    tools = ToolsOut(
        upscale=UpscalerOut(
            label=upscaler.label,
            cost_basis=upscaler.cost_basis,
            gpu_seconds=upscaler.gpu_seconds,
            max_video_seconds=round(upscaler.max_video_frames / 24, 1),
            video_short_side=upscaler.video_short_side,
            image_size=upscaler.image_size,
            video_size=upscaler.video_size,
            uses_gpu=getattr(upscaler, "gpu", None) is not None,
        )
        if upscaler
        else None,
        smooth=True,
        extend=True,
        max_extended_seconds=MAX_EXTENDED_SECONDS,
        replace=_replacer_out(request.app.state.replacer),
    )
    return Health(
        status="ok", provider=default, providers=[ProviderOut.from_entry(entry) for entry in entries], tools=tools
    )


def _replacer_out(replacer: replace.CharacterReplacer | None) -> ReplacerOut | None:
    if replacer is None:
        return None
    lengths = range(replacer.min_seconds, replacer.max_seconds + 1)
    gpu = {q.id: [replacer.gpu_seconds(n, q.id) for n in lengths] for q in replacer.qualities}
    return ReplacerOut(
        label=replacer.label,
        cost_basis=replacer.cost_basis,
        uses_gpu=getattr(replacer, "gpu", None) is not None,
        min_seconds=replacer.min_seconds,
        max_seconds=replacer.max_seconds,
        default_seconds=replacer.default_seconds,
        qualities=[ReplaceQualityOut(id=q.id, label=q.label, size=q.size) for q in replacer.qualities],
        gpu_seconds=gpu if replacer.cost_basis == "gpu_quota" else None,
        max_upload_mb=settings.max_video_upload_mb,
    )


@app.get("/api/usage", response_model=UsageOut, tags=["meta"])
def get_usage(request: Request) -> UsageOut:
    """What's left to spend per provider: free GPU quota (hf_space), spending and credit (xai). Mock is free."""
    names = [name for name in request.app.state.providers if name != "mock"]
    # Replace character and Upscale can spend the free GPU quota even when Wan videos aren't offered.
    tools = (request.app.state.upscaler, request.app.state.replacer)
    if "hf_space" not in names and settings.hf_token and any(t and t.cost_basis == "gpu_quota" for t in tools):
        names.append("hf_space")
    return UsageOut(providers=[_provider_usage(name) for name in names])


def _provider_usage(name: str) -> ProviderUsageOut:
    if name == "hf_space":
        try:
            quota = usage.hf_gpu_quota(settings.hf_token)
        except Exception as exc:
            log.warning("Couldn't read the ZeroGPU quota: %s", exc)
            return ProviderUsageOut(id=name, note="Couldn't check the free GPU quota right now.")
        return ProviderUsageOut(
            id=name,
            gpu_quota=GpuQuotaOut(
                remaining_seconds=round(quota.remaining_seconds, 1),
                total_seconds=quota.total_seconds,
                resets_at=quota.resets_at.isoformat() if quota.resets_at else None,
            ),
        )

    spent = usage.spending(name)
    result = ProviderUsageOut(id=name, spending=SpendingOut(today_usd=spent.today_usd, month_usd=spent.month_usd))
    if name == "xai" and settings.xai_management_key and settings.xai_team_id:
        try:
            result.credit_usd = usage.xai_credit_usd(settings.xai_management_key, settings.xai_team_id)
        except Exception as exc:
            log.warning("Couldn't read the xAI credit: %s", exc)
            result.note = "Couldn't check the xAI credit right now."
    return result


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
    prompt: str = Form(
        ..., description="Describe the motion you want (up to 500 characters; 2000 for h3)", max_length=H3_MAX_PROMPT_LENGTH
    ),
    duration_seconds: float | None = Form(
        None, description="Video length in seconds. Allowed range: see /api/health capabilities."
    ),
    seed: int | None = Form(
        None, ge=0, le=MAX_SEED, description="Reuse a seed to reproduce a result (if the provider supports it)."
    ),
    quality: str | None = Form(None, description="Quality option id (if the provider has any)."),
    provider: str | None = Form(None, description="Provider id from /api/health. Empty = the default."),
) -> JobCreated:
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please describe the motion you want.")

    provider = _pick_provider(request, provider).video
    duration, quality = _validate_settings(provider.capabilities, duration_seconds, seed, quality)
    if len(prompt) > MAX_PROMPT_LENGTH and provider.name != "h3":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"The prompt is too long: keep it under {MAX_PROMPT_LENGTH} characters."
        )
    _check_gpu_ready(provider)

    job_id = uuid.uuid4().hex
    image_filename = await _save_image(image, job_id)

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


@app.post(
    "/api/edits",
    response_model=JobCreated,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["jobs"],
    summary="Edit an image",
)
async def create_edit(
    request: Request,
    background_tasks: BackgroundTasks,
    image: UploadFile = File(..., description="JPEG, PNG or WebP image to edit"),
    prompt: str = Form(..., description="What to change, e.g. 'make it an oil painting'", max_length=MAX_PROMPT_LENGTH),
    seed: int | None = Form(
        None, ge=0, le=MAX_SEED, description="Reuse a seed to reproduce an edit (if the editor supports it)."
    ),
    quality: str | None = Form(None, description="Quality option id (see the provider's image_edit in /api/health)."),
    provider: str | None = Form(None, description="Provider id from /api/health. Empty = the default."),
) -> JobCreated:
    """Starts an image-edit job. Poll GET /api/jobs/{id} like a video job; the result is `edited_image_url`."""
    entry = _pick_provider(request, provider)
    editor = entry.editor
    if editor is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"{entry.video.label} can't edit images. Pick another model."
        )

    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Please describe the edit you want.")
    if seed is not None and not editor.capabilities.supports_seed:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "This image editor doesn't support seeds. Leave the seed empty."
        )
    quality = _validate_edit_quality(editor.capabilities, quality)

    job_id = uuid.uuid4().hex
    image_filename = await _save_image(image, job_id)

    db.create_job(
        prompt=prompt,
        provider=editor.name,
        image_filename=image_filename,
        duration_seconds=0,  # images have no length
        seed=seed,
        quality=quality,
        job_id=job_id,
        kind="image",
    )
    background_tasks.add_task(run_edit_job, job_id, editor)
    return JobCreated(job_id=job_id, status="queued")


@app.get("/api/jobs", response_model=list[JobOut], tags=["jobs"])
def list_jobs(
    limit: int = Query(50, ge=1, le=200),
    kind: str | None = Query(None, pattern="^(video|image)$", description="Only videos or only image edits."),
    starred: bool | None = Query(None, description="Only starred (true) or unstarred (false) jobs."),
    q: str | None = Query(None, max_length=100, description="Search the prompts and titles."),
    before: str | None = Query(None, description="created_at of the last job you have: returns the next page."),
) -> list[JobOut]:
    """History, newest first. Deleted jobs are left out."""
    search = q.strip() if q else None
    rows = db.list_jobs(limit, kind=kind, starred=starred, search=search or None, before=before)
    return [JobOut.from_row(row) for row in rows]


@app.get("/api/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def get_job(job_id: str) -> JobOut:
    return JobOut.from_row(_visible_job(job_id))


@app.patch("/api/jobs/{job_id}", response_model=JobOut, tags=["history"])
def update_job(job_id: str, changes: JobUpdate) -> JobOut:
    """Rename or star a job. Send only the fields that change."""
    _visible_job(job_id)
    fields = {}
    if "title" in changes.model_fields_set:
        fields["title"] = (changes.title or "").strip() or None
    if changes.starred is not None:
        fields["starred"] = 1 if changes.starred else 0
    if fields:
        db.update_job(job_id, **fields)
    return JobOut.from_row(db.get_job(job_id))


@app.delete("/api/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["history"])
def delete_job(job_id: str) -> Response:
    """Delete a job and its files. Jobs still queued or running can't be deleted yet."""
    row = _visible_job(job_id)
    if row["status"] in ("queued", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This job is still running. Delete it once it has finished.")
    _delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/jobs/delete", response_model=DeletedJobs, tags=["history"])
def delete_jobs(request: DeleteJobs) -> DeletedJobs:
    """Delete several jobs at once. Unfinished or unknown ones are skipped, not an error."""
    deleted, skipped = [], []
    for job_id in dict.fromkeys(request.ids):  # each id once, in order
        row = db.get_job(job_id)
        if row is None or row["deleted_at"] or row["status"] in ("queued", "running"):
            skipped.append(job_id)
            continue
        _delete(row)
        deleted.append(job_id)
    return DeletedJobs(deleted=deleted, skipped=skipped)


# ---------------------------------------------------------------------------
# Tools: make something new from a finished result. Each one is a new job
# (a new history item); the original stays as it was.
# ---------------------------------------------------------------------------


@app.post("/api/jobs/{job_id}/upscale", response_model=JobCreated, status_code=status.HTTP_202_ACCEPTED, tags=["tools"])
def upscale_job(job_id: str, request: Request, background_tasks: BackgroundTasks) -> JobCreated:
    """Make a finished image or video bigger and sharper (SeedVR2). Uses free GPU quota."""
    upscaler: Upscaler | None = request.app.state.upscaler
    if upscaler is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upscaling isn't set up on this server.")
    parent = _finished_parent(job_id)
    if parent["kind"] == "video":
        info = _probe(parent)
        if min(info.width, info.height) >= upscaler.video_short_side:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"This video is already {min(info.width, info.height)}p, as big as the upscaler makes videos.",
            )
        if info.frames > upscaler.max_video_frames + 1:
            longest = upscaler.max_video_frames / info.fps
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Upscaling works on videos up to {longest:.0f} s. This one is {info.duration:.1f} s. "
                "Upscale a clip before you extend it.",
            )
    _check_gpu_quota(upscaler)
    _check_gpu_ready(upscaler)
    new_id = _new_tool_job(parent, "upscale")
    background_tasks.add_task(run_upscale_job, new_id, upscaler)
    return JobCreated(job_id=new_id, status="queued")


@app.post("/api/jobs/{job_id}/smooth", response_model=JobCreated, status_code=status.HTTP_202_ACCEPTED, tags=["tools"])
def smooth_job(job_id: str, background_tasks: BackgroundTasks) -> JobCreated:
    """Smoother motion: doubles the frame rate (up to 60 fps). Runs on this server: free, no GPU."""
    parent = _finished_parent(job_id, video_only=True)
    info = _probe(parent)
    if info.fps >= 50:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"This video is already smooth ({info.fps:g} frames a second)."
        )
    new_id = _new_tool_job(parent, "smooth")
    background_tasks.add_task(run_smooth_job, new_id)
    return JobCreated(job_id=new_id, status="queued")


@app.post("/api/jobs/{job_id}/extend", response_model=JobCreated, status_code=status.HTTP_202_ACCEPTED, tags=["tools"])
def extend_job(job_id: str, body: ExtendRequest, request: Request, background_tasks: BackgroundTasks) -> JobCreated:
    """
    Make the video longer: a new clip starts from its last frame (same model and
    quality) and is joined on. Costs what a new clip costs on that model.
    """
    parent = _finished_parent(job_id, video_only=True)
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Describe what happens next.")
    entry = request.app.state.providers.get(parent["provider"])
    if entry is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The model that made this video isn't on offer any more, so it can't be extended."
        )
    duration, quality = _validate_settings(entry.video.capabilities, body.duration_seconds, None, parent["quality"])
    _check_gpu_ready(entry.video)
    info = _probe(parent)
    if info.duration + duration > MAX_EXTENDED_SECONDS + 0.5:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Videos can be extended up to {MAX_EXTENDED_SECONDS} s. This one is already {info.duration:.0f} s.",
        )

    new_id = uuid.uuid4().hex
    start_frame = f"{new_id}.png"
    try:
        media.last_frame(settings.videos_dir / parent["video_filename"], settings.uploads_dir / start_frame)
    except ProviderError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.create_job(
        prompt=prompt,
        provider=parent["provider"],
        image_filename=start_frame,
        duration_seconds=duration,  # the new clip's length; the job runner sets the total at the end
        quality=quality,
        job_id=new_id,
        action="extend",
        parent_id=parent["id"],
    )
    background_tasks.add_task(run_extend_job, new_id, entry.video)
    return JobCreated(job_id=new_id, status="queued")


def _finished_parent(job_id: str, video_only: bool = False) -> dict:
    row = _visible_job(job_id)
    if row["status"] != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "This isn't finished yet.")
    if video_only and row["kind"] != "video":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This only works on videos.")
    return row


def _probe(row: dict) -> media.VideoInfo:
    try:
        return media.probe(settings.videos_dir / row["video_filename"])
    except ProviderError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _check_gpu_quota(upscaler: Upscaler) -> None:
    """Say so straight away if there isn't enough free GPU time left, instead of failing later."""
    if not upscaler.gpu_seconds or not settings.hf_token:
        return
    try:
        quota = usage.hf_gpu_quota(settings.hf_token)
    except Exception as exc:  # can't check: let the job try
        log.warning("Couldn't read the ZeroGPU quota: %s", exc)
        return
    if quota.remaining_seconds < upscaler.gpu_seconds:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Upscaling needs {upscaler.gpu_seconds} s of free GPU time and {quota.remaining_seconds:.0f} s "
            "are left today. The quota refills about a day after you first used it.",
        )


def _new_tool_job(parent: dict, action: str) -> str:
    """A new job with the same prompt and settings as `parent`, owning a copy of its photo."""
    new_id = uuid.uuid4().hex
    source = settings.uploads_dir / parent["image_filename"]
    image_filename = f"{new_id}{source.suffix}"
    # Each job owns its files, so deleting one never breaks another.
    shutil.copyfile(source, settings.uploads_dir / image_filename)
    db.create_job(
        prompt=parent["prompt"],
        provider=parent["provider"],
        image_filename=image_filename,
        duration_seconds=parent["duration_seconds"],
        seed=parent["seed"],
        quality=parent["quality"],
        job_id=new_id,
        kind=parent["kind"],
        action=action,
        parent_id=parent["id"],
    )
    return new_id


def _visible_job(job_id: str) -> dict:
    row = db.get_job(job_id)
    if row is None or row["deleted_at"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    return row


def _delete(row: dict) -> None:
    """Remove a job's files and hide it. The row stays, so spending totals don't change."""
    files = [
        settings.uploads_dir / row["image_filename"],
        settings.videos_dir / row["video_filename"] if row["video_filename"] else None,
        settings.edits_dir / row["edited_filename"] if row["edited_filename"] else None,
        settings.uploads_dir / row["scene_filename"] if row["scene_filename"] else None,
        *(settings.uploads_dir / name for name in json.loads(row["ref_filenames"] or "[]")),
    ]
    for path in files:
        if path is not None:
            path.unlink(missing_ok=True)
    db.mark_deleted(row["id"])
    log.info("Job %s deleted", row["id"])


def _pick_provider(request: Request, name: str | None) -> ProviderEntry:
    """The provider the request asked for, or the default one."""
    providers: dict[str, ProviderEntry] = request.app.state.providers
    entry = providers.get((name or request.app.state.default_provider).strip().lower())
    if entry is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown model '{name}'. Choose one of: {', '.join(providers)}.",
        )
    return entry


def _check_gpu_ready(provider) -> None:
    """Your own GPU must be on and ready before a job is queued for it."""
    gpu = getattr(provider, "gpu", None)
    if gpu is None:
        return
    try:
        gpu.target()
    except ProviderError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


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


def _validate_edit_quality(caps: ImageEditCapabilities, quality: str | None) -> str | None:
    option = caps.quality(quality)
    if caps.qualities and option is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown quality '{quality}'. Choose one of: {', '.join(q.id for q in caps.qualities)}.",
        )
    if not caps.qualities and quality is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "This AI provider has no quality options. Leave quality empty."
        )
    return option.id if option else None


async def _save_image(image: UploadFile, job_id: str) -> str:
    """Check the upload's type, save it as uploads/<job_id>.<ext> and return that file name."""
    image_filename = f"{job_id}{image_extension(image)}"
    await save_upload(image, settings.uploads_dir / image_filename, settings.max_upload_mb)
    return image_filename
