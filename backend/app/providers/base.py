"""
The provider interface: the one "shape" every AI service must fit.

The rest of the app only ever talks to `VideoProvider`. To add a new service
(fal, replicate, a Colab endpoint...) you write one new class with a
`generate()` method and register it in providers/__init__.py. Nothing else
changes. This is the "swappable AI" idea.
"""

from abc import ABC, abstractmethod
from pathlib import Path


class ProviderError(Exception):
    """Generation failed. `str(error)` must be safe and friendly to show users."""

    code = "provider_error"


class QuotaExceededError(ProviderError):
    """The AI service refused because we ran out of free GPU time."""

    code = "quota_exceeded"


class VideoProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, image_path: Path, prompt: str, output_path: Path) -> None:
        """
        Turn `image_path` + `prompt` into a video saved at `output_path` (.mp4).

        This is a normal blocking function: it may take minutes. The job runner
        calls it in a background thread so the API stays responsive.
        Raise ProviderError / QuotaExceededError with a user-friendly message.
        """
