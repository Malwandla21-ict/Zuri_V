"""
The job runner: does the slow work after the API has already answered.

Flow:  POST /api/jobs (or /api/edits) -> job saved as "queued" -> client gets job_id at once
       background:      "queued" -> "running" -> "done" (or "failed")
       client polls GET /api/jobs/{id} every few seconds to watch progress.
"""

import json
import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from . import db, media
from .config import settings
from .providers import GenerationOptions, ImageEditor, ProviderError, VideoProvider
from .upscale import Upscaler

if TYPE_CHECKING:  # replace.py imports this module for its route, so only import it for type hints
    from .replace import CharacterReplacer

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
            result = editor.edit(image_path, job["prompt"], job["quality"], job["seed"])
        except Exception as exc:
            _record_failure(job_id, exc)
            return

        edited_filename = f"{job_id}{result.extension}"
        (settings.edits_dir / edited_filename).write_bytes(result.content)
        if result.extension not in (".png", ".jpg"):
            edited_filename = _as_png(settings.edits_dir / edited_filename)
        db.update_job(
            job_id,
            status="done",
            edited_filename=edited_filename,
            seed=result.seed,
            cost_usd=result.cost_usd,
            progress=100,
        )
        log.info("Edit job %s done", job_id)


def _as_png(path) -> str:
    """
    Qwen sends WebP, which many apps (and some video services) don't take.
    Convert it to PNG, which works everywhere. Returns the file name to keep.
    """
    png = path.with_suffix(".png")
    try:
        media.to_png(path, png)
    except ProviderError:
        log.warning("Couldn't convert %s to PNG; keeping it as it is", path.name)
        return path.name
    path.unlink(missing_ok=True)
    return png.name


def run_replace_job(job_id: str, replacer: "CharacterReplacer") -> None:
    """Replace character: the scene clip and the character photo were saved when the job was created."""
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return

    with _generation_lock:
        db.update_job(job_id, status="running")
        video_filename = f"{job_id}.mp4"
        output = settings.videos_dir / video_filename
        try:
            replacer.replace(
                settings.uploads_dir / job["scene_filename"],
                settings.uploads_dir / job["image_filename"],
                output,
                job["replace_mode"],
                int(job["duration_seconds"]),
                job["quality"],
            )
            length = media.probe(output).duration
        except Exception as exc:
            output.unlink(missing_ok=True)
            _record_failure(job_id, exc)
            return
        db.update_job(
            job_id, status="done", video_filename=video_filename, progress=100, duration_seconds=round(length, 2)
        )
        log.info("Replace job %s done", job_id)


def run_reference_job(job_id: str, provider) -> None:
    """Reference to Video (H3 on your GPU): the character photos were copied to uploads/ with the job."""
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return

    with _generation_lock:
        db.update_job(job_id, status="running")
        video_filename = f"{job_id}.mp4"
        output = settings.videos_dir / video_filename
        references = [settings.uploads_dir / name for name in json.loads(job["ref_filenames"] or "[]")]
        options = GenerationOptions(duration_seconds=job["duration_seconds"], seed=job["seed"], quality=job["quality"])

        def report_progress(percent: int) -> None:
            db.update_job(job_id, progress=percent)

        try:
            result = provider.generate_from_references(
                references, job["prompt"], job["aspect"] or "portrait", output, options, report_progress
            )
        except Exception as exc:
            output.unlink(missing_ok=True)
            _record_failure(job_id, exc)
            return
        db.update_job(
            job_id, status="done", video_filename=video_filename, seed=result.seed, cost_usd=result.cost_usd, progress=100
        )
        log.info("Reference job %s done", job_id)


# ---------------------------------------------------------------------------
# Tools: new jobs made from a finished job's result (upscale, smooth, extend).
# Each makes a new history item and leaves the original as it was.
# ---------------------------------------------------------------------------


