"""
Reference to Video: a new video of a saved character, made from its photos (MiniMax H3 on your GPU).

Unlike Animate, there's no starting photo: H3 builds the whole scene from the prompt and
keeps the character looking like the reference photos (up to 9). The photos are copied
into uploads/ with the job, so the result keeps them even if the character changes later.
"""

import json
import shutil
import uuid

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Request, status

from . import db
from .characters import _character, _photos
from .config import settings
from .jobs import run_reference_job
from .providers import MAX_SEED, ProviderError
from .providers.comfy_h3 import ASPECTS
from .schemas import JobCreated

router = APIRouter(prefix="/api/characters", tags=["characters"])

MAX_PROMPT_LENGTH = 2000
DEFAULT_REFERENCES = 4  # more photos hold the look better but make every step slower
MAX_REFERENCES = 9
# Which photos to send first: the main one, then the most telling views of the character.
SHOT_ORDER = ["front", "full", "angle", "half", "side", "expression", "back"]


@router.post(
    "/{character_id}/video",
    response_model=JobCreated,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Make a video of a character from its photos",
)
def create_reference_video(
    request: Request,
    background_tasks: BackgroundTasks,
    character_id: str,
    prompt: str = Form(..., max_length=MAX_PROMPT_LENGTH, description="What happens in the new scene."),
    duration_seconds: float | None = Form(None),
    quality: str | None = Form(None, description="quick or best. Empty = quick."),
    seed: int | None = Form(None, ge=0, le=MAX_SEED),
    aspect: str = Form("portrait", description="portrait (9:16), portrait_3_4, square or landscape (16:9)"),
    photos: int = Form(DEFAULT_REFERENCES, ge=1, le=MAX_REFERENCES, description="How many of its photos to use."),
) -> JobCreated:
    """Poll GET /api/jobs/{id} like any job; the result is `video_url`."""
    entry = request.app.state.providers.get("h3")
    if entry is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This needs MiniMax H3 on your GPU. Add RUNPOD_API_KEY first.")
    provider = entry.video
    caps = provider.capabilities

    prompt = prompt.strip()
    if not prompt:
        raise _invalid("Please describe what happens in the video.")
    if aspect not in ASPECTS:
        raise _invalid(f"Unknown shape '{aspect}'. Choose one of: {', '.join(ASPECTS)}.")
    duration = caps.default_duration if duration_seconds is None else duration_seconds
    if not caps.min_duration <= duration <= caps.max_duration:
        raise _invalid(f"Length must be between {caps.min_duration:g} and {caps.max_duration:g} seconds.")
    option = caps.quality(quality)
    if option is None:
        raise _invalid(f"Unknown quality '{quality}'. Choose one of: {', '.join(q.id for q in caps.qualities)}.")
    try:
        provider.gpu.target()
    except ProviderError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    with db.connect() as conn:
        character = _character(conn, character_id)  # 404 if it's gone
        chosen = pick_photos(_photos(conn, character_id), character["main_photo_id"], photos)
    if not chosen:
        raise _invalid("This character has no photos yet. Add at least one first.")

    job_id = uuid.uuid4().hex
    names = []
    for i, photo in enumerate(chosen):
        source = settings.characters_dir / photo["filename"]
        name = f"{job_id}.ref{i}{source.suffix}"
        shutil.copyfile(source, settings.uploads_dir / name)
        names.append(name)

    db.create_job(
        prompt=prompt,
        provider=provider.name,
        image_filename=names[0],  # the thumbnail in History
        duration_seconds=duration,
        seed=seed,
        quality=option.id,
        job_id=job_id,
        action="reference",
        ref_filenames=json.dumps(names),
        aspect=aspect,
    )
    background_tasks.add_task(run_reference_job, job_id, provider)
    return JobCreated(job_id=job_id, status="queued")


def pick_photos(photos: list[dict], main_photo_id: str | None, count: int) -> list[dict]:
    """The main photo first, then one of each kind of shot in SHOT_ORDER, then the rest."""
    ordered: list[dict] = []
    main = next((p for p in photos if p["id"] == main_photo_id), photos[0] if photos else None)
    if main:
        ordered.append(main)
    for shot in SHOT_ORDER:
        if any(p["shot"] == shot for p in ordered):
            continue  # this view is already covered (e.g. by the main photo)
        match = next((p for p in photos if p["shot"] == shot), None)
        if match:
            ordered.append(match)
    ordered += [p for p in photos if p not in ordered]
    return ordered[:count]


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)
