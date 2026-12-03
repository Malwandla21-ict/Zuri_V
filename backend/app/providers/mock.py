"""
Mock provider: pretends to be an AI. It waits a few seconds, then returns a
sample video. It costs nothing, so use it for all UI work.

Testing tip: put a trigger word in the prompt to simulate failures:
    "[quota]"  -> behaves like Hugging Face's "GPU quota exceeded"
    "[fail]"   -> behaves like a generic generation failure
"""

import shutil
import time
from pathlib import Path

from .base import ProviderError, QuotaExceededError, VideoProvider

SAMPLE_VIDEO = Path(__file__).resolve().parents[1] / "assets" / "mock_sample.mp4"


class MockProvider(VideoProvider):
    name = "mock"

    def __init__(self, delay_seconds: float = 8.0) -> None:
        self.delay_seconds = delay_seconds

    def generate(self, image_path: Path, prompt: str, output_path: Path) -> None:
        time.sleep(self.delay_seconds)

        if "[quota]" in prompt.lower():
            raise QuotaExceededError(
                "The free GPU quota is used up for now. It refills over time. Please try again later."
            )
        if "[fail]" in prompt.lower():
            raise ProviderError("The AI service couldn't generate this video. Please try again.")

        shutil.copy(SAMPLE_VIDEO, output_path)
