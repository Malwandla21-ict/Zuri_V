"""Characters: training photos sorted into shots, and the ZIP a LoRA trainer reads."""

import io
import struct
import subprocess
import zipfile

import imageio_ffmpeg
import pytest

from app.config import settings


def make_image(tmp_path, name="photo.jpg", size="1200x900") -> bytes:
    path = tmp_path / name
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}",
         "-frames:v", "1", str(path)],
        check=True,
    )
    return path.read_bytes()


def with_phone_exif(jpeg: bytes) -> bytes:
    """Add what a phone writes: "turn me 90 degrees", the camera's name and a GPS position."""
    make = b"SecretPhone\x00"
    ifd0_size = 2 + 3 * 12 + 4
    make_at = 8 + ifd0_size
    gps_at = make_at + len(make)
    ifd0 = struct.pack("<H", 3)
    ifd0 += struct.pack("<HHII", 0x010F, 2, len(make), make_at)
    ifd0 += struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0)  # orientation 6
    ifd0 += struct.pack("<HHII", 0x8825, 4, 1, gps_at)
    ifd0 += struct.pack("<I", 0)
    gps = struct.pack("<H", 1) + struct.pack("<HHI4s", 0x0001, 2, 2, b"S\x00\x00\x00") + struct.pack("<I", 0)
    body = b"Exif\x00\x00" + b"II*\x00" + struct.pack("<I", 8) + ifd0 + make + gps
    return jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + jpeg[2:]


@pytest.fixture
def character(client):
    return client.post("/api/characters", json={"name": "Kai", "kind": "original"}).json()


def add(client, character, image, shot="front", note="", content_type="image/jpeg"):
    return client.post(
        f"/api/characters/{character['id']}/photos",
        files={"image": ("photo", image, content_type)},
        data={"shot": shot, "note": note},
    )


def test_create_and_list(client, character):
    assert character["trigger"].startswith("zuri_kai")
    assert character["photos"] == [] and character["main_photo_id"] is None

    body = client.get("/api/characters").json()
    assert character["id"] in [c["id"] for c in body["characters"]]
    assert sum(shot["target"] for shot in body["shots"]) == 20


def test_same_name_gets_its_own_trigger(client, character):
    twin = client.post("/api/characters", json={"name": "KAI!", "kind": "original"}).json()
    assert twin["trigger"] != character["trigger"]


def test_name_without_latin_letters_still_gets_a_trigger(client):
    created = client.post("/api/characters", json={"name": "カイ", "kind": "original"}).json()
    assert len(created["trigger"]) > len("zuri_")


def test_blank_name_is_rejected(client):
    assert client.post("/api/characters", json={"name": "  ", "kind": "original"}).status_code == 422


def test_real_person_needs_consent(client):
    response = client.post("/api/characters", json={"name": "Me", "kind": "person"})
    assert response.status_code == 422
    assert "agreed" in response.json()["detail"]
    response = client.post("/api/characters", json={"name": "Me", "kind": "person", "consent": True})
    assert response.status_code == 201


def test_photo_is_turned_upright_and_loses_its_metadata(client, character, tmp_path):
    original = with_phone_exif(make_image(tmp_path))
    assert b"SecretPhone" in original

    photo = add(client, character, original).json()["photos"][0]
    assert (photo["width"], photo["height"]) == (900, 1200)  # was 1200x900, lying on its side
    assert photo["small"] is False

    saved = client.get(photo["image_url"]).content
    assert b"SecretPhone" not in saved and b"Exif" not in saved


def test_huge_photo_is_shrunk_and_small_one_is_flagged(client, character, tmp_path):
    add(client, character, make_image(tmp_path, size="4000x3000"))
    photos = add(client, character, make_image(tmp_path, "s.png", "640x480"), content_type="image/png").json()["photos"]
    assert (photos[0]["width"], photos[0]["height"]) == (2048, 1536)
    assert photos[1]["small"] is True and photos[1]["image_url"].endswith(".png")


def test_bad_photos_leave_nothing_behind(client, character):
    before = sorted(settings.characters_dir.iterdir())
    assert add(client, character, b"not an image").status_code == 422
    assert add(client, character, b"hi", content_type="text/plain").status_code == 415
    assert add(client, character, b"hi", shot="selfie").status_code == 422
    assert sorted(settings.characters_dir.iterdir()) == before


def test_training_set_has_a_caption_per_photo(client, character, tmp_path):
    url = f"/api/characters/{character['id']}/training-set"
    assert client.get(url).status_code == 422  # no photos yet

    image = make_image(tmp_path)
    add(client, character, image, "front")
    add(client, character, image, "half", note=" red hoodie,\n outdoors ")
    response = client.get(url)
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == ["01_front.jpg", "01_front.txt", "02_half.jpg", "02_half.txt"]
        assert archive.read("02_half.txt").decode() == (
            f"{character['trigger']}, shown from the waist up, red hoodie, outdoors"
        )


def test_update_character_and_photo(client, character, tmp_path):
    image = make_image(tmp_path)
    add(client, character, image)
    first, second = add(client, character, image).json()["photos"]
    url = f"/api/characters/{character['id']}"

    updated = client.patch(url, json={"name": "Kai Two", "main_photo_id": second["id"]}).json()
    assert updated["name"] == "Kai Two" and updated["trigger"] == character["trigger"]
    assert updated["main_photo_id"] == second["id"]

    moved = client.patch(f"{url}/photos/{second['id']}", json={"shot": "side", "note": "blue coat"}).json()["photos"][1]
    assert (moved["shot"], moved["note"]) == ("side", "blue coat")
    assert client.patch(f"{url}/photos/{second['id']}", json={"shot": "nope"}).status_code == 422

    # Deleting the main photo falls back to the first one.
    after = client.delete(f"{url}/photos/{second['id']}").json()
    assert after["main_photo_id"] == first["id"] and len(after["photos"]) == 1
    assert client.get(second["image_url"]).status_code == 404


def test_photo_of_another_character_is_not_found(client, character, tmp_path):
    other = client.post("/api/characters", json={"name": "Other", "kind": "original"}).json()
    photo = add(client, other, make_image(tmp_path)).json()["photos"][0]
    assert client.delete(f"/api/characters/{character['id']}/photos/{photo['id']}").status_code == 404
    assert client.patch(f"/api/characters/{character['id']}", json={"main_photo_id": photo["id"]}).status_code == 404


def test_delete_character_removes_its_files(client, character, tmp_path):
    photo = add(client, character, make_image(tmp_path)).json()["photos"][0]
    assert client.delete(f"/api/characters/{character['id']}").status_code == 204
    assert client.get(photo["image_url"]).status_code == 404
    assert add(client, character, make_image(tmp_path)).status_code == 404
