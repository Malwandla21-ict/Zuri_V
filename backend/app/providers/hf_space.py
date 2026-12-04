"""
Real provider: calls a public Wan 2.2 image-to-video Hugging Face Space
through gradio_client. The same calls as scripts/generate_once.py (Phase 1),
wrapped in the VideoProvider interface.
"""

import logging
import shutil
from pathlib import Path

from gradio_client import Client, handle_file

from .base import (
    Capabilities,
    GenerationOptions,
    GenerationResult,
    ProgressCallback,
    ProviderError,
    QuotaExceededError,
    VideoProvider,
)

log = logging.getLogger(__name__)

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
            raise self._friendly_error(exc) from exc

        # Depending on the gradio version, video is a path string or {"video": path}.
        video_path = video["video"] if isinstance(video, dict) else video
        if not video_path or not Path(video_path).is_file():
            raise ProviderError("The AI service finished but didn't return a video. Please try again.")
        shutil.copy(video_path, output_path)
        return GenerationResult(seed=int(used_seed) if used_seed is not None else options.seed)

    @staticmethod
    def _friendly_error(exc: Exception) -> ProviderError:
        """Turn raw Space errors into messages a user can understand."""
        raw = str(exc)
        log.warning("Space call failed: %s", raw)  # the full detail goes to the server log only
        text = raw.lower()
        if any(phrase in text for phrase in QUOTA_PHRASES):
            return QuotaExceededError(
                "The free Hugging Face GPU quota is used up for now. It refills over time "
                "(roughly daily). Please try again later."
            )
        if any(phrase in text for phrase in BUSY_PHRASES):
            return ProviderError("The AI service is busy right now. Please try again in a few minutes.")
        return ProviderError("The AI service couldn't generate this video. Please try a different image or prompt.")
