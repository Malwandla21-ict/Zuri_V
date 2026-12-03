"""
Provider registry: picks the AI service based on the AI_PROVIDER env var.

To add a provider later (e.g. "fal"):
  1. create providers/fal.py with a class that extends VideoProvider
  2. add a branch for it in get_provider() below
  3. set AI_PROVIDER=fal
"""

from ..config import Settings
from .base import (
    MAX_DURATION_SECONDS,
    MAX_SEED,
    MIN_DURATION_SECONDS,
    GenerationOptions,
    GenerationResult,
    ProviderError,
    QuotaExceededError,
    VideoProvider,
)

AVAILABLE_PROVIDERS = ("mock", "hf_space")


def get_provider(settings: Settings) -> VideoProvider:
    name = settings.ai_provider
    if name == "mock":
        from .mock import MockProvider

        return MockProvider(delay_seconds=settings.mock_delay_seconds)
    if name == "hf_space":
        # Imported here so the mock provider works even without gradio_client installed.
        from .hf_space import HFSpaceProvider

        return HFSpaceProvider(space_id=settings.hf_space_id, token=settings.hf_token)
    raise ValueError(f"Unknown AI_PROVIDER '{name}'. Choose one of: {', '.join(AVAILABLE_PROVIDERS)}")


__all__ = [
    "AVAILABLE_PROVIDERS",
    "MAX_DURATION_SECONDS",
    "MAX_SEED",
    "MIN_DURATION_SECONDS",
    "GenerationOptions",
    "GenerationResult",
    "ProviderError",
    "QuotaExceededError",
    "VideoProvider",
    "get_provider",
]
