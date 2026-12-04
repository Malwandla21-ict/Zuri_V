"""
The job runner: does the slow work after the API has already answered.

Flow:  POST /api/jobs (or /api/edits) -> job saved as "queued" -> client gets job_id at once
       background:      "queued" -> "running" -> "done" (or "failed")
       client polls GET /api/jobs/{id} every few seconds to watch progress.
"""

import logging
import threading

from . import db
from .config import settings
from .providers import GenerationOptions, ImageEditor, ProviderError, VideoProvider

log = logging.getLogger(__name__)

# Only one generation at a time: the free GPU quota is tiny, and for paid
# providers it stops a double-click from spending twice in parallel.
# Extra jobs wait here as "queued".
_generation_lock = threading.Lock()


def run_job(job_id: str, provider: VideoProvider) -> None:
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return

    with _generation_lock:
        db.update_job(job_id, status="running")
        _run_video(job, provider)


def _run_video(job: dict, provider: VideoProvider) -> None:
    job_id = job["id"]
    image_path = settings.uploads_dir / job["image_filename"]
    video_filename = f"{job_id}.mp4"
    output_path = settings.videos_dir / video_filename
    options = GenerationOptions(duration_seconds=job["duration_seconds"], seed=job["seed"], quality=job["quality"])

    last_progress = -1

    def report_progress(percent: int) -> None:
        nonlocal last_progress
        if percent != last_progress:  # skip a database write when nothing changed
            last_progress = percent
            db.update_job(job_id, progress=percent)

    try:
        result = provider.generate(image_path, job["prompt"], output_path, options, report_progress)
    except Exception as exc:
        _record_failure(job_id, exc)
        return

    db.update_job(
        job_id,
        status="done",
        video_filename=video_filename,
        seed=result.seed,
        cost_usd=result.cost_usd,
        progress=100,
    )
    log.info("Job %s done", job_id)


def run_edit_job(job_id: str, editor: ImageEditor) -> None:
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return

    with _generation_lock:
        db.update_job(job_id, status="running")
        image_path = settings.uploads_dir / job["image_filename"]
        try:
            result = editor.edit(image_path, job["prompt"], job["quality"])
        except Exception as exc:
            _record_failure(job_id, exc)
            return

        edited_filename = f"{job_id}{result.extension}"
        (settings.edits_dir / edited_filename).write_bytes(result.content)
        db.update_job(
            job_id, status="done", edited_filename=edited_filename, cost_usd=result.cost_usd, progress=100
        )
        log.info("Edit job %s done", job_id)


def _record_failure(job_id: str, exc: Exception) -> None:
    if isinstance(exc, ProviderError):
        # Expected failures (quota, Space down...): the message is already user-friendly.
        log.info("Job %s failed (%s): %s", job_id, exc.code, exc)
        db.update_job(job_id, status="failed", error_code=exc.code, error_message=str(exc))
    else:
        # Unexpected bug: log the full details, but show the user something generic.
        log.error("Job %s crashed", job_id, exc_info=exc)
        db.update_job(
            job_id,
            status="failed",
            error_code="internal_error",
            error_message="Something went wrong on our side. Please try again.",
        )
