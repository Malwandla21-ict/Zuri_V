"""
Upscaling on your own rented GPU: SeedVR2 in ComfyUI, the same pod as MiniMax H3 (see gpu.py).

SeedVR2 (ByteDance) is a one-step restoration model: it doesn't just enlarge the picture,
it redraws fine detail such as skin pores, hair and fabric. This uses the biggest version,
7B "sharp" at full precision (fp16), the variant tuned for the most detail. The GPU has
96 GB of memory, so nothing has to be cut down to fit.

The workflow is ComfyUI's own (built-in SeedVR2 nodes, official template
utility_seedvr2_3b_int8_upscale_video), sent through the API:
  video -> frames -> resize to the target size -> SeedVR2 preprocess -> VAE encode
  -> split into chunks that fit in memory -> one sampling step per chunk -> merge
  -> VAE decode -> colour-match to the original -> video (same frame rate)
The sound is put back afterwards by Zuri (jobs.py), from the original file.
"""

import logging
import secrets
import time
from pathlib import Path

import httpx

from . import media
from .providers import ProviderError
from .providers.comfy_h3 import H3Provider, _failure
from .upscale import Upscaler

log = logging.getLogger(__name__)

SEEDVR_MODEL = "seedvr2_7b_sharp_fp16.safetensors"
SEEDVR_VAE = "seedvr2_ema_vae_fp16.safetensors"
TEMPORAL_OVERLAP = 2  # latent frames shared between chunks and crossfaded, so chunk joins don't show
COLOR_FIX = "lab"  # keep the original's colours (the node's default)
VIDEO_TARGETS = (720, 1080)  # short side of the result: 720p or 1080p
MAX_SECONDS = 30  # the longest piece of a video one upscale takes (you pick which part)
MAX_IMAGE_SIDE = 2160


class GpuUpscaler(Upscaler):
    name = "seedvr2_gpu"
    label = "SeedVR2 7B on your GPU"
    cost_basis = "usd"  # GPU time, billed by the hour: the GPU card shows the cost
    max_video_frames = 30 * 30  # 30 s at 30 fps; longer just takes proportionally longer
    video_short_side = 1080  # already 1080p or bigger: nothing to gain
    image_size = "2× bigger, up to 4K"
    video_size = "1080p"  # from finished results; uploads pick 720p or 1080p

    def __init__(self, gpu, poll_interval: float = 4.0, transport: httpx.BaseTransport | None = None) -> None:
        self.gpu = gpu  # gpu.GpuManager; main.py's GPU-ready check looks for this
        # The H3 provider already knows how to talk to ComfyUI on the pod (auth, retries, upload, download).
        self._comfy = H3Provider(gpu, poll_interval=poll_interval, transport=transport)
        self.timeout_seconds = 60 * 60

    def upscale(
        self,
        source: Path,
        destination: Path,
        fps: float | None,
        target: int | None = None,
        on_progress=None,
    ) -> None:
        video = fps is not None
        if video:
            info = media.probe(source)
            short = target or 1080
            frames = info.frames
        else:
            width, height = media.image_size(source)
            short = min(MAX_IMAGE_SIDE, max(1080, 2 * min(width, height)))
            frames = 1

        comfy = self._comfy
        target_info = self.gpu.target()  # friendly error if the GPU is off
        started = time.monotonic()
        with self.gpu.in_use(), httpx.Client(
            base_url=target_info.url,
            headers={"Authorization": f"Bearer {target_info.password}"},
            timeout=120,
            transport=comfy.transport,
        ) as http:
            name = comfy._upload(http, source)
            seed = secrets.randbelow(2**32)
            workflow = build_upscale_workflow(name, short, seed, video)
            response = comfy._send(http, "POST", "/prompt", json={"prompt": workflow, "client_id": "zuri"})
            if response.status_code == 400:
                log.warning("ComfyUI refused the upscale workflow: %s", response.text[:2000])
                raise ProviderError("The GPU refused the upscale (its setup may be incomplete). Try Stop and Start.")
            prompt_id = response.json()["prompt_id"]
            log.info("Upscale job %s: %d frames to %dp", prompt_id, frames, short)
            # A guess for the progress bar: model loading, then time per frame, more for bigger output.
            expected = 60 + frames * 0.6 * (short / 1080) ** 2
            result = self._wait(http, prompt_id, started, expected, ".mp4" if video else ".png", on_progress)
            comfy._download(http, result, destination)

    def _wait(self, http, prompt_id, started, expected, suffix, on_progress) -> dict:
        deadline = started + self.timeout_seconds
        while time.monotonic() < deadline:
            response = self._comfy._send(http, "GET", f"/history/{prompt_id}")
            entry = response.json().get(prompt_id) if response.is_success else None
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error" or not status.get("completed", True):
                    raise _failure(status)
                found = find_output(entry.get("outputs") or {}, suffix)
                if found is None:
                    raise ProviderError("The GPU finished but didn't save the upscaled file. Please try again.")
                return found
            if on_progress:
                on_progress(min(95, int((time.monotonic() - started) / expected * 100)))
            time.sleep(self._comfy.poll_interval)
        raise ProviderError("The upscale took too long. Please try a shorter video.")


