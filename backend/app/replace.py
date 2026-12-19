"""
Replace character: put your own character into a video, in place of the person in it.

Wan 2.2 Animate (by the Wan team at Alibaba) does it in one model. It tracks the
person in the clip (body pose, face and expressions, where they are in each frame),
cuts them out and draws the character from ONE reference photo in their place,
then relights it to match the scene. It has two modes:

  swap    "Character Swap": the clip's background stays; your character replaces the person.
  motion  "Pose Retarget": your photo comes to life with the clip's moves, in the photo's own setting.

It runs on a free Hugging Face ZeroGPU Space, so it spends the same daily GPU quota
as Wan videos, Qwen edits and SeedVR2. A rented GPU later only needs a new class here.
"""

import logging
import shutil
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import db, media, usage
from .config import Settings, settings
from .jobs import run_replace_job
from .providers import ProviderError
from .schemas import JobCreated
from .uploads import image_extension, save_upload

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/replacements", tags=["replace character"])

ReplaceMode = Literal["swap", "motion"]

MODE_LABELS: dict[str, str] = {"swap": "Character swap", "motion": "Copy the moves"}

ALLOWED_VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
}


class ReplaceQuality(BaseModel):
    id: str
    label: str
    size: str  # output size for a landscape clip; portrait clips are the same size turned upright


class CharacterReplacer(ABC):
    name: str  # stored as the job's provider
    label: str
    cost_basis: Literal["free", "gpu_quota", "usd"]
    min_seconds: int = 2
    max_seconds: int = 20
    default_seconds: int = 3
    qualities: tuple[ReplaceQuality, ...]

    def gpu_seconds(self, seconds: int, quality: str) -> int | None:
        """GPU quota a run reserves (you must have this much left), or None when it uses none."""
        return None

    def quality(self, quality_id: str | None) -> ReplaceQuality | None:
        if quality_id is None:
            return self.qualities[0]
        return next((q for q in self.qualities if q.id == quality_id), None)

    @abstractmethod
    def replace(self, scene: Path, photo: Path, destination: Path, mode: str, seconds: int, quality: str) -> None:
        """Make the video into `destination` (.mp4). Blocking: it can take minutes."""


# GPU seconds the Space asks ZeroGPU for, per clip length at Medium Res. Copied from
# calculate_time_required() in the Space's app.py. Low Res asks for half. The Space runs
# on "xlarge" GPUs, which count double against the quota, so in quota terms:
# Low Res = this number, Medium Res = twice it.
_SPACE_SECONDS = {
    2: 110, 3: 150, 4: 150, 5: 150, 6: 210, 7: 220, 8: 260, 9: 270, 10: 270, 11: 320,
    12: 340, 13: 360, 14: 390, 15: 390, 16: 450, 17: 460, 18: 470, 19: 480, 20: 500,
}


class WanAnimateReplacer(CharacterReplacer):
    name = "wan_animate"
    label = "Wan 2.2 Animate on Hugging Face"
    cost_basis = "gpu_quota"
    qualities = (
        ReplaceQuality(id="low", label="Low", size="640 × 360"),
        ReplaceQuality(id="medium", label="Medium", size="832 × 480"),
    )
    _SPACE_MODES = {"swap": "Character Swap", "motion": "Pose Retarget"}
    _SPACE_QUALITIES = {"low": "Low Res", "medium": "Medium Res"}

    def __init__(self, token: str | None, space_id: str):
        self.token = token
        self.space_id = space_id

    def gpu_seconds(self, seconds: int, quality: str) -> int | None:
        base = _SPACE_SECONDS.get(seconds)
        if base is None:
            return None
        return base * (2 if quality == "medium" else 1)

    def replace(self, scene: Path, photo: Path, destination: Path, mode: str, seconds: int, quality: str) -> None:
        from gradio_client import Client, handle_file

        from .providers.hf_space import _friendly_error

        try:
            client = Client(self.space_id, token=self.token, verbose=False)
        except Exception as exc:
            log.exception("Could not connect to Space %s", self.space_id)
            raise ProviderError(
                "Wan Animate is unavailable right now (the free Space may be asleep or restarting). "
                "Please try again in a few minutes."
            ) from exc
        try:
            result = client.predict(
                input_video=handle_file(str(scene)),
                max_duration_s=seconds,
                edited_frame=handle_file(str(photo)),
                rc_str=self._SPACE_MODES[mode],
                resolution_choice=self._SPACE_QUALITIES[quality],
                api_name="/animate_scene",
            )
        except Exception as exc:
            raise _friendly_error(
                exc,
                "video",
                fallback=(
                    "Wan Animate couldn't make this video. It works best with one person who stays clearly in "
                    "view, and a sharp photo of one character. See the tips under the form."
                ),
            ) from exc

        # (edited video, pose, background, mask, face). A video is a path or {"video": path}.
        video = result[0] if isinstance(result, (list, tuple)) else result
        path = video.get("video") if isinstance(video, dict) else video
        if not path or not Path(path).is_file():
            raise ProviderError("Wan Animate finished but didn't send a video back. Please try again.")
        shutil.copyfile(path, destination)


