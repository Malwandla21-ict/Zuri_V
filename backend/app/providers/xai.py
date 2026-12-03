"""
xAI provider: Grok Imagine Video through xAI's paid API.

Up to 15 s, with generated audio. Billed per second of video.
Docs: https://docs.grok.com/developers/model-capabilities/video/image-to-video

The API is asynchronous, like our own job system:
  POST /v1/videos/generations  -> {"request_id": ...}
  GET  /v1/videos/{request_id} -> {"status": "pending" | "done" | "failed", "progress": 0-100, ...}
When done, the video is at a temporary URL, so we download it right away.
"""

import base64
import logging
import mimetypes
import time
from pathlib import Path

import httpx

from .base import (
    Capabilities,
    ContentBlockedError,
    GenerationOptions,
    GenerationResult,
    ProgressCallback,
    ProviderError,
    QualityOption,
    QuotaExceededError,
    VideoProvider,
)

log = logging.getLogger(__name__)

API_BASE = "https://api.x.ai/v1"
USD_TICKS = 10_000_000_000  # the API reports cost in ticks: 1 USD = 1e10 ticks

# Quality id -> (model, resolution). Prices from https://docs.grok.com/docs/models
MODELS = {
    "draft": ("grok-imagine-video-1.5-lite", "720p"),
    "best": ("grok-imagine-video-1.5", "1080p"),
}


class XAIProvider(VideoProvider):
    name = "xai"
    capabilities = Capabilities(
        min_duration=1,
        max_duration=15,
        duration_step=1,  # the API takes whole seconds
        default_duration=15,
        supports_seed=False,  # the API has no seed parameter
        has_audio=True,
        cost_basis="usd",
        qualities=(
            QualityOption("draft", "Draft · 720p", usd_per_second=0.02),
            QualityOption("best", "Best · 1080p", usd_per_second=0.08),
        ),
    )

    def __init__(
        self,
        api_key: str | None,
        poll_interval: float = 5.0,
        timeout_seconds: float = 20 * 60,
        transport: httpx.BaseTransport | None = None,  # lets tests fake the API
    ) -> None:
        if not api_key:
            raise ProviderError("XAI_API_KEY is not set, so the xai provider can't run.")
        self.api_key = api_key
        self.poll_interval = poll_interval
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def generate(
        self,
        image_path: Path,
        prompt: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,
    ) -> GenerationResult:
        quality = self.capabilities.quality(options.quality)
        assert quality is not None  # validated by the API route
        model, resolution = MODELS[quality.id]
        seconds = int(round(options.duration_seconds))

        body = {
            "model": model,
            "prompt": prompt,
            "image": {"url": _data_uri(image_path)},
            "duration": seconds,
            "resolution": resolution,
            "generate_audio": True,
        }

        with httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=60,
            transport=self.transport,
        ) as http:
            response = self._send(http, "POST", "/videos/generations", json=body)
            request_id = response.json()["request_id"]
            log.info("xAI request %s started (%s, %ss, %s)", request_id, model, seconds, resolution)

            result = self._wait(http, request_id, on_progress)

        self._download(result["video"]["url"], output_path)

        ticks = (result.get("usage") or {}).get("cost_in_usd_ticks")
        cost = ticks / USD_TICKS if ticks is not None else seconds * (quality.usd_per_second or 0)
        return GenerationResult(cost_usd=round(cost, 4))

    def _wait(self, http: httpx.Client, request_id: str, on_progress: ProgressCallback | None) -> dict:
        deadline = time.monotonic() + self.timeout_seconds
        while time.monotonic() < deadline:
            data = self._send(http, "GET", f"/videos/{request_id}").json()
            status = data.get("status")
            if status == "done":
                return data
            if status == "failed":
                raise _failure_error(data.get("error") or {})
            if on_progress and data.get("progress") is not None:
                on_progress(int(data["progress"]))
            time.sleep(self.poll_interval)
        raise ProviderError("xAI took too long to generate this video. Please try again.")

    def _download(self, url: str, output_path: Path) -> None:
        # A separate client without the Authorization header: the video lives on
        # another host, and the API key should only ever go to api.x.ai.
        try:
            with httpx.Client(timeout=120, follow_redirects=True, transport=self.transport) as plain:
                with plain.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise ProviderError("The video was generated but couldn't be downloaded. Please try again.")
                    with output_path.open("wb") as out:
                        for chunk in response.iter_bytes():
                            out.write(chunk)
        except httpx.HTTPError as exc:
            log.warning("Downloading the xAI video failed: %s", exc)
            raise ProviderError("The video was generated but couldn't be downloaded. Please try again.") from exc

    @staticmethod
    def _send(http: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            log.warning("xAI request failed: %s", exc)
            raise ProviderError("Couldn't reach xAI. Check your internet connection and try again.") from exc
        if response.is_success:
            return response
        raise _http_error(response)


def _data_uri(image_path: Path) -> str:
    mime = mimetypes.guess_type(image_path.name)[0] or "image/jpeg"
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    error = body.get("error", body)
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


def _http_error(response: httpx.Response) -> ProviderError:
    detail = _error_text(response)
    log.warning("xAI returned %s: %s", response.status_code, detail)
    lowered = detail.lower()
    # xAI answers a bad key with 400 "Incorrect API key provided", not only 401/403.
    bad_key = response.status_code in (401, 403) or "api key" in lowered
    if bad_key and "credit" not in lowered:
        return ProviderError("xAI rejected the API key. Check XAI_API_KEY in your .env file.")
    if response.status_code == 402 or "credit" in lowered or "balance" in lowered:
        return QuotaExceededError("Your xAI credit has run out. Add credit at console.x.ai and try again.")
    if response.status_code == 429:
        return ProviderError("xAI is rate-limiting requests right now. Wait a minute and try again.")
    if "moderation" in lowered or "blocked" in lowered:
        return ContentBlockedError("xAI's content filter blocked this image or prompt.")
    if response.status_code == 400:
        return ProviderError(f"xAI rejected the request: {detail}")
    return ProviderError("xAI couldn't start this video. Please try again in a few minutes.")


def _failure_error(error: dict) -> ProviderError:
    message = str(error.get("message") or "unknown error")
    log.warning("xAI generation failed: %s (%s)", message, error.get("code"))
    if "moderation" in message.lower() or "blocked" in message.lower():
        return ContentBlockedError("xAI's content filter blocked this image or prompt.")
    if error.get("code") == "invalid_argument":
        return ProviderError(f"xAI rejected the request: {message}")
    return ProviderError("xAI couldn't generate this video. Please try again.")
