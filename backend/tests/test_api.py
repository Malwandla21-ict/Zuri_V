"""
API tests using FastAPI's TestClient (no real server, no real AI).
Run from backend/:  python -m pytest
"""


import dataclasses
import sqlite3

import pytest

from app import db


def create(client, png, prompt="the cat turns its head", **extra):
    return client.post(
        "/api/jobs",
        files={"image": ("cat.png", png, "image/png")},
        data={"prompt": prompt, **extra},
    )


def test_health_reports_mock_provider(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "mock"
    assert body["capabilities"]["max_duration"] == 15
    assert body["capabilities"]["supports_seed"] is True
    assert body["capabilities"]["qualities"] == []


def test_job_lifecycle_ends_with_a_playable_video(client, png):
    response = create(client, png)
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    # TestClient runs background tasks before returning, so the job is already finished.
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done"
    assert job["error_message"] is None
    assert job["video_url"] == f"/media/videos/{job_id}.mp4"

    video = client.get(job["video_url"])
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"

    assert client.get(job["image_url"]).status_code == 200


def test_history_lists_newest_first(client, png):
    first = create(client, png, "first").json()["job_id"]
    second = create(client, png, "second").json()["job_id"]
    ids = [job["id"] for job in client.get("/api/jobs").json()]
    assert ids.index(second) < ids.index(first)


def test_quota_error_is_reported_in_friendly_words(client, png):
    job_id = create(client, png, "zoom in [quota]").json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "quota_exceeded"
    assert "quota" in job["error_message"].lower()
    assert job["video_url"] is None


def test_generic_provider_failure(client, png):
    job_id = create(client, png, "zoom in [fail]").json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "provider_error"


def test_rejects_non_images(client):
    response = client.post(
        "/api/jobs",
        files={"image": ("notes.txt", b"hello", "text/plain")},
        data={"prompt": "move"},
    )
    assert response.status_code == 415


def test_rejects_blank_prompt(client, png):
    assert create(client, png, "   ").status_code == 422


def test_rejects_oversized_image(client):
    too_big = b"0" * (1024 * 1024 + 1)  # MAX_UPLOAD_MB is 1 in tests
    response = client.post(
        "/api/jobs",
        files={"image": ("big.png", too_big, "image/png")},
        data={"prompt": "move"},
    )
    assert response.status_code == 413


def test_unknown_job_is_404(client):
    assert client.get("/api/jobs/does-not-exist").status_code == 404


def test_database_file_is_not_downloadable(client):
    assert client.get("/media/zuri.db").status_code == 404


def test_cors_allows_the_frontend(client):
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---------- Advanced settings: duration + seed ----------


def test_defaults_when_no_settings_sent(client, png):
    job_id = create(client, png).json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["duration_seconds"] == 2.0  # the mock provider's default
    assert isinstance(job["seed"], int)  # a random seed was picked and recorded
    assert job["progress"] == 100


def test_duration_and_seed_are_stored_and_returned(client, png):
    job_id = create(client, png, duration_seconds="12.5", seed="12345").json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["duration_seconds"] == 12.5
    assert job["seed"] == 12345


@pytest.mark.parametrize(
    "field,value",
    [
        ("duration_seconds", "0.5"),
        ("duration_seconds", "16"),
        ("seed", "-1"),
        ("seed", "2147483648"),
        ("quality", "best"),  # the mock provider has no quality options
    ],
)
def test_out_of_range_settings_are_rejected(client, png, field, value):
    assert create(client, png, **{field: value}).status_code == 422


def test_migration_adds_new_columns_to_an_old_database(tmp_path, monkeypatch):
    # Build a database with the original (Phase 2) table: no duration_seconds / seed.
    old_db = tmp_path / "zuri.db"
    with sqlite3.connect(old_db) as conn:
        conn.execute(
            "CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, prompt TEXT NOT NULL, "
            "provider TEXT NOT NULL, image_filename TEXT NOT NULL, video_filename TEXT, error_code TEXT, "
            "error_message TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO jobs VALUES ('old', 'done', 'p', 'mock', 'old.png', 'old.mp4', NULL, NULL, 't', 't')"
        )

    monkeypatch.setattr(db, "settings", dataclasses.replace(db.settings, data_dir=tmp_path))
    db.init_db()

    job = db.get_job("old")
    assert job["duration_seconds"] == 2.0  # filled in by the column default
    assert job["seed"] is None
    assert job["kind"] == "video"  # old jobs were all videos
    assert job["edited_filename"] is None


@pytest.mark.parametrize(
    "origin,allowed",
    [
        ("https://zuri-v.vercel.app", True),
        ("https://zuri-v-git-main-someone.vercel.app", True),
        ("https://evil.example.com", False),
        ("https://zuri-v.vercel.app.evil.com", False),
    ],
)
def test_cors_origin_regex(client, origin, allowed):
    response = client.get("/api/health", headers={"Origin": origin})
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed


def test_content_blocked_error_code(client, png):
    job_id = create(client, png, "dance [blocked]").json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "content_blocked"


# ---------- Image editing ----------


def edit(client, png, prompt="make it an oil painting", **extra):
    return client.post(
        "/api/edits",
        files={"image": ("cat.png", png, "image/png")},
        data={"prompt": prompt, **extra},
    )


def test_health_offers_image_editing(client):
    image_edit = client.get("/api/health").json()["image_edit"]
    assert image_edit == {"cost_basis": "free", "qualities": [], "min_pixels": 512}


def test_edit_lifecycle_ends_with_an_image(client, png):
    response = edit(client, png)
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done"
    assert job["kind"] == "image"
    assert job["video_url"] is None
    assert job["edited_image_url"] == f"/media/edits/{job_id}.png"

    edited = client.get(job["edited_image_url"])
    assert edited.status_code == 200
    assert edited.content == png  # the mock hands the image back unchanged


def test_edits_show_up_in_history_next_to_videos(client, png):
    video_id = create(client, png).json()["job_id"]
    edit_id = edit(client, png).json()["job_id"]
    kinds = {job["id"]: job["kind"] for job in client.get("/api/jobs").json()}
    assert kinds[video_id] == "video"
    assert kinds[edit_id] == "image"


def test_edit_failures_use_the_same_error_codes(client, png):
    job_id = edit(client, png, "make it pop [blocked]").json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "content_blocked"
    assert job["edited_image_url"] is None


@pytest.mark.parametrize(
    "files,data,code",
    [
        ({"image": ("notes.txt", b"hello", "text/plain")}, {"prompt": "edit"}, 415),
        ({"image": ("cat.png", b"png", "image/png")}, {"prompt": "  "}, 422),
        ({"image": ("cat.png", b"png", "image/png")}, {"prompt": "edit", "quality": "best"}, 422),
    ],
)
def test_bad_edit_requests_are_rejected(client, files, data, code):
    assert client.post("/api/edits", files=files, data=data).status_code == code


def test_edit_is_refused_when_the_provider_cant_edit(client, png):
    editor = client.app.state.image_editor
    client.app.state.image_editor = None  # like AI_PROVIDER=hf_space
    try:
        assert client.get("/api/health").json()["image_edit"] is None
        response = edit(client, png)
        assert response.status_code == 400
        assert "can't edit images" in response.json()["detail"]
    finally:
        client.app.state.image_editor = editor
