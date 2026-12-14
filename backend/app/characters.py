"""
Characters: a named person or invented character with a set of training photos.

The photos are sorted into shots (face, side, full body...) so it's clear what's
still missing. The finished set downloads as a ZIP of images with a caption file
each, the layout LoRA trainers such as AI Toolkit read.
"""

import io
import logging
import re
import sqlite3
import uuid
import zipfile
from dataclasses import asdict, dataclass
from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import db, media
from .config import settings
from .providers import ProviderError
from .uploads import image_extension, save_upload

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/characters", tags=["characters"])

MAX_PHOTO_MB = 25  # phone photos can be bigger than the 10 MB the AI services take
MAX_PHOTOS = 100
SMALL_SIDE = 768  # below this, a photo is too small to teach fine detail

CharacterKind = Literal["original", "person"]


@dataclass(frozen=True)
class Shot:
    id: str
    label: str
    target: int  # how many to aim for
    tip: str  # how to take it
    caption: str  # describes the framing in the training captions
    edit_prompt: str  # asks an image editor for this shot (invented characters)


_SAME = "Keep the same character with exactly the same face, hair, body and clothes. Plain light background."

SHOTS = [
    Shot("front", "Face, front", 3, "Head and shoulders, camera at eye level, relaxed face.",
         "close-up portrait, facing the camera", f"Close-up portrait, facing the camera, neutral expression. {_SAME}"),
    Shot("angle", "Face, turned slightly", 4, "Turn the head halfway to one side. Two for each side.",
         "close-up portrait, head turned slightly to the side",
         f"Close-up portrait with the head turned halfway to the side. {_SAME}"),
    Shot("side", "Face, from the side", 2, "A full profile. One for each side.",
         "close-up portrait, side profile", f"Close-up portrait in full side profile. {_SAME}"),
    Shot("expression", "Expressions", 3, "A smile, a laugh and a serious look. Name each one in its note.",
         "close-up portrait", f"Close-up portrait, facing the camera, with a natural smile. {_SAME}"),
    Shot("half", "Waist up", 4, "Different clothes, places and light in each one.",
         "shown from the waist up", f"Shown from the waist up, relaxed pose. {_SAME}"),
    # Replace character uses one of these as its reference, so the tip asks for the pose that works best there.
    Shot("full", "Full body", 3,
         "Head to feet, facing the camera, arms a little away from the body. Replace character uses this one.",
         "full body shot, standing",
         f"Full body shot from head to feet, standing straight, facing the camera, arms relaxed a little away "
         f"from the body. {_SAME}"),
    Shot("back", "From behind", 1, "Shows the hair and body shape from the back.",
         "seen from behind", f"Full body shot seen from behind. {_SAME}"),
]
SHOTS_BY_ID = {shot.id: shot for shot in SHOTS}


class ShotOut(BaseModel):
    id: str
    label: str
    target: int
    tip: str
    edit_prompt: str


class PhotoOut(BaseModel):
    id: str
    shot: str
    note: str
    image_url: str
    width: int
    height: int
    small: bool  # too small to teach fine detail
    caption: str  # what the training file will say


class CharacterOut(BaseModel):
    id: str
    name: str
    kind: CharacterKind
    trigger: str  # the made-up word that will call this character in prompts
    main_photo_id: str | None
    photos: list[PhotoOut]
    created_at: str


class CharactersOut(BaseModel):
    shots: list[ShotOut]
    characters: list[CharacterOut]


class CharacterCreate(BaseModel):
    name: str = Field(..., max_length=60)
    kind: CharacterKind
    # Needed for kind "person": it's the user, or an adult who agreed to it.
    consent: bool = False


class CharacterUpdate(BaseModel):
    """Send only what changes."""

    name: str | None = Field(None, max_length=60)
    main_photo_id: str | None = None


class PhotoUpdate(BaseModel):
    """Send only what changes."""

    shot: str | None = None
    note: str | None = Field(None, max_length=200)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("", response_model=CharactersOut)
def list_characters() -> CharactersOut:
    """Every character with its photos, newest first, and the shots a full set needs."""
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM characters ORDER BY created_at DESC").fetchall()
        characters = [_character_out(conn, row) for row in rows]
    return CharactersOut(shots=[ShotOut(**_shot_fields(shot)) for shot in SHOTS], characters=characters)