def find_output(outputs: dict, suffix: str) -> dict | None:
    for node in outputs.values():
        for key in ("images", "videos", "gifs"):
            for item in node.get(key) or []:
                if str(item.get("filename", "")).lower().endswith(suffix):
                    return item
    return None


def build_upscale_workflow(file_name: str, short_side: int, seed: int, video: bool) -> dict:
    """ComfyUI's official SeedVR2 upscale workflow in API form, for a video or a single image."""
    workflow: dict = {}
    if video:
        workflow["1"] = {"class_type": "LoadVideo", "inputs": {"file": file_name}}
        workflow["2"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["1", 0]}}
        frames = ["2", 0]
    else:
        workflow["1"] = {"class_type": "LoadImage", "inputs": {"image": file_name}}
        frames = ["1", 0]
    workflow.update(
        {
            "3": {
                "class_type": "ResizeImageMaskNode",
                "inputs": {
                    "input": frames,
                    "resize_type": "scale shorter dimension",
                    "resize_type.shorter_size": short_side,
                    "scale_method": "lanczos",
                },
            },
            "4": {"class_type": "SeedVR2Preprocess", "inputs": {"resized_images": ["3", 0]}},
            "5": {"class_type": "VAELoader", "inputs": {"vae_name": SEEDVR_VAE}},
            "6": {"class_type": "UNETLoader", "inputs": {"unet_name": SEEDVR_MODEL, "weight_dtype": "default"}},
            "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["4", 0], "vae": ["5", 0]}},
        }
    )
    latent = ["7", 0]
    if video:  # long videos are sampled in chunks that fit in memory, then crossfaded back together
        workflow["8"] = {
            "class_type": "SeedVR2TemporalChunk",
            "inputs": {"latent": latent, "temporal_overlap": TEMPORAL_OVERLAP, "chunking_mode": "auto"},
        }
        latent = ["8", 0]
    workflow["9"] = {"class_type": "SeedVR2Conditioning", "inputs": {"model": ["6", 0], "vae_conditioning": latent}}
    workflow["10"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["6", 0],
            "positive": ["9", 0],
            "negative": ["9", 1],
            "latent_image": latent,
            "seed": seed,
            "steps": 1,  # SeedVR2 restores in one step
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
        },
    }
    sampled = ["10", 0]
    if video:
        workflow["11"] = {"class_type": "SeedVR2TemporalMerge", "inputs": {"latents": sampled, "temporal_overlap": ["8", 1]}}
        sampled = ["11", 0]
    workflow["12"] = {"class_type": "VAEDecode", "inputs": {"samples": sampled, "vae": ["5", 0]}}
    workflow["13"] = {
        "class_type": "SeedVR2PostProcessing",
        "inputs": {"images": ["12", 0], "original_resized_images": ["3", 0], "color_correction_method": COLOR_FIX},
    }
    if video:
        workflow["14"] = {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": ["2", 2]}}
        workflow["15"] = {
            "class_type": "SaveVideo",
            "inputs": {"video": ["14", 0], "filename_prefix": "zuri/upscaled", "format": "auto", "codec": "auto"},
        }
    else:
        workflow["15"] = {"class_type": "SaveImage", "inputs": {"images": ["13", 0], "filename_prefix": "zuri/upscaled"}}
    return workflow
