"""
API tests using FastAPI's TestClient (no real server, no real AI).
Run from backend/:  python -m pytest
"""


def create(client, png, prompt="the cat turns its head"):
    return client.post(
        "/api/jobs",
        files={"image": ("cat.png", png, "image/png")},
        data={"prompt": prompt},
    )


def test_health_reports_mock_provider(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "provider": "mock"}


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
