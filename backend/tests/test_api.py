"""
API tests using FastAPI's TestClient (no real server, no real AI).
Run from backend/:  python -m pytest
"""


import dataclasses
import sqlite3

import pytest

from app import db
from app.config import settings
from app.providers import Capabilities, ProviderEntry, ProviderError, load_providers
from app.providers.mock import MockProvider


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
    [mock] = body["providers"]  # no keys in the tests, so mock is the only one offered
    assert mock["id"] == "mock"
    assert mock["label"] == "Mock provider (sample video)"
    assert mock["capabilities"]["max_duration"] == 15
    assert mock["capabilities"]["supports_seed"] is True
    assert mock["capabilities"]["qualities"] == []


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
    image_edit = client.get("/api/health").json()["providers"][0]["image_edit"]
    assert image_edit == {
        "label": "Mock provider (image unchanged)",
        "cost_basis": "free",
        "qualities": [],
        "min_pixels": 512,
        "supports_seed": True,
    }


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


def test_edit_seed_is_stored_and_returned(client, png):
    job_id = edit(client, png, seed="12345").json()["job_id"]
    assert client.get(f"/api/jobs/{job_id}").json()["seed"] == 12345


def test_edit_without_a_seed_records_the_random_one(client, png):
    job_id = edit(client, png).json()["job_id"]
    assert isinstance(client.get(f"/api/jobs/{job_id}").json()["seed"], int)


@pytest.mark.parametrize("seed", ["-1", "2147483648", "abc"])
def test_bad_edit_seeds_are_rejected(client, png, seed):
    assert edit(client, png, seed=seed).status_code == 422


def test_edit_seed_is_refused_when_the_editor_has_none(client, png, monkeypatch):
    editor = client.app.state.providers["mock"].editor
    monkeypatch.setattr(editor, "capabilities", dataclasses.replace(editor.capabilities, supports_seed=False))
    response = edit(client, png, seed="7")
    assert response.status_code == 422
    assert "doesn't support seeds" in response.json()["detail"]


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


class VideoOnlyProvider(MockProvider):
    """A second provider for the switching tests: up to 5 s, no seeds, can't edit images."""

    name = "video_only"
    label = "Video only"
    capabilities = Capabilities(
        min_duration=1, max_duration=5, duration_step=1, default_duration=3, supports_seed=False, has_audio=False,
        cost_basis="free",
    )


@pytest.fixture
def two_providers(client):
    providers = client.app.state.providers
    client.app.state.providers = {**providers, "video_only": ProviderEntry(VideoOnlyProvider(delay_seconds=0), None)}
    yield client
    client.app.state.providers = providers


def test_health_lists_every_provider_with_the_default_first(two_providers):
    body = two_providers.get("/api/health").json()
    assert [p["id"] for p in body["providers"]] == ["mock", "video_only"]
    video_only = body["providers"][1]
    assert video_only["label"] == "Video only"
    assert video_only["capabilities"]["max_duration"] == 5
    assert video_only["image_edit"] is None


def test_a_job_can_pick_its_provider(two_providers, png):
    job_id = create(two_providers, png, provider="video_only").json()["job_id"]
    job = two_providers.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done"
    assert job["provider"] == "video_only"
    assert job["duration_seconds"] == 3  # that provider's default, not mock's


def test_a_job_is_checked_against_its_own_provider(two_providers, png):
    assert create(two_providers, png, duration_seconds="10").status_code == 202  # fine for mock
    response = create(two_providers, png, duration_seconds="10", provider="video_only")
    assert response.status_code == 422
    assert "between 1 and 5" in response.json()["detail"]
    assert create(two_providers, png, seed="7", provider="video_only").status_code == 422


def test_unknown_provider_is_rejected(client, png):
    response = create(client, png, provider="sora")
    assert response.status_code == 422
    assert "Unknown model 'sora'" in response.json()["detail"]
    assert edit(client, png, provider="sora").status_code == 422


def test_edit_is_refused_when_the_provider_cant_edit(two_providers, png):
    response = edit(two_providers, png, provider="video_only")
    assert response.status_code == 400
    assert response.json()["detail"] == "Video only can't edit images. Pick another model."


def test_providers_without_a_key_are_left_out():
    offered = load_providers(dataclasses.replace(settings, ai_provider="mock", providers=[]))
    assert list(offered) == ["mock"]  # hf_space and xai have no keys in the tests


def test_offered_providers_need_their_keys():
    with pytest.raises(ProviderError, match="XAI_API_KEY"):
        load_providers(dataclasses.replace(settings, ai_provider="mock", providers=["mock", "xai"]))
    with pytest.raises(ProviderError, match="XAI_API_KEY"):
        load_providers(dataclasses.replace(settings, ai_provider="xai", providers=[]))


def test_default_provider_must_be_offered():
    with pytest.raises(ValueError, match="isn't in PROVIDERS"):
        load_providers(dataclasses.replace(settings, ai_provider="xai", providers=["mock"]))


def test_providers_with_keys_are_offered():
    offered = load_providers(dataclasses.replace(settings, ai_provider="mock", providers=[], xai_api_key="test-key"))
    assert list(offered) == ["mock", "xai"]
    assert offered["xai"].editor is not None
