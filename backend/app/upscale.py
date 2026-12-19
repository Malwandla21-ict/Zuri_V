"""
Upscalers: make a finished image or video bigger and sharper.

SeedVR2 (by ByteDance) is an AI upscaler: rather than just stretching the
picture, it redraws fine detail such as skin, fabric and wood grain. It runs on
a free Hugging Face Space, so it uses the same daily GPU quota as Wan and Qwen.
"""

import shutil
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal

from . import media
from .config import Settings
from .providers import ProviderError


class Upscaler(ABC):
    name: str
    label: str
    cost_basis: Literal["free", "gpu_quota", "usd"]
    gpu_seconds: int | None = None  # GPU time the Space reserves per run; you need this much quota left
    max_video_frames: int  # longer videos are refused (the Space would cut them off)
    # Videos whose short side is already this big are refused: the result wouldn't be any bigger.
    video_short_side: int = 720
    image_size: str  # rough output size, for the UI
    video_size: str

    @abstractmethod
    def upscale(
        self, source: Path, destination: Path, fps: float | None, target: int | None = None, on_progress=None
    ) -> None:
        """
        Upscale `source` (an image, or a video when `fps` is given) into `destination`. Blocking.
        `target` is the result's short side for videos (only the GPU upscaler lets you choose).
        """


class SeedVR2Upscaler(Upscaler):
    name = "seedvr2"
    label = "SeedVR2 on Hugging Face"
    cost_basis = "gpu_quota"
    gpu_seconds = 100  # the Space asks ZeroGPU for 100 s per run
    max_video_frames = 121  # about 5 s at 24 fps
    image_size = "about 2560 × 1440"
    video_size = "720p"

    def __init__(self, token: str | None, space_id: str):
        self.token = token
        self.space_id = space_id

    def upscale(self, source: Path, destination: Path, fps: float | None, target=None, on_progress=None) -> None:
        from gradio_client import Client, handle_file

        from .providers.hf_space import _friendly_error

        try:
            client = Client(self.space_id, token=self.token, verbose=False)
            result = client.predict(handle_file(str(source)), 666, round(fps or 24), api_name="/generation_loop")
        except Exception as exc:
            raise _friendly_error(exc, "upscale") from exc

        # The Space returns (image, video, download link); the download link is the file it made.
        output = result[2] if isinstance(result, (list, tuple)) and len(result) > 2 else None
        if isinstance(output, dict):
            output = output.get("path") or output.get("video")
        if not output or not Path(output).exists():
            raise ProviderError("The upscaler didn't send a result back. Please try again.")
        shutil.copyfile(output, destination)


class MockUpscaler(Upscaler):
    """For UI work and tests: doubles the size with a plain resize, no AI, no quota."""

    name = "mock"
    label = "Mock upscaler (plain 2× resize)"
    cost_basis = "free"
    max_video_frames = 121
    image_size = "2× bigger"
    video_size = "2× bigger"

    def __init__(self, delay_seconds: float = 0):
        self.delay_seconds = delay_seconds

    def upscale(self, source: Path, destination: Path, fps: float | None, target=None, on_progress=None) -> None:
        time.sleep(self.delay_seconds)
        media.scale(source, destination)


def create_upscaler(settings: Settings) -> Upscaler | None:
    """
    UPSCALER=gpu|seedvr2|mock|none. By default: SeedVR2 7B on your rented GPU when there's a
    Runpod key, else SeedVR2 on Hugging Face when there's a token, else the mock.
    """
    choice = settings.upscaler or ("gpu" if settings.runpod_api_key else "seedvr2" if settings.hf_token else "mock")
    if choice == "gpu":
        from .gpu import get_gpu_manager
        from .gpu_upscale import GpuUpscaler

        if not settings.runpod_api_key:
            raise ValueError("UPSCALER=gpu needs RUNPOD_API_KEY.")
        return GpuUpscaler(get_gpu_manager(settings))
    if choice == "seedvr2":
        return SeedVR2Upscaler(settings.hf_token, settings.hf_upscale_space_id)
    if choice == "mock":
        return MockUpscaler(settings.mock_delay_seconds)
    if choice == "none":
        return None
    raise ValueError(f"Unknown UPSCALER '{choice}'. Use gpu, seedvr2, mock or none.")
