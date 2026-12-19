"""
Replace character: the route, the job, the mock and Wan Animate (with a fake gradio
Client: no network, no GPU quota spent). Real ffmpeg cuts the mock's sample video
(3 s, 24 fps, 832x480, no sound).
"""

import dataclasses
from pathlib import Path

import pytest

from app import media, replace, usage
from app.config import settings
from app.providers import ProviderError
from app.providers.mock import SAMPLE_VIDEO

SCENE = SAMPLE_VIDEO.read_bytes()


def start_replacement(client, png, **fields):
    data = {"duration_seconds": "2", "consent": "true", **fields}
    files = {
        "video": ("scene.mp4", SCENE, "video/mp4"),
        "image": ("character.png", png, "image/png"),
    }
    return client.post("/api/replacements", files=files, data=data)


def finished(client, response):
    assert response.status_code == 202, response.json()
    return client.get(f"/api/jobs/{response.json()['job_id']}").json()


def file_of(url: str) -> Path:
    return settings.uploads_dir / url.split("/")[-1] if "/uploads/" in url else settings.videos_dir / url.split("/")[-1]


@pytest.fixture
def character_id(client):
    return client.post("/api/characters", json={"name": "Kai", "kind": "original"}).json()["id"]


def test_health_describes_replace(client):
    info = client.get("/api/health").json()["tools"]["replace"]
    assert info["label"].startswith("Mock")
    assert (info["min_seconds"], info["max_seconds"]) == (2, 20)
    assert [q["id"] for q in info["qualities"]] == ["low", "medium"]
    assert info["gpu_seconds"] is None  # the mock is free
    assert info["max_upload_mb"] == 2048


def test_swap_a_saved_character_into_a_scene(client, png, character_id):
    job = finished(client, start_replacement(client, png, character_id=character_id, consent="false", start_seconds="0.5"))

    assert job["status"] == "done", job
    assert job["kind"] == "video" and job["action"] == "replace" and job["parent_id"] is None
    assert job["replace_mode"] == "swap" and job["quality"] == "low"
    assert job["prompt"] == "Character swap: Kai"
    assert job["provider"] == "mock_replace"
    # Only the chosen 2 s were kept, at 30 frames a second.
    scene = media.probe(file_of(job["scene_video_url"]))
    assert abs(scene.duration - 2) < 0.1 and scene.fps == 30
    assert file_of(job["video_url"]).exists()
    assert abs(job["duration_seconds"] - 2) < 0.1
    # The temporary full upload is gone.
    assert not list(settings.uploads_dir.glob(f"{job['id']}.upload*"))


def test_copy_the_moves_with_an_uploaded_photo(client, png):
    job = finished(client, start_replacement(client, png, mode="motion", quality="medium"))
    assert job["prompt"] == "Copy the moves"
    assert job["replace_mode"] == "motion" and job["quality"] == "medium"


def test_an_uploaded_photo_needs_consent(client, png):
    response = start_replacement(client, png, consent="false")
    assert response.status_code == 422
    assert "adult who agreed" in response.json()["detail"]


@pytest.mark.parametrize(
    ("fields", "code", "words"),
    [
        ({"duration_seconds": "1"}, 422, "between 2 and 20"),
        ({"duration_seconds": "21"}, 422, "between 2 and 20"),
        ({"quality": "ultra"}, 422, "Unknown quality"),
        ({"character_id": "nope"}, 404, "not found"),
        ({"start_seconds": "2"}, 422, "doesn't fit"),  # 2 s from 2 s in a 3 s clip
        ({"mode": "dance"}, 422, ""),
    ],
)
def test_bad_requests_are_refused(client, png, fields, code, words):
    response = start_replacement(client, png, **fields)
    assert response.status_code == code, response.json()
    assert words in str(response.json()["detail"])


def test_only_videos_are_taken_as_the_scene(client, png):
    response = client.post(
        "/api/replacements",
        files={"video": ("scene.gif", b"GIF89a", "image/gif"), "image": ("c.png", png, "image/png")},
        data={"duration_seconds": "2", "consent": "true"},
    )
    assert response.status_code == 415


def test_unreadable_video_is_refused_and_cleaned_up(client, png):
    before = set(settings.uploads_dir.iterdir())
    response = client.post(
        "/api/replacements",
        files={"video": ("scene.mp4", b"not a video", "video/mp4"), "image": ("c.png", png, "image/png")},
        data={"duration_seconds": "2", "consent": "true"},
    )
    assert response.status_code == 422
    assert "Couldn't read this video" in response.json()["detail"]
    assert set(settings.uploads_dir.iterdir()) == before


def test_needs_a_replacer(client, png):
    client.app.state.replacer = None
    assert start_replacement(client, png).status_code == 400


def test_deleting_removes_the_scene_clip(client, png):
    job = finished(client, start_replacement(client, png))
    scene = file_of(job["scene_video_url"])
    assert scene.exists()
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
    assert not scene.exists()


