"""
Tests for the free Hugging Face providers, with a fake gradio Client:
no network, no token, no GPU quota spent.
"""

import dataclasses

import pytest

from app.config import settings
from app.providers import ProviderError, QuotaExceededError, load_providers
from app.providers import hf_space
from app.providers.hf_space import HFSpaceImageEditor


class FakeClient:
    """Stands in for gradio_client.Client: records the call and returns (or raises) what the test set."""

    result = None
    error: Exception | None = None
    calls: list[dict] = []

    def __init__(self, space_id, token=None, verbose=True):
        self.space_id = space_id

    def predict(self, **kwargs):
        FakeClient.calls.append({"space_id": self.space_id, **kwargs})
        if FakeClient.error:
            raise FakeClient.error
        return FakeClient.result


@pytest.fixture
def fake_space(monkeypatch):
    FakeClient.result, FakeClient.error, FakeClient.calls = None, None, []
    monkeypatch.setattr(hf_space, "Client", FakeClient)
    monkeypatch.setattr(hf_space, "handle_file", lambda path: {"path": path})
    return FakeClient


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.png"
    path.write_bytes(b"input image")
    return path


def editor():
    return HFSpaceImageEditor(space_id="someone/qwen-edit", token="hf_test")


def test_edit_returns_the_spaces_image(fake_space, photo, tmp_path):
    output = tmp_path / "image.webp"
    output.write_bytes(b"edited image")
    fake_space.result = ([{"image": str(output), "caption": None}], 1234)

    result = editor().edit(photo, "make it an oil painting", None)

    assert result.content == b"edited image"
    assert result.extension == ".webp"
    assert result.cost_usd is None  # free: it spends GPU quota, not money
    [call] = fake_space.calls
    assert call["space_id"] == "someone/qwen-edit"
    assert call["api_name"] == "/infer"
    assert call["prompt"] == "make it an oil painting"
    assert call["images"] == [{"image": {"path": str(photo)}, "caption": None}]
    assert call["num_inference_steps"] == 4
    assert call["rewrite_prompt"] is False
    assert (call["width"], call["height"]) == (256, 256)  # = keep the input's shape


def test_edit_uses_a_random_seed_and_reports_it(fake_space, photo, tmp_path):
    output = tmp_path / "image.png"
    output.write_bytes(b"edited")
    fake_space.result = ([{"image": str(output)}], 1234)
    assert editor().edit(photo, "edit", None).seed == 1234
    assert fake_space.calls[0]["randomize_seed"] is True


@pytest.mark.parametrize("seed", [0, 48213])  # 0 is a real seed, not "random"
def test_edit_reuses_a_given_seed(fake_space, photo, tmp_path, seed):
    output = tmp_path / "image.png"
    output.write_bytes(b"edited")
    fake_space.result = ([{"image": str(output)}], seed)
    assert editor().edit(photo, "edit", None, seed).seed == seed
    [call] = fake_space.calls
    assert call["seed"] == seed
    assert call["randomize_seed"] is False


def test_edit_accepts_a_file_dict_in_the_gallery(fake_space, photo, tmp_path):
    output = tmp_path / "image.jpeg"
    output.write_bytes(b"edited")
    fake_space.result = ([{"image": {"path": str(output)}, "caption": None}], 1)
    assert editor().edit(photo, "edit", None).extension == ".jpg"


@pytest.mark.parametrize("gallery", [[], None, [{"image": "C:/does/not/exist.png"}]])
def test_edit_without_an_image_fails_clearly(fake_space, photo, gallery):
    fake_space.result = (gallery, 1)
    with pytest.raises(ProviderError, match="didn't return an image"):
        editor().edit(photo, "edit", None)


@pytest.mark.parametrize(
    "raw,error_type,message",
    [
        ("You have exceeded your GPU quota (60s requested vs. 10s left)", QuotaExceededError, "quota is used up"),
        ("The requested GPU duration (360s) is larger than the maximum allowed", ProviderError, "more GPU time"),
        ("No GPU is available right now", ProviderError, "busy"),
        ("RuntimeError", ProviderError, "couldn't make this image"),
    ],
)
def test_space_errors_become_friendly(fake_space, photo, raw, error_type, message):
    fake_space.error = RuntimeError(raw)
    with pytest.raises(ProviderError, match=message) as caught:
        editor().edit(photo, "edit", None)
    assert type(caught.value) is error_type


def test_editor_needs_a_token():
    with pytest.raises(ProviderError, match="HF_TOKEN"):
        HFSpaceImageEditor(space_id="someone/qwen-edit", token=None)


def test_hf_token_turns_on_wan_videos_and_qwen_edits():
    offered = load_providers(dataclasses.replace(settings, ai_provider="mock", providers=[], hf_token="hf_test"))
    entry = offered["hf_space"]
    assert entry.video.label == "Wan 2.2 on Hugging Face"
    assert entry.editor.label == "Qwen Image Edit on Hugging Face"
    assert entry.editor.space_id == settings.hf_edit_space_id
