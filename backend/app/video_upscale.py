"""
Upscale any video on your own GPU: upload it, pick 720p or 1080p, download the result.

The video can be any length: you pick up to 30 s of it (start_seconds + seconds) and only
that part is cut out (at full size, nearly lossless) and upscaled.

It becomes a normal Zuri job (action "upscale" with no original job), so it shows in the
Result card and History like everything else. The uploaded video is kept as the job's
"before" clip (scene_filename) and its first frame as the job's picture.
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from . import db, media
from .config import settings
from .jobs import run_video_upscale_job
from .providers import ProviderError
from .replace import ALLOWED_VIDEO_TYPES, _probe_upload
from .schemas import JobCreated
from .uploads import save_upload

router = APIRouter(prefix="/api/upscale", tags=["tools"])


@router.post("", response_model=JobCreated, status_code=status.HTTP_202_ACCEPTED)
async def upscale_video(
    request: Request,
    background_tasks: BackgroundTasks,
    video: UploadFile = File(..., description="MP4, MOV, WebM or MKV"),
    target: int = Form(1080, description="Short side of the result: 720 or 1080"),
    start_seconds: float = Form(0, ge=0, description="Where in the video to start, in seconds."),
    seconds: float | None = Form(None, gt=0, description="How much to upscale, up to 30 s. Empty = as much as fits."),
) -> JobCreated:
    """Upscale an uploaded video (up to 30 s of it) with SeedVR2 7B on your rented GPU."""
    from .gpu_upscale import MAX_SECONDS, VIDEO_TARGETS, GpuUpscaler

    upscaler = request.app.state.upscaler
    if not isinstance(upscaler, GpuUpscaler):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upscaling uploads needs your GPU (set RUNPOD_API_KEY).")
    if target not in VIDEO_TARGETS:
        raise _invalid("Pick 720p or 1080p.")
    try:
        upscaler.gpu.target()
    except ProviderError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    extension = ALLOWED_VIDEO_TYPES.get(video.content_type or "")
    if extension is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload an MP4, MOV, WebM or MKV video.")

    job_id = uuid.uuid4().hex
    upload = settings.uploads_dir / f"{job_id}.upload{extension}"
    source_name = f"{job_id}.source.mp4"
    picture_name = f"{job_id}.png"
    source = settings.uploads_dir / source_name
    try:
        await save_upload(video, upload, settings.max_video_upload_mb)
        info = await _probe_upload(upload)
        short = min(info.width, info.height)
        if short >= target:
            raise _invalid(f"This video is already {short}p. Pick a bigger size, or it has nothing to gain.")
        if start_seconds >= info.duration - 0.2:
            raise _invalid(f"The video is only {info.duration:.1f} s long. Start earlier.")
        length = min(seconds or MAX_SECONDS, MAX_SECONDS, info.duration - start_seconds)
        try:
            await run_in_threadpool(media.trim, upload, source, start_seconds, length)
            info = await _probe_upload(source)
        except ProviderError as exc:
            raise _invalid("Couldn't cut this video. Please try another file.") from exc
        if info.frames > upscaler.max_video_frames + 1:  # a safety net: trim caps the length and frame rate
            raise _invalid(f"This part is {info.duration:.0f} s long. Upscaling takes up to {MAX_SECONDS} s at a time.")
        try:
            await run_in_threadpool(media.first_frame, source, settings.uploads_dir / picture_name)
        except ProviderError as exc:
            raise _invalid("Couldn't read this video. Please try another file.") from exc
    except Exception:
        source.unlink(missing_ok=True)
        (settings.uploads_dir / picture_name).unlink(missing_ok=True)
        raise
    finally:
        upload.unlink(missing_ok=True)  # only the chosen part is kept

    title = (video.filename or "Video").rsplit(".", 1)[0][:120]
    db.create_job(
        prompt=title,
        provider=upscaler.name,
        image_filename=picture_name,
        duration_seconds=round(info.duration, 2),
        quality=f"{target}p",
        job_id=job_id,
        kind="video",
        action="upscale",
        scene_filename=source_name,
    )
    background_tasks.add_task(run_video_upscale_job, job_id, upscaler, target)
    return JobCreated(job_id=job_id, status="queued")


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)