class MockReplacer(CharacterReplacer):
    """For UI work and tests: hands the scene clip back unchanged. Free, no AI."""

    name = "mock_replace"
    label = "Mock (scene clip unchanged)"
    cost_basis = "free"
    qualities = (
        ReplaceQuality(id="low", label="Low", size="640 × 360"),
        ReplaceQuality(id="medium", label="Medium", size="832 × 480"),
    )

    def __init__(self, delay_seconds: float = 0):
        self.delay_seconds = delay_seconds

    def replace(self, scene: Path, photo: Path, destination: Path, mode: str, seconds: int, quality: str) -> None:
        time.sleep(self.delay_seconds)
        shutil.copyfile(scene, destination)


def create_replacer(settings: Settings) -> CharacterReplacer | None:
    """
    REPLACER=gpu|wan_animate|mock|none. By default: H3 Character Swap on your rented GPU when
    there's a Runpod key, else Wan Animate when there's a Hugging Face token, else the mock.
    """
    choice = settings.replacer or ("gpu" if settings.runpod_api_key else "wan_animate" if settings.hf_token else "mock")
    if choice == "gpu":
        from .gpu import get_gpu_manager
        from .gpu_replace import GpuReplacer

        if not settings.runpod_api_key:
            raise ValueError("REPLACER=gpu needs RUNPOD_API_KEY.")
        return GpuReplacer(get_gpu_manager(settings))
    if choice == "wan_animate":
        return WanAnimateReplacer(settings.hf_token, settings.hf_animate_space_id)
    if choice == "mock":
        return MockReplacer(settings.mock_delay_seconds)
    if choice == "none":
        return None
    raise ValueError(f"Unknown REPLACER '{choice}'. Use gpu, wan_animate, mock or none.")


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


