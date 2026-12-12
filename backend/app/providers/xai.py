"""
xAI provider: Grok Imagine through xAI's paid API. One API key, two jobs:

- XAIProvider turns an image into a video (up to 15 s, with generated audio),
  billed per second of video.
  Docs: https://docs.grok.com/developers/model-capabilities/video/image-to-video
- XAIImageEditor edits an image from a text instruction, billed per image.
  Docs: https://docs.grok.com/developers/model-capabilities/images/editing

The API is asynchronous, like our own job system:
  POST /v1/videos/generations  -> {"request_id": ...}
  GET  /v1/videos/{request_id} -> {"status": "pending" | "done" | "failed", "progress": 0-100, ...}
When done, the video is at a temporary URL, so we download it right away.

Image edits are synchronous: POST /v1/images/edits answers with the image
itself (base64), usually within a few seconds.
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
    ImageEditCapabilities,
    ImageEditor,
    ImageEditResult,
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

# Quality id -> image model. Prices from https://docs.grok.com/docs/models
IMAGE_MODELS = {
    "standard": "grok-imagine-image",
    "best": "grok-imagine-image-2.0",
}

# Limits from the xAI docs ("Image input models"). Uploads are already capped at
# MAX_UPLOAD_MB (10 MB by default), well under xAI's 25 MiB per image.
MIN_INPUT_PIXELS = 512  # e.g. 16x32 or 23x23; each side must also be at least 8 px

# Words in an xAI error that mean its content filter said no.
BLOCKED_WORDS = ("moderation", "blocked", "content policy", "safety")

IMAGE_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


class XAIProvider(VideoProvider):
    name = "xai"
    label = "Grok Imagine (xAI)"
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
            response = _send(http, "POST", "/videos/generations", json=body)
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
            data = _send(http, "GET", f"/videos/{request_id}").json()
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



class XAIImageEditor(ImageEditor):
    name = "xai"
    label = "Grok Imagine (xAI)"
    capabilities = ImageEditCapabilities(
        cost_basis="usd",
        qualities=(
            QualityOption("standard", "Standard", usd_per_image=0.02),  # grok-imagine-image
            QualityOption("best", "Best", usd_per_image=0.04),  # grok-imagine-image-2.0
        ),
        min_pixels=MIN_INPUT_PIXELS,
    )

    def __init__(
        self,
        api_key: str | None,
        timeout_seconds: float = 180,
        transport: httpx.BaseTransport | None = None,  # lets tests fake the API
    ) -> None:
        if not api_key:
            raise ProviderError("XAI_API_KEY is not set, so the xai provider can't run.")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def edit(
        self,
        image_path: Path,
        prompt: str,
        quality: str | None,
        seed: int | None = None,  # the API has no seed parameter, so this is never set
    ) -> ImageEditResult:
        option = self.capabilities.quality(quality)
        assert option is not None  # validated by the API route
        model = IMAGE_MODELS[option.id]

        body = {
            "model": model,
            "prompt": prompt,
            "image": {"url": _data_uri(image_path)},
            # The image comes back inside the answer, so there's no second download
            # and no temporary URL that could expire first.
            "response_format": "b64_json",
        }

        with httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as http:
            log.info("xAI image edit started (%s)", model)
            data = _send(http, "POST", "/images/edits", json=body, what="image").json()

        items = data.get("data") or []
        if not items:
            raise ProviderError("xAI didn't send an image back. Please try again.")
        item = items[0]
        if item.get("respect_moderation") is False:
            raise ContentBlockedError("xAI's content filter blocked this image or prompt.")
        if not item.get("b64_json"):
            raise ProviderError("xAI didn't send an image back. Please try again.")

        try:
            content = base64.b64decode(item["b64_json"], validate=True)
        except ValueError as exc:
            raise ProviderError("xAI sent back an image we couldn't read. Please try again.") from exc

        ticks = (data.get("usage") or {}).get("cost_in_usd_ticks")
        cost = ticks / USD_TICKS if ticks is not None else (option.usd_per_image or 0)
        return ImageEditResult(
            content=content,
            extension=_image_extension(item.get("mime_type"), content),
            cost_usd=round(cost, 4),
        )


def _send(http: httpx.Client, method: str, path: str, what: str = "video", **kwargs) -> httpx.Response:
    try:
        response = http.request(method, path, **kwargs)
    except httpx.TimeoutException as exc:
        log.warning("xAI request timed out: %s", exc)
        raise ProviderError(f"xAI took too long to answer. Please try this {what} again.") from exc
    except httpx.HTTPError as exc:
        log.warning("xAI request failed: %s", exc)
        raise ProviderError("Couldn't reach xAI. Check your internet connection and try again.") from exc
    if response.is_success:
        return response
    raise _http_error(response, what)


def _image_extension(mime_type: str | None, content: bytes) -> str:
    if mime_type in IMAGE_EXTENSIONS:
        return IMAGE_EXTENSIONS[mime_type]
    # No (or an unexpected) type: recognise the file from its first bytes.
    if content.startswith(b"\x89PNG"):
        return ".png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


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


def _http_error(response: httpx.Response, what: str = "video") -> ProviderError:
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
    if any(word in lowered for word in BLOCKED_WORDS):
        return ContentBlockedError("xAI's content filter blocked this image or prompt.")
    if response.status_code == 400 or response.status_code == 422:
        return ProviderError(f"xAI rejected the request: {detail}")
    if response.status_code == 413:
        return ProviderError("The image is too large for xAI. The limit is 25 MB.")
    return ProviderError(f"xAI couldn't make this {what}. Please try again in a few minutes.")


def _failure_error(error: dict) -> ProviderError:
    message = str(error.get("message") or "unknown error")
    log.warning("xAI generation failed: %s (%s)", message, error.get("code"))
    if "moderation" in message.lower() or "blocked" in message.lower():
        return ContentBlockedError("xAI's content filter blocked this image or prompt.")
    if error.get("code") == "invalid_argument":
        return ProviderError(f"xAI rejected the request: {message}")
    return ProviderError("xAI couldn't generate this video. Please try again.")
