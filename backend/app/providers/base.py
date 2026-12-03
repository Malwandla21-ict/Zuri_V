"""
The provider interface: the one "shape" every AI service must fit.

The rest of the app only ever talks to `VideoProvider`. To add a new service
you write one new class with `capabilities` and a `generate()` method and
register it in providers/__init__.py. Nothing else changes.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MAX_SEED = 2_147_483_647  # largest 32-bit signed integer

ProgressCallback = Callable[[int], None]  # receives 0-100


class ProviderError(Exception):
    """Generation failed. `str(error)` must be safe and friendly to show users."""

    code = "provider_error"


class QuotaExceededError(ProviderError):
    """Out of free GPU time or paid credit."""

    code = "quota_exceeded"


class ContentBlockedError(ProviderError):
    """The service's content filter refused the image or prompt."""

    code = "content_blocked"


@dataclass(frozen=True)
class QualityOption:
    id: str
    label: str
    usd_per_second: float | None = None


@dataclass(frozen=True)
class Capabilities:
    """What a provider supports. Sent to the frontend so the UI can adapt."""

    min_duration: float
    max_duration: float
    duration_step: float
    default_duration: float
    supports_seed: bool
    has_audio: bool
    cost_basis: Literal["free", "gpu_quota", "usd"]
    qualities: tuple[QualityOption, ...] = ()

    def quality(self, quality_id: str | None) -> QualityOption | None:
        """Look up a quality by id; None picks the first (default) one."""
        if not self.qualities:
            return None
        if quality_id is None:
            return self.qualities[0]
        return next((q for q in self.qualities if q.id == quality_id), None)


@dataclass(frozen=True)
class GenerationOptions:
    """User-adjustable settings, already validated against the provider's capabilities."""

    duration_seconds: float = 2.0
    seed: int | None = None  # None = random
    quality: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    seed: int | None = None  # the seed actually used, if the provider has seeds
    cost_usd: float | None = None  # what this video cost, for paid providers


class VideoProvider(ABC):
    name: str = "base"
    capabilities: Capabilities

    @abstractmethod
    def generate(
        self,
        image_path: Path,
        prompt: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,
    ) -> GenerationResult:
        """
        Turn `image_path` + `prompt` into a video saved at `output_path` (.mp4).

        This is a normal blocking function: it may take minutes. The job runner
        calls it in a background thread so the API stays responsive.
        Call `on_progress(percent)` if the service reports progress.
        Raise a ProviderError subclass with a user-friendly message on failure.
        """