@router.post("", response_model=JobCreated, status_code=status.HTTP_202_ACCEPTED, summary="Replace a character")
async def create_replacement(
    request: Request,
    background_tasks: BackgroundTasks,
    video: UploadFile = File(..., description="The scene: MP4, MOV or WebM with the person to replace"),
    image: UploadFile = File(..., description="ONE photo of your character (JPEG, PNG or WebP)"),
    mode: ReplaceMode = Form("swap", description="swap: into the clip's scene. motion: copy the clip's moves."),
    duration_seconds: int = Form(..., description="How many seconds of the clip to use."),
    start_seconds: float = Form(0, ge=0, description="Where in the clip to start, in seconds."),
    quality: str | None = Form(None, description="low or medium. Empty = low."),
    character_id: str | None = Form(None, description="The saved character the photo belongs to, if any."),
    consent: bool = Form(False, description="For a photo that isn't a saved character: it's you, an adult who agreed, or invented."),
) -> JobCreated:
    """
    Starts a Replace character job. Only the chosen seconds of the clip are kept (and sent
    to the AI). Poll GET /api/jobs/{id} like any job; the result is `video_url`.
    """
    replacer: CharacterReplacer | None = request.app.state.replacer
    if replacer is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Replace character isn't set up on this server.")
    if not replacer.min_seconds <= duration_seconds <= replacer.max_seconds:
        raise _invalid(f"Length must be between {replacer.min_seconds} and {replacer.max_seconds} seconds.")
    option = replacer.quality(quality)
    if option is None:
        raise _invalid(f"Unknown quality '{quality}'. Choose one of: {', '.join(q.id for q in replacer.qualities)}.")

    character_name = None
    if character_id:
        with db.connect() as conn:
            row = conn.execute("SELECT name FROM characters WHERE id = ?", (character_id,)).fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Character not found.")
        character_name = row["name"]  # its consent was given when it was added
    elif not consent:
        raise _invalid("Please confirm the photo is you, an adult who agreed to it, or a character you invented.")

    video_extension = ALLOWED_VIDEO_TYPES.get(video.content_type or "")
    if video_extension is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload an MP4, MOV or WebM video.")
    photo_extension = image_extension(image)

    _check_gpu_quota(replacer, duration_seconds, option.id)
    if getattr(replacer, "gpu", None) is not None:  # your own GPU must be on and ready
        try:
            replacer.gpu.target()
        except ProviderError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    job_id = uuid.uuid4().hex
    upload = settings.uploads_dir / f"{job_id}.upload{video_extension}"
    scene_filename = f"{job_id}.scene.mp4"
    photo_filename = f"{job_id}{photo_extension}"
    try:
        await save_upload(video, upload, settings.max_video_upload_mb)
        info = await _probe_upload(upload)
        if info.duration + 0.05 < replacer.min_seconds:
            raise _invalid(f"This video is {info.duration:.1f} s long. It needs at least {replacer.min_seconds} s.")
        if start_seconds + duration_seconds > info.duration + 0.25:
            raise _invalid(
                f"The video is {info.duration:.1f} s long, so {duration_seconds} s from {start_seconds:.1f} s doesn't fit. "
                "Start earlier or pick a shorter length."
            )
        try:
            await run_in_threadpool(media.cut_scene, upload, settings.uploads_dir / scene_filename, start_seconds, duration_seconds)
        except ProviderError as exc:
            raise _invalid("Couldn't cut this video. Please try another file.") from exc
        await save_upload(image, settings.uploads_dir / photo_filename, settings.max_upload_mb)
    except Exception:
        (settings.uploads_dir / scene_filename).unlink(missing_ok=True)
        raise
    finally:
        upload.unlink(missing_ok=True)

    label = MODE_LABELS[mode]
    db.create_job(
        prompt=f"{label}: {character_name}" if character_name else label,
        provider=replacer.name,
        image_filename=photo_filename,
        duration_seconds=duration_seconds,
        quality=option.id,
        job_id=job_id,
        kind="video",
        action="replace",
        scene_filename=scene_filename,
        replace_mode=mode,
    )
    background_tasks.add_task(run_replace_job, job_id, replacer)
    return JobCreated(job_id=job_id, status="queued")


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


async def _probe_upload(path: Path) -> media.VideoInfo:
    try:
        return await run_in_threadpool(media.probe, path)
    except ProviderError as exc:
        raise _invalid("Couldn't read this video. Please try an MP4 from your phone or camera.") from exc


def _check_gpu_quota(replacer: CharacterReplacer, seconds: int, quality: str) -> None:
    """Refuse straight away when the free GPU quota can't cover the run, instead of failing minutes later."""
    needed = replacer.gpu_seconds(seconds, quality)
    if not needed or not settings.hf_token:
        return
    try:
        quota = usage.hf_gpu_quota(settings.hf_token)
    except Exception as exc:  # can't check: let the job try
        log.warning("Couldn't read the ZeroGPU quota: %s", exc)
        return
    if needed > quota.total_seconds:
        raise _invalid(
            f"{seconds} s at {quality.capitalize()} quality needs {needed} s of GPU time, more than the "
            f"{quota.total_seconds:.0f} s your account gets a day. Pick Low quality or a shorter length."
        )
    if needed > quota.remaining_seconds:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This needs {needed} s of free GPU time and {quota.remaining_seconds:.0f} s are left today. "
            "Pick a shorter length, or try again when the quota refills.",
        )
