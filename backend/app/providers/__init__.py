"""
Provider registry: picks the AI service based on the AI_PROVIDER env var.

To add a provider later:
  1. create providers/<name>.py with a class that extends VideoProvider
  2. add a branch for it in get_provider() below
  3. set AI_PROVIDER=<name>
"""

from ..config import Settings
from .base import (
    MAX_SEED,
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

AVAILABLE_PROVIDERS = ("mock", "hf_space", "xai")


def get_provider(settings: Settings) -> VideoProvider:
    # Imports are inside the branches so each provider's libraries load only when used.
    name = settings.ai_provider
    if name == "mock":
        from .mock import MockProvider

        return MockProvider(delay_seconds=settings.mock_delay_seconds)
    if name == "hf_space":
        from .hf_space import HFSpaceProvider

        return HFSpaceProvider(space_id=settings.hf_space_id, token=settings.hf_token)
    if name == "xai":
        from .xai import XAIProvider

        return XAIProvider(api_key=settings.xai_api_key)
    raise ValueError(f"Unknown AI_PROVIDER '{name}'. Choose one of: {', '.join(AVAILABLE_PROVIDERS)}")


__all__ = [
    "AVAILABLE_PROVIDERS",
    "MAX_SEED",
    "Capabilities",
    "ContentBlockedError",
    "GenerationOptions",
    "GenerationResult",
    "ProgressCallback",
    "ProviderError",
    "QualityOption",
    "QuotaExceededError",
    "VideoProvider",
    "get_provider",
]
