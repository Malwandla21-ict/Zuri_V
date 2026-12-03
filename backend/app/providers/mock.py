"""
Mock provider: pretends to be an AI. It waits a few seconds, reporting
progress, then returns a sample video. Free, so use it for all UI work.

Testing tip: put a trigger word in the prompt to simulate failures:
    "[quota]"  -> out of quota/credit
    "[blocked]" -> content filter refusal
    "[fail]"   -> generic generation failure
"""

import random
import shutil
import time
from pathlib import Path

from .base import (
    MAX_SEED,
    Capabilities,
    ContentBlockedError,
    GenerationOptions,
    GenerationResult,
    ProgressCallback,
    ProviderError,
    QuotaExceededError,
    VideoProvider,
)

SAMPLE_VIDEO = Path(__file__).resolve().parents[1] / "assets" / "mock_sample.mp4"
PROGRESS_STEPS = 4


class MockProvider(VideoProvider):
    name = "mock"
    capabilities = Capabilities(
        min_duration=1,
        max_duration=15,
        duration_step=0.5,
        default_duration=2,
        supports_seed=True,
        has_audio=False,
        cost_basis="free",
    )

    def __init__(self, delay_seconds: float = 8.0) -> None:
        self.delay_seconds = delay_seconds

    def generate(
        self,
        image_path: Path,
        prompt: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,
    ) -> GenerationResult:
        for step in range(PROGRESS_STEPS):
            time.sleep(self.delay_seconds / PROGRESS_STEPS)
            if on_progress:
                on_progress(int((step + 1) / PROGRESS_STEPS * 100))

        text = prompt.lower()
        if "[quota]" in text:
            raise QuotaExceededError("The quota is used up for now. Please try again later.")
        if "[blocked]" in text:
            raise ContentBlockedError("The content filter blocked this image or prompt.")
        if "[fail]" in text:
            raise ProviderError("The AI service couldn't generate this video. Please try again.")

        shutil.copy(SAMPLE_VIDEO, output_path)
        seed = options.seed if options.seed is not None else random.randint(0, MAX_SEED)
        return GenerationResult(seed=seed)
