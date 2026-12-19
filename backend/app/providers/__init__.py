"""
Provider registry: builds every AI service the app offers, so people can switch
between them in the UI (the "Model" picker).

Which services are offered:
  - PROVIDERS in .env (e.g. "mock,xai") lists them explicitly; each must work.
  - Without PROVIDERS, every service that's set up is offered: mock always,
    hf_space when HF_TOKEN is set, xai when XAI_API_KEY is set, and h3 (MiniMax H3
    on your own rented GPU) when RUNPOD_API_KEY is set.
AI_PROVIDER is the one selected by default and must be among them.

To add a provider later:
  1. create providers/<name>.py with a class that extends VideoProvider
  2. add a branch for it in create_provider() below and its name to AVAILABLE_PROVIDERS
If the service can also edit images, add an ImageEditor class and a branch in
create_image_editor(). Providers without one simply aren't offered in Edit mode.
"""

import logging
from dataclasses import dataclass

from ..config import Settings
from .base import (
    MAX_SEED,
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

AVAILABLE_PROVIDERS = ("mock", "hf_space", "xai", "h3")


@dataclass(frozen=True)
class ProviderEntry:
    """One AI service the app offers: its video maker and, if it has one, its image editor."""

    video: VideoProvider
    editor: ImageEditor | None

    @property
    def name(self) -> str:
        return self.video.name


def create_provider(name: str, settings: Settings) -> VideoProvider:
    # Imports are inside the branches so each provider's libraries load only when used.
    if name == "mock":
        from .mock import MockProvider

        return MockProvider(delay_seconds=settings.mock_delay_seconds)
    if name == "hf_space":
        from .hf_space import HFSpaceProvider

        return HFSpaceProvider(space_id=settings.hf_space_id, token=settings.hf_token)
    if name == "xai":
        from .xai import XAIProvider

        return XAIProvider(api_key=settings.xai_api_key)
    if name == "h3":
        from ..gpu import get_gpu_manager
        from .comfy_h3 import H3Provider

        gpu = get_gpu_manager(settings)
        if gpu is None:
            raise ProviderError("RUNPOD_API_KEY is not set, so the h3 provider (your own GPU) can't run.")
        return H3Provider(gpu)
    raise ValueError(f"Unknown provider '{name}'. Choose from: {', '.join(AVAILABLE_PROVIDERS)}")


def create_image_editor(name: str, settings: Settings) -> ImageEditor | None:
    """The image editor that goes with a provider, or None if that service can't edit images."""
    if name == "mock":
        from .mock import MockImageEditor

        return MockImageEditor(delay_seconds=settings.mock_delay_seconds)
    if name == "xai":
        from .xai import XAIImageEditor

        return XAIImageEditor(api_key=settings.xai_api_key)
    if name == "hf_space":
        from .hf_space import HFSpaceImageEditor

        # Wan only makes videos, so edits go to a Qwen-Image-Edit Space with the same token.
        return HFSpaceImageEditor(space_id=settings.hf_edit_space_id, token=settings.hf_token)
    return None


def load_providers(settings: Settings) -> dict[str, ProviderEntry]:
    """Build the offered providers, keyed by name. Fails fast if the configuration is wrong."""
    explicit = bool(settings.providers)
    names = settings.providers or list(AVAILABLE_PROVIDERS)
    if settings.ai_provider not in names:
        raise ValueError(
            f"AI_PROVIDER '{settings.ai_provider}' isn't in PROVIDERS ({', '.join(names)}). Add it or change AI_PROVIDER."
        )

    entries: dict[str, ProviderEntry] = {}
    for name in names:
        try:
            entries[name] = ProviderEntry(create_provider(name, settings), create_image_editor(name, settings))
        except ProviderError as exc:
            # A missing key. Fatal for the default or a provider listed on purpose; otherwise just skip it.
            if explicit or name == settings.ai_provider:
                raise
            log.info("Not offering %s: %s", name, exc)
    return entries


__all__ = [
    "AVAILABLE_PROVIDERS",
    "MAX_SEED",
    "Capabilities",
    "ContentBlockedError",
    "GenerationOptions",
    "GenerationResult",
    "ImageEditCapabilities",
    "ImageEditResult",
    "ImageEditor",
    "ProgressCallback",
    "ProviderError",
    "QualityOption",
    "QuotaExceededError",
    "VideoProvider",
    "ProviderEntry",
    "create_image_editor",
    "create_provider",
    "load_providers",
]