def run_upscale_job(job_id: str, upscaler: Upscaler) -> None:
    def work(job: dict, parent: dict, _progress: Callable[[int], None]) -> dict[str, Any]:
        if job["kind"] == "image":
            source = settings.edits_dir / parent["edited_filename"]
            converted = None
            if source.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                converted = settings.edits_dir / f"{job_id}.source.png"
                media.to_png(source, converted)
                source = converted
            name = f"{job_id}.png"
            try:
                upscaler.upscale(source, settings.edits_dir / name, None)
            finally:
                if converted:
                    converted.unlink(missing_ok=True)
            return {"edited_filename": name}

        source = settings.videos_dir / parent["video_filename"]
        info = media.probe(source)
        name = f"{job_id}.mp4"
        raw = settings.videos_dir / f"{job_id}.upscaled.mp4"
        try:
            upscaler.upscale(source, raw, info.fps, on_progress=_progress)
            if info.has_audio:  # the upscaler drops the sound, so put it back
                media.copy_audio(raw, source, settings.videos_dir / name)
            else:
                raw.replace(settings.videos_dir / name)
        finally:
            raw.unlink(missing_ok=True)
        return {"video_filename": name}

    _run_tool(job_id, "Upscale", work)


def run_video_upscale_job(job_id: str, upscaler: Upscaler, target: int) -> None:
    """An uploaded video, upscaled on your GPU (video_upscale.py). Like run_upscale_job, without an original job."""
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return
    with _generation_lock:
        db.update_job(job_id, status="running")
        source = settings.uploads_dir / job["scene_filename"]
        name = f"{job_id}.mp4"
        raw = settings.videos_dir / f"{job_id}.upscaled.mp4"
        try:
            info = media.probe(source)
            upscaler.upscale(source, raw, info.fps, target=target, on_progress=lambda p: db.update_job(job_id, progress=p))
            if info.has_audio:  # put the original sound back
                media.copy_audio(raw, source, settings.videos_dir / name)
            else:
                raw.replace(settings.videos_dir / name)
        except Exception as exc:
            _record_failure(job_id, exc)
            return
        finally:
            raw.unlink(missing_ok=True)
        db.update_job(job_id, status="done", progress=100, video_filename=name)
        log.info("Upscale job %s done", job_id)


def run_smooth_job(job_id: str) -> None:
    def work(job: dict, parent: dict, _progress: Callable[[int], None]) -> dict[str, Any]:
        source = settings.videos_dir / parent["video_filename"]
        name = f"{job_id}.mp4"
        media.smooth(source, settings.videos_dir / name, media.probe(source))
        return {"video_filename": name}

    _run_tool(job_id, "Smooth", work)


def run_extend_job(job_id: str, provider: VideoProvider) -> None:
    """Make the next clip from the original's last frame, then join the two into one video."""

    def work(job: dict, parent: dict, progress: Callable[[int], None]) -> dict[str, Any]:
        clip = settings.videos_dir / f"{job_id}.clip.mp4"
        name = f"{job_id}.mp4"
        options = GenerationOptions(duration_seconds=job["duration_seconds"], quality=job["quality"])
        try:
            # job's image is the original's last frame, saved when the job was created.
            result = provider.generate(
                settings.uploads_dir / job["image_filename"],
                job["prompt"],
                clip,
                options,
                lambda percent: progress(min(95, round(percent * 0.95))),  # the last 5% is joining
            )
            media.join(settings.videos_dir / parent["video_filename"], clip, settings.videos_dir / name)
        finally:
            clip.unlink(missing_ok=True)
        total = media.probe(settings.videos_dir / name).duration
        return {"video_filename": name, "seed": result.seed, "cost_usd": result.cost_usd, "duration_seconds": round(total, 2)}

    _run_tool(job_id, "Extend", work)


def _run_tool(job_id: str, what: str, work: Callable[[dict, dict, Callable[[int], None]], dict[str, Any]]) -> None:
    job = db.get_job(job_id)
    if job is None:
        log.error("Job %s vanished before it could run", job_id)
        return

    last_progress = -1

    def report_progress(percent: int) -> None:
        nonlocal last_progress
        if percent != last_progress:
            last_progress = percent
            db.update_job(job_id, progress=percent)

    with _generation_lock:
        db.update_job(job_id, status="running")
        parent = db.get_job(job["parent_id"])
        try:
            if parent is None or parent["deleted_at"]:
                raise ProviderError("The original was deleted before this could start.")
            fields = work(job, parent, report_progress)
        except Exception as exc:
            _record_failure(job_id, exc)
            return
        db.update_job(job_id, status="done", progress=100, **fields)
        log.info("%s job %s done", what, job_id)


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
