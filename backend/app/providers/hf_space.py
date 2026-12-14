"""
Free providers on Hugging Face Spaces, called through gradio_client:

- HFSpaceProvider: Wan 2.2 image-to-video. The same calls as
  scripts/generate_once.py (Phase 1), wrapped in the VideoProvider interface.
- HFSpaceImageEditor: Qwen-Image-Edit, a free open image-editing model from the
  same company as Wan, run on a fast "Lightning" (4-step) Space.

Both spend the same free ZeroGPU quota that comes with HF_TOKEN.
"""

import logging
import shutil
from pathlib import Path

from gradio_client import Client, handle_file

from .base import (
    Capabilities,
    GenerationOptions,
    GenerationResult,
    ImageEditCapabilities,
    ImageEditor,
    ImageEditResult,
    ProgressCallback,
    ProviderError,
    QuotaExceededError,
    VideoProvider,
)

log = logging.getLogger(__name__)

# A Space whose jobs ask for more GPU time than a free account may use at once.
TOO_LONG_PHRASES = ("larger than the maximum allowed",)
QUOTA_PHRASES = ("quota", "exceeded your gpu", "gpu duration", "pro account", "retry in", "try again in")
BUSY_PHRASES = ("no gpu", "gpu is not available", "queue is full", "too many requests")


class HFSpaceProvider(VideoProvider):
    name = "hf_space"
    label = "Wan 2.2 on Hugging Face"
    # The Space accepts 0.5-5 s; below 1 s isn't useful.
    capabilities = Capabilities(
        min_duration=1,
        max_duration=5,
        duration_step=0.5,
        default_duration=2,
        supports_seed=True,
        has_audio=False,
        cost_basis="gpu_quota",
    )

    # Fixed on purpose: this Space's fast "Lightning" setup is tuned for ~6 steps
    # and guidance 1. Raising them mostly burns quota without better results.
    STEPS = 6

    def __init__(self, space_id: str, token: str | None) -> None:
        if not token:
            raise ProviderError("HF_TOKEN is not set, so the hf_space provider can't run.")
        self.space_id = space_id
        self.token = token

    def generate(
        self,
        image_path: Path,
        prompt: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,  # the Space doesn't report progress
    ) -> GenerationResult:
        try:
            # A fresh client per job: generation takes minutes, and a long-lived
            # connection to a Space that went to sleep can go stale.
            client = Client(self.space_id, token=self.token, verbose=False)
        except Exception as exc:
            log.exception("Could not connect to Space %s", self.space_id)
            raise ProviderError(
                "The AI service is unavailable right now (it may be asleep or restarting). "
                "Please try again in a few minutes."
            ) from exc

        try:
            video, used_seed = client.predict(
                input_image=handle_file(str(image_path)),
                prompt=prompt,
                steps=self.STEPS,
                duration_seconds=options.duration_seconds,
                seed=options.seed if options.seed is not None else 0,
                randomize_seed=options.seed is None,
                api_name="/generate_video",
            )
        except Exception as exc:
            raise _friendly_error(exc, "video") from exc

        # Depending on the gradio version, video is a path string or {"video": path}.
        video_path = video["video"] if isinstance(video, dict) else video
        if not video_path or not Path(video_path).is_file():
            raise ProviderError("The AI service finished but didn't return a video. Please try again.")
        shutil.copy(video_path, output_path)
        return GenerationResult(seed=int(used_seed) if used_seed is not None else options.seed)



class HFSpaceImageEditor(ImageEditor):
    name = "hf_space"  # offered under the same provider as Wan, so one HF_TOKEN turns on both
    label = "Qwen Image Edit on Hugging Face"
    capabilities = ImageEditCapabilities(cost_basis="gpu_quota", min_pixels=64, supports_seed=True)

    # The Space's fast "Lightning" setup: 4 steps at guidance 1. More steps would
    # ask for more GPU time than a free account gets per job.
    STEPS = 4
    GUIDANCE = 1.0
    AUTO_SIZE = 256  # 256 x 256 tells the Space to keep the input's shape

    def __init__(self, space_id: str, token: str | None) -> None:
        if not token:
            raise ProviderError("HF_TOKEN is not set, so the hf_space provider can't run.")
        self.space_id = space_id
        self.token = token

    def edit(self, image_path: Path, prompt: str, quality: str | None, seed: int | None = None) -> ImageEditResult:
        try:
            client = Client(self.space_id, token=self.token, verbose=False)
        except Exception as exc:
            log.exception("Could not connect to Space %s", self.space_id)
            raise ProviderError(
                "The image editor is unavailable right now (it may be asleep or restarting). "
                "Please try again in a few minutes."
            ) from exc

        try:
            gallery, used_seed = client.predict(
                images=[{"image": handle_file(str(image_path)), "caption": None}],
                prompt=prompt,
                seed=seed if seed is not None else 0,
                randomize_seed=seed is None,
                true_guidance_scale=self.GUIDANCE,
                num_inference_steps=self.STEPS,
                height=self.AUTO_SIZE,
                width=self.AUTO_SIZE,
                rewrite_prompt=False,  # use the prompt as written (rewriting calls another paid AI)
                api_name="/infer",
            )
        except Exception as exc:
            raise _friendly_error(exc, "image") from exc

        path = _first_image_path(gallery)
        if path is None:
            raise ProviderError("The image editor finished but didn't return an image. Please try again.")
        extension = path.suffix.lower().replace(".jpeg", ".jpg")
        if extension not in (".jpg", ".png", ".webp"):
            raise ProviderError("The image editor returned a file type we can't show. Please try again.")
        return ImageEditResult(
            content=path.read_bytes(),
            extension=extension,
            seed=int(used_seed) if used_seed is not None else seed,
        )


def _first_image_path(gallery) -> Path | None:
    """The Space returns a gallery: [{"image": path or {"path": ...}, "caption": ...}, ...]."""
    if not isinstance(gallery, list) or not gallery:
        return None
    item = gallery[0]
    image = item.get("image") if isinstance(item, dict) else item
    if isinstance(image, dict):
        image = image.get("path")
    if not image or not Path(image).is_file():
        return None
    return Path(image)


def _friendly_error(exc: Exception, what: str, fallback: str | None = None) -> ProviderError:
    """Turn raw Space errors into messages a user can understand. `fallback` replaces the generic last one."""
    raw = str(exc)
    log.warning("Space call failed: %s", raw)  # the full detail goes to the server log only
    text = raw.lower()
    if any(phrase in text for phrase in TOO_LONG_PHRASES):
        return ProviderError(
            "This Hugging Face Space needs more GPU time per job than a free account allows. "
            "Point the app at a faster Space."
        )
    if any(phrase in text for phrase in QUOTA_PHRASES):
        return QuotaExceededError(
            "The free Hugging Face GPU quota is used up for now. It refills over time "
            "(roughly daily). Please try again later."
        )
    if any(phrase in text for phrase in BUSY_PHRASES):
        return ProviderError("The AI service is busy right now. Please try again in a few minutes.")
    return ProviderError(fallback or f"The AI service couldn't make this {what}. Please try a different image or prompt.")
