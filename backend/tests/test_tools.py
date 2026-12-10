"""
Tests for the tools that make something new from a finished result:
upscale, smooth and extend, plus the WebP-to-PNG conversion of edits.

They run real ffmpeg on the mock provider's sample video (3 s, 24 fps, 832x480, no sound).
"""

import dataclasses
from pathlib import Path

import pytest

from app import db, jobs, main, media, upscale, usage
from app.config import settings


@pytest.fixture
def real_png(tmp_path):
    """A PNG ffmpeg can decode (the shared `png` fixture is just enough for the mock provider)."""
    path = tmp_path / "blue.png"
    media._run("-f", "lavfi", "-i", "color=blue:s=64x48", "-frames:v", 1, path)
    return path.read_bytes()


@pytest.fixture
def webp(tmp_path):
    path = tmp_path / "red.webp"
    media._run("-f", "lavfi", "-i", "color=red:s=64x48", "-frames:v", 1, path)
    return path.read_bytes()


def make_video(client, png, prompt="the cat turns its head"):
    response = client.post("/api/jobs", files={"image": ("cat.png", png, "image/png")}, data={"prompt": prompt})
    return client.get(f"/api/jobs/{response.json()['job_id']}").json()


def make_edit(client, image, content_type="image/png", name="cat.png"):
    response = client.post("/api/edits", files={"image": (name, image, content_type)}, data={"prompt": "paint it"})
    return client.get(f"/api/jobs/{response.json()['job_id']}").json()


def file_of(url: str) -> Path:
    folder, name = url.split("/")[-2:]
    return {"videos": settings.videos_dir, "edits": settings.edits_dir, "uploads": settings.uploads_dir}[folder] / name


def run_tool(client, job, tool, **json):
    response = client.post(f"/api/jobs/{job['id']}/{tool}", **({"json": json} if json else {}))
    assert response.status_code == 202, response.json()
    return client.get(f"/api/jobs/{response.json()['job_id']}").json()


def test_health_lists_the_tools(client):
    tools = client.get("/api/health").json()["tools"]
    assert tools["upscale"]["label"].startswith("Mock upscaler")
    assert tools["upscale"]["max_video_seconds"] == 5.0
    assert tools["upscale"]["video_short_side"] == 720
    assert tools["smooth"] is True and tools["extend"] is True
    assert tools["max_extended_seconds"] == 60


# ---------------------------------------------------------------- upscale


def test_upscale_a_video_makes_a_new_bigger_one(client, png):
    original = make_video(client, png)
    upscaled = run_tool(client, original, "upscale")

    assert upscaled["status"] == "done"
    assert upscaled["action"] == "upscale" and upscaled["parent_id"] == original["id"]
    assert upscaled["prompt"] == original["prompt"] and upscaled["provider"] == original["provider"]
    info = media.probe(file_of(upscaled["video_url"]))
    assert (info.width, info.height) == (1664, 960)
    assert media.probe(file_of(original["video_url"])).width == 832  # the original is untouched
    assert upscaled["image_url"] != original["image_url"]  # it owns a copy of the photo


def test_upscale_an_edited_image(client, real_png):
    upscaled = run_tool(client, make_edit(client, real_png), "upscale")
    assert upscaled["kind"] == "image" and upscaled["edited_image_url"].endswith(".png")
    assert file_of(upscaled["edited_image_url"]).stat().st_size > 0


def test_upscale_refuses_long_videos(client, png, monkeypatch):
    job = make_video(client, png)
    monkeypatch.setattr(main.media, "probe", lambda _p: media.VideoInfo(832, 480, 24, 10, False))
    response = client.post(f"/api/jobs/{job['id']}/upscale")
    assert response.status_code == 422
    assert "up to 5 s" in response.json()["detail"]


def test_upscale_refuses_videos_that_are_already_720p(client, png, monkeypatch):
    job = make_video(client, png)
    monkeypatch.setattr(main.media, "probe", lambda _p: media.VideoInfo(1920, 1080, 24, 3, True))
    response = client.post(f"/api/jobs/{job['id']}/upscale")
    assert response.status_code == 422
    assert "already 1080p" in response.json()["detail"]


def test_upscale_needs_an_upscaler(client, png):
    job = make_video(client, png)
    client.app.state.upscaler = None
    response = client.post(f"/api/jobs/{job['id']}/upscale")
    assert response.status_code == 400


def test_upscale_says_when_the_gpu_quota_is_too_low(client, png, monkeypatch):
    job = make_video(client, png)
    client.app.state.upscaler = upscale.SeedVR2Upscaler("token", "some/space")
    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, hf_token="token"))
    monkeypatch.setattr(main.usage, "hf_gpu_quota", lambda _t: usage.GpuQuota(87.4, 300, None))
    response = client.post(f"/api/jobs/{job['id']}/upscale")
    assert response.status_code == 409
    assert "needs 100 s" in response.json()["detail"] and "87 s" in response.json()["detail"]


class FakeSpace:
    """Stands in for gradio_client.Client talking to the SeedVR2 Space."""

    def __init__(self, result_file: Path | None = None, error: Exception | None = None):
        self.result_file, self.error, self.calls = result_file, error, []

    def __call__(self, space_id, token=None, verbose=True):
        self.space_id = space_id
        return self

    def predict(self, *args, api_name):
        self.calls.append((args, api_name))
        if self.error:
            raise self.error
        return (None, None, str(self.result_file))


