"""
Tests for the xAI provider against a fake xAI server (httpx.MockTransport).
No network, no API key, no credit spent.
"""

import json

import httpx
import pytest

from app.providers import ContentBlockedError, GenerationOptions, ProviderError, QuotaExceededError
from app.providers.xai import XAIProvider

VIDEO_BYTES = b"fake-mp4-bytes"
VIDEO_URL = "https://vidgen.x.ai/xai-vidgen-bucket/xai-video-req-1.mp4"


class FakeXAI:
    """Answers like the real API: start -> a few pending polls -> done (or failed)."""

    def __init__(self, final: dict | None = None, start_status: int = 200, start_body: dict | None = None):
        self.final = final or {
            "status": "done",
            "progress": 100,
            "video": {"url": VIDEO_URL, "duration": 15, "respect_moderation": True},
            "model": "grok-imagine-video-1.5-lite",
            "usage": {"cost_in_usd_ticks": 3_000_000_000},  # $0.30
        }
        self.start_status = start_status
        self.start_body = start_body or {"request_id": "req-1"}
        self.polls = 0
        self.sent_body: dict | None = None
        self.auth_header: str | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/v1/videos/generations":
            self.sent_body = json.loads(request.content)
            self.auth_header = request.headers.get("authorization")
            return httpx.Response(self.start_status, json=self.start_body)
        if request.method == "GET" and request.url.path == "/v1/videos/req-1":
            self.polls += 1
            if self.polls < 3:
                return httpx.Response(200, json={"status": "pending", "progress": self.polls * 40})
            return httpx.Response(200, json=self.final)
        if str(request.url) == VIDEO_URL:
            return httpx.Response(200, content=VIDEO_BYTES)
        return httpx.Response(404)


@pytest.fixture
def image(tmp_path):
    path = tmp_path / "photo.png"
    path.write_bytes(b"\x89PNG fake")
    return path


def make_provider(fake: FakeXAI) -> XAIProvider:
    return XAIProvider(api_key="test-key", poll_interval=0, transport=httpx.MockTransport(fake))


def test_generates_downloads_and_reports_cost(image, tmp_path):
    fake = FakeXAI()
    output = tmp_path / "out.mp4"
    progress: list[int] = []

    result = make_provider(fake).generate(
        image, "waves roll in", output, GenerationOptions(duration_seconds=15, quality="draft"), progress.append
    )

    assert output.read_bytes() == VIDEO_BYTES
    assert result.cost_usd == 0.30
    assert progress == [40, 80]
    assert fake.auth_header == "Bearer test-key"
    body = fake.sent_body
    assert body["model"] == "grok-imagine-video-1.5-lite"
    assert body["resolution"] == "720p"
    assert body["duration"] == 15
    assert body["generate_audio"] is True
    assert body["image"]["url"].startswith("data:image/png;base64,")


def test_best_quality_uses_full_model_at_1080p(image, tmp_path):
    fake = FakeXAI()
    make_provider(fake).generate(image, "p", tmp_path / "o.mp4", GenerationOptions(duration_seconds=8, quality="best"))
    assert fake.sent_body["model"] == "grok-imagine-video-1.5"
    assert fake.sent_body["resolution"] == "1080p"


def test_cost_falls_back_to_price_list_without_usage(image, tmp_path):
    fake = FakeXAI(final={"status": "done", "video": {"url": VIDEO_URL}})
    result = make_provider(fake).generate(
        image, "p", tmp_path / "o.mp4", GenerationOptions(duration_seconds=10, quality="best")
    )
    assert result.cost_usd == pytest.approx(0.80)


def test_moderation_failure_is_content_blocked(image, tmp_path):
    fake = FakeXAI(
        final={"status": "failed", "error": {"code": "invalid_argument", "message": "Content blocked by moderation"}}
    )
    with pytest.raises(ContentBlockedError):
        make_provider(fake).generate(image, "p", tmp_path / "o.mp4", GenerationOptions(quality="draft"))


@pytest.mark.parametrize(
    "status,body,error_type,text",
    [
        (401, {"error": "Unauthorized"}, ProviderError, "API key"),
        # The real API answers a bad key with 400 (seen in a live check).
        (400, {"error": "Incorrect API key provided. You can obtain an API key from https://console.x.ai."},
         ProviderError, "XAI_API_KEY"),
        (402, {"error": "Insufficient credits"}, QuotaExceededError, "credit"),
        (429, {"error": "Too many requests"}, ProviderError, "rate-limiting"),
    ],
)
def test_start_errors_are_friendly(image, tmp_path, status, body, error_type, text):
    fake = FakeXAI(start_status=status, start_body=body)
    with pytest.raises(error_type, match=text):
        make_provider(fake).generate(image, "p", tmp_path / "o.mp4", GenerationOptions(quality="draft"))


def test_missing_api_key_fails_fast():
    with pytest.raises(ProviderError, match="XAI_API_KEY"):
        XAIProvider(api_key=None)