def test_a_failed_run_is_recorded(client, png, monkeypatch):
    def broken(*_args):
        raise ProviderError("Wan Animate couldn't make this video.")

    monkeypatch.setattr(replace.MockReplacer, "replace", broken)
    job = finished(client, start_replacement(client, png))
    assert job["status"] == "failed" and job["error_code"] == "provider_error"
    assert job["video_url"] is None


# ---------------------------------------------------------------- GPU quota


def wan_animate(client, monkeypatch, remaining, total=300):
    client.app.state.replacer = replace.WanAnimateReplacer("token", "some/space")
    monkeypatch.setattr(replace, "settings", dataclasses.replace(settings, hf_token="token"))
    monkeypatch.setattr(replace.usage, "hf_gpu_quota", lambda _t: usage.GpuQuota(remaining, total, None))


def test_gpu_time_follows_the_space(client):
    replacer = replace.WanAnimateReplacer("t", "s")
    assert replacer.gpu_seconds(2, "low") == 110
    assert replacer.gpu_seconds(2, "medium") == 220
    assert replacer.gpu_seconds(10, "low") == 270
    assert replacer.gpu_seconds(21, "low") is None


def test_refuses_when_the_quota_left_is_too_small(client, png, monkeypatch):
    wan_animate(client, monkeypatch, remaining=102.6)
    response = start_replacement(client, png)
    assert response.status_code == 409
    assert "needs 110 s" in response.json()["detail"] and "103 s are left" in response.json()["detail"]


def test_refuses_runs_bigger_than_a_whole_day(client, png, monkeypatch):
    wan_animate(client, monkeypatch, remaining=300)
    response = start_replacement(client, png, duration_seconds="6", quality="medium")
    assert response.status_code == 422
    assert "more than the 300 s" in response.json()["detail"]


def test_health_lists_wan_animate_gpu_times(client, monkeypatch):
    wan_animate(client, monkeypatch, remaining=300)
    info = client.get("/api/health").json()["tools"]["replace"]
    assert info["gpu_seconds"]["low"][0] == 110  # 2 s
    assert info["gpu_seconds"]["medium"][8] == 540  # 10 s


# ---------------------------------------------------------------- Wan Animate Space


def inputs(tmp_path) -> tuple[Path, Path]:
    """gradio_client's handle_file checks that the files exist."""
    scene, photo = tmp_path / "scene.mp4", tmp_path / "photo.png"
    scene.write_bytes(b"clip")
    photo.write_bytes(b"photo")
    return scene, photo


class FakeSpace:
    def __init__(self, result_file: Path | None = None, error: Exception | None = None):
        self.result_file, self.error, self.calls = result_file, error, []

    def __call__(self, space_id, token=None, verbose=True):
        self.space_id = space_id
        return self

    def predict(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return ({"video": str(self.result_file), "subtitles": None}, "pose.mp4", "bg.mp4", "mask.mp4", "face.mp4")


def test_wan_animate_sends_the_right_settings(tmp_path, monkeypatch):
    made = tmp_path / "space_output.mp4"
    made.write_bytes(b"swapped")
    fake = FakeSpace(made)
    monkeypatch.setattr("gradio_client.Client", fake)

    replace.WanAnimateReplacer("token", "alexnasa/Wan2.2-Animate-ZEROGPU").replace(
        *inputs(tmp_path), tmp_path / "out.mp4", "motion", 4, "medium"
    )

    assert (tmp_path / "out.mp4").read_bytes() == b"swapped"
    call = fake.calls[0]
    assert call["api_name"] == "/animate_scene"
    assert call["rc_str"] == "Pose Retarget" and call["resolution_choice"] == "Medium Res"
    assert call["max_duration_s"] == 4


@pytest.mark.parametrize(
    ("message", "code", "words"),
    [
        ("You have exceeded your free GPU quota (110s requested vs. 40s left)", "quota_exceeded", "quota"),
        ("CUDA error: something exploded", "provider_error", "one person who stays clearly in view"),
    ],
)
def test_wan_animate_errors_are_friendly(tmp_path, monkeypatch, message, code, words):
    monkeypatch.setattr("gradio_client.Client", FakeSpace(error=RuntimeError(message)))
    with pytest.raises(ProviderError) as caught:
        replace.WanAnimateReplacer("t", "s").replace(*inputs(tmp_path), tmp_path / "c.mp4", "swap", 2, "low")
    assert caught.value.code == code
    assert words in str(caught.value)


def test_usage_shows_the_gpu_quota_for_replace_alone(client, monkeypatch):
    """Even with only the mock video model on offer, Replace character's GPU quota is reported."""
    from app import main

    wan_animate(client, monkeypatch, remaining=250)
    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, hf_token="token"))
    monkeypatch.setattr(main.usage, "hf_gpu_quota", lambda _t: usage.GpuQuota(250, 300, None))
    providers = client.get("/api/usage").json()["providers"]
    assert [p["id"] for p in providers] == ["hf_space"]
    assert providers[0]["gpu_quota"]["remaining_seconds"] == 250
