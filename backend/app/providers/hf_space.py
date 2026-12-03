"""
Real provider: calls a public Wan 2.2 image-to-video Hugging Face Space
through gradio_client. The same calls as scripts/generate_once.py (Phase 1),
wrapped in the VideoProvider interface.
"""

import logging
import shutil
from pathlib import Path

from gradio_client import Client, handle_file

from .base import ProviderError, QuotaExceededError, VideoProvider

log = logging.getLogger(__name__)

QUOTA_PHRASES = ("quota", "exceeded your gpu", "gpu duration", "pro account", "retry in", "try again in")
BUSY_PHRASES = ("no gpu", "gpu is not available", "queue is full", "too many requests")


class HFSpaceProvider(VideoProvider):
    name = "hf_space"

    def __init__(self, space_id: str, token: str | None, duration_seconds: float = 2.0) -> None:
        if not token:
            raise ProviderError("HF_TOKEN is not set, so the hf_space provider can't run.")
        self.space_id = space_id
        self.token = token
        self.duration_seconds = duration_seconds

    def generate(self, image_path: Path, prompt: str, output_path: Path) -> None:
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
            video, _seed = client.predict(
                input_image=handle_file(str(image_path)),
                prompt=prompt,
                steps=6,
                duration_seconds=self.duration_seconds,
                randomize_seed=True,
                api_name="/generate_video",
            )
        except Exception as exc:
            raise self._friendly_error(exc) from exc

        # Depending on the gradio version, video is a path string or {"video": path}.
        video_path = video["video"] if isinstance(video, dict) else video
        if not video_path or not Path(video_path).is_file():
            raise ProviderError("The AI service finished but didn't return a video. Please try again.")
        shutil.copy(video_path, output_path)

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