@router.post("", response_model=CharacterOut, status_code=status.HTTP_201_CREATED)
def create_character(body: CharacterCreate) -> CharacterOut:
    name = _clean_name(body.name)
    if body.kind == "person" and not body.consent:
        raise _invalid("Please confirm that this is you, or an adult who agreed to it.")
    character_id = uuid.uuid4().hex
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO characters (id, name, kind, trigger_word, consent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (character_id, name, body.kind, _new_trigger(conn, name), int(body.consent), db.now()),
        )
        return _character_out(conn, _character(conn, character_id))


@router.patch("/{character_id}", response_model=CharacterOut)
def update_character(character_id: str, body: CharacterUpdate) -> CharacterOut:
    """Rename it or pick its main photo. The trigger word stays: a trained LoRA depends on it."""
    with db.connect() as conn:
        _character(conn, character_id)
        if body.name is not None:
            conn.execute("UPDATE characters SET name = ? WHERE id = ?", (_clean_name(body.name), character_id))
        if body.main_photo_id is not None:
            _photo(conn, character_id, body.main_photo_id)
            conn.execute("UPDATE characters SET main_photo_id = ? WHERE id = ?", (body.main_photo_id, character_id))
        return _character_out(conn, _character(conn, character_id))


@router.delete("/{character_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_character(character_id: str) -> Response:
    """Delete a character and all its photos."""
    with db.connect() as conn:
        _character(conn, character_id)
        photos = _photos(conn, character_id)
        conn.execute("DELETE FROM character_photos WHERE character_id = ?", (character_id,))
        conn.execute("DELETE FROM characters WHERE id = ?", (character_id,))
    for photo in photos:
        _remove_file(photo)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{character_id}/photos", response_model=CharacterOut, status_code=status.HTTP_201_CREATED)
async def add_photo(
    character_id: str,
    image: UploadFile = File(..., description="JPEG, PNG or WebP image"),
    shot: str = Form(..., description="Shot id from GET /api/characters"),
    note: str = Form("", max_length=200, description="Clothes, place, light: what isn't part of the character"),
) -> CharacterOut:
    """
    Add a training photo. It's turned upright, shrunk if it's huge, and loses its hidden
    details (phones store where a photo was taken), because the set gets uploaded to a rented GPU.
    """
    _check_shot(shot)
    extension = image_extension(image)
    with db.connect() as conn:
        _character(conn, character_id)
        if len(_photos(conn, character_id)) >= MAX_PHOTOS:
            raise _invalid(f"A character can have up to {MAX_PHOTOS} photos.")

    photo_id = uuid.uuid4().hex
    filename = f"{photo_id}{'.png' if extension == '.png' else '.jpg'}"
    original = settings.characters_dir / f"{photo_id}.upload{extension}"
    saved = settings.characters_dir / filename
    try:
        await save_upload(image, original, MAX_PHOTO_MB)
        width, height = await run_in_threadpool(media.clean_photo, original, saved)
    except ProviderError as exc:
        saved.unlink(missing_ok=True)
        raise _invalid("Couldn't read this image. Please try another one.") from exc
    finally:
        original.unlink(missing_ok=True)

    try:
        with db.connect() as conn:
            _character(conn, character_id)  # it may have been deleted during the upload
            conn.execute(
                "INSERT INTO character_photos (id, character_id, filename, shot, note, width, height, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (photo_id, character_id, filename, shot, _clean_note(note), width, height, db.now()),
            )
            return _character_out(conn, _character(conn, character_id))
    except Exception:
        saved.unlink(missing_ok=True)
        raise


@router.patch("/{character_id}/photos/{photo_id}", response_model=CharacterOut)
def update_photo(character_id: str, photo_id: str, body: PhotoUpdate) -> CharacterOut:
    with db.connect() as conn:
        _photo(conn, character_id, photo_id)
        if body.shot is not None:
            _check_shot(body.shot)
            conn.execute("UPDATE character_photos SET shot = ? WHERE id = ?", (body.shot, photo_id))
        if body.note is not None:
            conn.execute("UPDATE character_photos SET note = ? WHERE id = ?", (_clean_note(body.note), photo_id))
        return _character_out(conn, _character(conn, character_id))


@router.delete("/{character_id}/photos/{photo_id}", response_model=CharacterOut)
def delete_photo(character_id: str, photo_id: str) -> CharacterOut:
    with db.connect() as conn:
        photo = _photo(conn, character_id, photo_id)
        conn.execute("DELETE FROM character_photos WHERE id = ?", (photo_id,))
        conn.execute("UPDATE characters SET main_photo_id = NULL WHERE main_photo_id = ?", (photo_id,))
        result = _character_out(conn, _character(conn, character_id))
    _remove_file(photo)
    return result


@router.get("/{character_id}/training-set", response_class=Response)
def download_training_set(character_id: str) -> Response:
    """A ZIP of every photo with a caption file next to it (01_front.jpg + 01_front.txt)."""
    with db.connect() as conn:
        character = _character(conn, character_id)
        photos = _photos(conn, character_id)
    if not photos:
        raise _invalid("Add some photos first.")

    buffer = io.BytesIO()
    # Photos are already compressed, so just store them.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for number, photo in enumerate(photos, start=1):
            path = settings.characters_dir / photo["filename"]
            if not path.exists():
                log.warning("Training photo %s has no file; left out", photo["id"])
                continue
            stem = f"{number:02d}_{photo['shot']}"
            archive.write(path, f"{stem}{path.suffix}")
            archive.writestr(f"{stem}.txt", _caption(character["trigger_word"], photo))
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{character["trigger_word"]}-training.zip"'},
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _clean_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise _invalid("Give the character a name.")
    return name


def _clean_note(note: str) -> str:
    return " ".join(note.split())  # one line: it goes into a caption


def _check_shot(shot: str) -> None:
    if shot not in SHOTS_BY_ID:
        raise _invalid(f"Unknown shot '{shot}'. Choose one of: {', '.join(SHOTS_BY_ID)}.")


def _new_trigger(conn: sqlite3.Connection, name: str) -> str:
    """A made-up word like zuri_kai: one the model has never seen, so it can only mean this character."""
    base = "zuri_" + (re.sub(r"[^a-z0-9]+", "", name.lower())[:20] or uuid.uuid4().hex[:6])
    trigger, number = base, 2
    while conn.execute("SELECT 1 FROM characters WHERE trigger_word = ?", (trigger,)).fetchone():
        trigger, number = f"{base}{number}", number + 1
    return trigger


def _caption(trigger: str, photo: dict[str, Any]) -> str:
    # Only what changes between photos. Whatever a caption leaves out (the face, the hair)
    # is what the model learns to link to the trigger word.
    return ", ".join(part for part in (trigger, SHOTS_BY_ID[photo["shot"]].caption, photo["note"]) if part)


def _shot_fields(shot: Shot) -> dict[str, Any]:
    return {name: value for name, value in asdict(shot).items() if name in ShotOut.model_fields}


def _character(conn: sqlite3.Connection, character_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM characters WHERE id = ?", (character_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Character not found.")
    return dict(row)


def _photos(conn: sqlite3.Connection, character_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM character_photos WHERE character_id = ? ORDER BY created_at, id", (character_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def _photo(conn: sqlite3.Connection, character_id: str, photo_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM character_photos WHERE id = ? AND character_id = ?", (photo_id, character_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found.")
    return dict(row)


def _remove_file(photo: dict[str, Any]) -> None:
    (settings.characters_dir / photo["filename"]).unlink(missing_ok=True)


def _character_out(conn: sqlite3.Connection, row: Any) -> CharacterOut:
    photos = _photos(conn, row["id"])
    return CharacterOut(
        id=row["id"],
        name=row["name"],
        kind=row["kind"],
        trigger=row["trigger_word"],
        main_photo_id=row["main_photo_id"] or (photos[0]["id"] if photos else None),
        photos=[
            PhotoOut(
                id=photo["id"],
                shot=photo["shot"],
                note=photo["note"],
                image_url=f"/media/characters/{photo['filename']}",
                width=photo["width"],
                height=photo["height"],
                small=min(photo["width"], photo["height"]) < SMALL_SIDE,
                caption=_caption(row["trigger_word"], photo),
            )
            for photo in photos
        ],
        created_at=row["created_at"],
    )
