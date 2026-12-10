"""
Tests for managing the history: filter, search, pages, rename, star and delete.
"""

import pytest

from app import db, usage
from app.config import settings


def create(client, png, prompt="the cat turns its head", **extra):
    return client.post("/api/jobs", files={"image": ("cat.png", png, "image/png")}, data={"prompt": prompt, **extra})


def edit(client, png, prompt="make it an oil painting"):
    return client.post("/api/edits", files={"image": ("cat.png", png, "image/png")}, data={"prompt": prompt})


def ids(response):
    return [job["id"] for job in response.json()]


@pytest.fixture
def fresh_history(client):
    """Hide jobs from earlier tests, so each test sees only its own."""
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET deleted_at = '2000-01-01' WHERE deleted_at IS NULL")
    return client


def test_jobs_start_untitled_and_unstarred(client, png):
    job = client.get(f"/api/jobs/{create(client, png).json()['job_id']}").json()
    assert job["title"] is None
    assert job["starred"] is False


def test_filter_by_kind(fresh_history, png):
    video = create(fresh_history, png).json()["job_id"]
    image = edit(fresh_history, png).json()["job_id"]
    assert ids(fresh_history.get("/api/jobs?kind=video")) == [video]
    assert ids(fresh_history.get("/api/jobs?kind=image")) == [image]
    assert fresh_history.get("/api/jobs?kind=gif").status_code == 422


def test_search_matches_prompt_and_title_ignoring_case(fresh_history, png):
    cat = create(fresh_history, png, "The CAT turns").json()["job_id"]
    dog = create(fresh_history, png, "a dog runs").json()["job_id"]
    fresh_history.patch(f"/api/jobs/{dog}", json={"title": "Beach day"})
    assert ids(fresh_history.get("/api/jobs?q=cat")) == [cat]
    assert ids(fresh_history.get("/api/jobs?q=beach")) == [dog]
    assert ids(fresh_history.get("/api/jobs?q=%20%20")) == [dog, cat]  # blank search = everything


def test_search_treats_wildcards_as_text(fresh_history, png):
    create(fresh_history, png, "zoom in 50% slower")
    create(fresh_history, png, "zoom in 500 times")
    assert len(fresh_history.get("/api/jobs", params={"q": "50%"}).json()) == 1
    assert len(fresh_history.get("/api/jobs", params={"q": "_"}).json()) == 0


def test_pages_with_before(fresh_history, png):
    made = [create(fresh_history, png, f"clip {i}").json()["job_id"] for i in range(5)]
    first = fresh_history.get("/api/jobs?limit=2").json()
    assert [j["id"] for j in first] == made[:-3:-1]  # newest two
    second = fresh_history.get("/api/jobs", params={"limit": 2, "before": first[-1]["created_at"]}).json()
    assert [j["id"] for j in second] == [made[2], made[1]]


def test_rename_and_clear_the_title(client, png):
    job_id = create(client, png).json()["job_id"]
    renamed = client.patch(f"/api/jobs/{job_id}", json={"title": "  Sunset cat  "})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Sunset cat"
    assert client.patch(f"/api/jobs/{job_id}", json={"title": "   "}).json()["title"] is None
    assert client.patch(f"/api/jobs/{job_id}", json={"title": "x" * 101}).status_code == 422


def test_star_and_filter_starred(fresh_history, png):
    starred = create(fresh_history, png).json()["job_id"]
    plain = create(fresh_history, png).json()["job_id"]
    response = fresh_history.patch(f"/api/jobs/{starred}", json={"starred": True})
    assert response.json()["starred"] is True
    assert response.json()["title"] is None  # untouched: only sent fields change
    assert ids(fresh_history.get("/api/jobs?starred=true")) == [starred]
    assert ids(fresh_history.get("/api/jobs?starred=false")) == [plain]


def test_delete_removes_the_files_and_hides_the_job(client, png):
    job_id = create(client, png).json()["job_id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    upload = settings.uploads_dir / job["image_url"].rsplit("/", 1)[1]
    video = settings.videos_dir / job["video_url"].rsplit("/", 1)[1]
    assert upload.exists() and video.exists()

    assert client.delete(f"/api/jobs/{job_id}").status_code == 204
    assert not upload.exists() and not video.exists()
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    assert job_id not in ids(client.get("/api/jobs?limit=200"))
    assert client.delete(f"/api/jobs/{job_id}").status_code == 404
    assert client.patch(f"/api/jobs/{job_id}", json={"starred": True}).status_code == 404


def test_delete_removes_an_edited_image(client, png):
    job_id = edit(client, png).json()["job_id"]
    edited = settings.edits_dir / client.get(f"/api/jobs/{job_id}").json()["edited_image_url"].rsplit("/", 1)[1]
    assert edited.exists()
    client.delete(f"/api/jobs/{job_id}")
    assert not edited.exists()


def test_running_jobs_cant_be_deleted(client, png):
    job_id = create(client, png).json()["job_id"]
    db.update_job(job_id, status="running")
    response = client.delete(f"/api/jobs/{job_id}")
    assert response.status_code == 409
    assert "still running" in response.json()["detail"]
    db.update_job(job_id, status="done")


def test_delete_several_skips_unfinished_and_unknown(client, png):
    done = [create(client, png).json()["job_id"] for _ in range(2)]
    running = create(client, png).json()["job_id"]
    db.update_job(running, status="queued")

    response = client.post("/api/jobs/delete", json={"ids": [*done, running, "nope", done[0]]})
    assert response.status_code == 200
    assert response.json() == {"deleted": done, "skipped": [running, "nope"]}
    assert client.post("/api/jobs/delete", json={"ids": []}).status_code == 422
    db.update_job(running, status="done")


def test_deleting_keeps_spending_totals(client):
    job = db.create_job(prompt="p", provider="paid_delete_test", image_filename="gone.png", duration_seconds=5)
    db.update_job(job["id"], status="done", cost_usd=0.25)
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
    assert usage.spending("paid_delete_test").month_usd == pytest.approx(0.25)


def test_browsers_may_send_patch_and_delete(client):
    response = client.options(
        "/api/jobs/abc",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"},
    )
    assert response.status_code == 200
    assert "DELETE" in response.headers["access-control-allow-methods"]