def test_seedvr2_copies_the_spaces_result(tmp_path, monkeypatch):
    made = tmp_path / "space_output.png"
    made.write_bytes(b"big picture")
    fake = FakeSpace(made)
    monkeypatch.setattr("gradio_client.Client", fake)

    source = tmp_path / "in.png"
    source.write_bytes(b"small picture")
    upscale.SeedVR2Upscaler("token", "ByteDance-Seed/SeedVR2-3B").upscale(source, tmp_path / "out.png", None)

    assert (tmp_path / "out.png").read_bytes() == b"big picture"
    assert fake.space_id == "ByteDance-Seed/SeedVR2-3B"
    (_file, seed, fps), api = fake.calls[0]
    assert api == "/generation_loop" and fps == 24


def test_seedvr2_quota_error_is_friendly(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "gradio_client.Client",
        FakeSpace(error=RuntimeError("You have exceeded your free ZeroGPU quota (100s requested vs. 0s left)")),
    )
    source = tmp_path / "in.png"
    source.write_bytes(b"x")
    with pytest.raises(upscale.ProviderError) as caught:
        upscale.SeedVR2Upscaler("t", "s").upscale(source, tmp_path / "out.png", None)
    assert caught.value.code == "quota_exceeded"


# ---------------------------------------------------------------- smooth


def test_smooth_doubles_the_frame_rate(client, png):
    smoothed = run_tool(client, make_video(client, png), "smooth")
    assert smoothed["status"] == "done" and smoothed["action"] == "smooth"
    assert media.probe(file_of(smoothed["video_url"])).fps == 48


def test_smooth_refuses_smooth_videos_and_images(client, png, monkeypatch):
    image = make_edit(client, png)
    assert client.post(f"/api/jobs/{image['id']}/smooth").status_code == 422
    video = make_video(client, png)
    monkeypatch.setattr(main.media, "probe", lambda _p: media.VideoInfo(832, 480, 60, 3, False))
    response = client.post(f"/api/jobs/{video['id']}/smooth")
    assert response.status_code == 422
    assert "already smooth" in response.json()["detail"]


# ---------------------------------------------------------------- extend


def test_extend_joins_a_new_clip(client, png):
    original = make_video(client, png)
    extended = run_tool(client, original, "extend", prompt="then it jumps", duration_seconds=3)

    assert extended["status"] == "done", extended
    assert extended["action"] == "extend" and extended["parent_id"] == original["id"]
    assert extended["prompt"] == "then it jumps"
    assert extended["duration_seconds"] == pytest.approx(5.96, abs=0.1)  # 3 s + 3 s - the repeated frame
    assert media.probe(file_of(extended["video_url"])).duration == pytest.approx(5.96, abs=0.1)
    assert file_of(extended["image_url"]).suffix == ".png"  # its photo is the original's last frame


def test_extend_checks_the_request(client, png, monkeypatch):
    job = make_video(client, png)
    assert client.post(f"/api/jobs/{job['id']}/extend", json={"prompt": "   "}).status_code == 422
    assert client.post(f"/api/jobs/{job['id']}/extend", json={"prompt": "go", "duration_seconds": 99}).status_code == 422

    monkeypatch.setattr(main.media, "probe", lambda _p: media.VideoInfo(832, 480, 24, 59, False))
    response = client.post(f"/api/jobs/{job['id']}/extend", json={"prompt": "go"})
    assert response.status_code == 422
    assert "up to 60 s" in response.json()["detail"]


def test_extend_needs_the_same_model(client, png):
    job = make_video(client, png)
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET provider = 'retired_model' WHERE id = ?", (job["id"],))
    response = client.post(f"/api/jobs/{job['id']}/extend", json={"prompt": "go"})
    assert response.status_code == 400


# ---------------------------------------------------------------- shared rules


def test_tools_need_a_finished_job(client, png):
    job = make_video(client, png)
    db.update_job(job["id"], status="running")
    assert client.post(f"/api/jobs/{job['id']}/smooth").status_code == 409
    db.update_job(job["id"], status="done")
    assert client.post("/api/jobs/nope/smooth").status_code == 404


def test_a_tool_job_fails_if_the_original_was_deleted(client, png):
    original = make_video(client, png)
    child = db.create_job(
        prompt="p", provider="mock", image_filename="x.png", duration_seconds=3, action="smooth", parent_id=original["id"]
    )
    client.delete(f"/api/jobs/{original['id']}")
    jobs.run_smooth_job(child["id"])
    failed = db.get_job(child["id"])
    assert failed["status"] == "failed" and "deleted" in failed["error_message"]


def test_deleting_a_tool_job_leaves_the_original(client, png):
    original = make_video(client, png)
    smoothed = run_tool(client, original, "smooth")
    client.delete(f"/api/jobs/{smoothed['id']}")
    assert file_of(original["video_url"]).exists() and file_of(original["image_url"]).exists()


# ---------------------------------------------------------------- WebP edits become PNG


def test_webp_edits_are_saved_as_png(client, webp):
    job = make_edit(client, webp, "image/webp", "red.webp")
    assert job["edited_image_url"].endswith(".png")
    assert file_of(job["edited_image_url"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert not any(settings.edits_dir.glob(f"{job['id']}.webp"))


# ---------------------------------------------------------------- media helpers


def test_join_keeps_sound_when_only_one_clip_has_it(tmp_path):
    sample = Path(main.__file__).parent / "assets" / "mock_sample.mp4"
    with_sound = tmp_path / "tone.mp4"
    media._run(
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-i", sample,
        "-map", "1:v", "-map", "0:a", "-c:v", "copy", "-c:a", "aac", "-shortest", with_sound,
    )
    media.join(sample, with_sound, tmp_path / "joined.mp4")
    joined = media.probe(tmp_path / "joined.mp4")
    assert joined.has_audio and joined.duration == pytest.approx(5.96, abs=0.1)
