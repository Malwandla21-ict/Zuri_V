"""
Replace character on your own rented GPU: MiniMax H3 with akatz-ai's Character Swap LoRA (v1.5).

The scene clip and the character photo go to H3's reference model (ref2va), the same one
"Make a new scene" uses: the clip is <Video 1>, the photo is <Picture 1>. Sampling follows
the swap LoRA author's tested recipe: the 8-step FL2V turbo LoRA (768p) at 1.0, the swap
LoRA at 1.0, er_sde sampler, normal schedule, 8 steps, CFG 1, H3's own flow shift (12 / 3).
Everything is ComfyUI's built-in nodes; the author's extra plugin (H3 Relay: person masks,
long-clip windows) isn't needed for one shot of up to 15 s.

Modes:
- swap: the character takes the person's place; the scene, camera and other people stay.
- motion ("Copy the moves"): the character does the clip's movements in their own setting
  (no swap LoRA, just H3 reference to video with the clip as the motion reference).

The clip's own sound goes in as the reference soundtrack and is put back on the result.
"""

import logging
import secrets
import time
from pathlib import Path

import httpx

from . import media
from .providers import ProviderError
from .providers.comfy_h3 import H3Provider, canvas_size, frame_count
from .replace import CharacterReplacer, ReplaceQuality

log = logging.getLogger(__name__)

SWAP_LORA = "h3_character_swap_v1.5.safetensors"
TURBO_LORA = "minimax_h3_fl2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors"
REFERENCE_MODEL = "minimax_h3_ref2va_pruned_bf16.safetensors"
STEPS = 8

PROMPTS = {
    "swap": (
        "Replace the main person in <Video 1> with the character in <Picture 1>. Keep the character's face, hair, "
        "body and clothing exactly as in <Picture 1>. Follow the performance in <Video 1> exactly: pose, gaze, "
        "expression, lip movement and every movement, with the same timing. Preserve the scene, camera, framing, "
        "lighting and any other people in <Video 1>. Photorealistic, natural skin texture."
    ),
    "motion": (
        "The character in <Picture 1> performs exactly the movements of the person in <Video 1>: the same pose, "
        "gestures, expressions, lip movement and timing, filmed the same way. Keep the character's face, hair, body, "
        "clothing and setting from <Picture 1>. Photorealistic, natural skin texture."
    ),
}


class GpuReplacer(CharacterReplacer):
    name = "h3_swap"
    label = "MiniMax H3 Character Swap on your GPU"
    cost_basis = "usd"  # GPU time, billed by the hour: the GPU card shows the cost
    min_seconds = 3
    max_seconds = 15  # H3 takes reference videos of 2-15 s
    default_seconds = 5
    qualities = (ReplaceQuality(id="high", label="High", size="768p, your clip's shape"),)

    def __init__(self, gpu, poll_interval: float = 4.0, transport: httpx.BaseTransport | None = None) -> None:
        self.gpu = gpu
        self._comfy = H3Provider(gpu, poll_interval=poll_interval, transport=transport)

    def replace(self, scene: Path, photo: Path, destination: Path, mode: str, seconds: int, quality: str) -> None:
        info = media.probe(scene)
        width, height = canvas_size(info.width, info.height)
        frames = frame_count(min(seconds, info.duration) if info.duration else seconds)
        clip = destination.with_name(destination.stem + ".24fps.mp4")  # H3 wants its reference video at 24 fps
        raw = destination.with_name(destination.stem + ".raw.mp4")
        comfy = self._comfy
        target = self.gpu.target()  # friendly error if the GPU is off
        started = time.monotonic()
        try:
            media.to_fps(scene, clip, 24)
            with self.gpu.in_use(), httpx.Client(
                base_url=target.url,
                headers={"Authorization": f"Bearer {target.password}"},
                timeout=120,
                transport=comfy.transport,
            ) as http:
                clip_name = comfy._upload(http, clip)
                photo_name = comfy._upload(http, photo)
                workflow = build_swap_workflow(
                    clip_name, photo_name, mode, width, height, frames, secrets.randbelow(2**32), info.has_audio
                )
                response = comfy._send(http, "POST", "/prompt", json={"prompt": workflow, "client_id": "zuri"})
                if response.status_code == 400:
                    log.warning("ComfyUI refused the swap workflow: %s", response.text[:2000])
                    raise ProviderError("The GPU refused this job (its setup may be incomplete). Try Stop and Start.")
                prompt_id = response.json()["prompt_id"]
                log.info("Swap job %s: %s, %dx%d, %d frames", prompt_id, mode, width, height, frames)
                expected = 60 + STEPS * 14 * (frames / 124) ** 1.3
                video = comfy._wait(http, prompt_id, started, expected, None)
                comfy._download(http, video, raw)
            if info.has_audio:  # the clip's own sound, trimmed to the result
                media.copy_audio(raw, scene, destination)
            else:
                raw.replace(destination)
        finally:
            clip.unlink(missing_ok=True)
            raw.unlink(missing_ok=True)


def build_swap_workflow(
    clip_name: str, photo_name: str, mode: str, width: int, height: int, frames: int, seed: int, has_audio: bool
) -> dict:
    model = ["21", 0]
    workflow = {
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": REFERENCE_MODEL, "weight_dtype": "default"}},
        "21": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["2", 0], "shift_video": 12.0, "shift_audio": 3.0}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "type": "minimax", "device": "default"}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_video_vae_fp16.safetensors"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}},
        "6": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model, "lora_name": TURBO_LORA, "strength_model": 1.0}},
        "30": {"class_type": "LoadVideo", "inputs": {"file": clip_name}},
        "31": {"class_type": "GetVideoComponents", "inputs": {"video": ["30", 0]}},
        "32": {"class_type": "LoadImage", "inputs": {"image": photo_name}},
        "7": {
            "class_type": "MiniMaxH3ReferenceToVideo",
            "inputs": {
                "clip": ["3", 0],
                "vae": ["4", 0],
                "audio_vae": ["5", 0],
                "prompt": PROMPTS[mode],
                "width": width,
                "height": height,
                "length": frames,
                "ref_image_size": "match",
                "ref_images.ref_image_0": ["32", 0],
                "ref_videos.ref_video_0": ["31", 0],
            },
        },
        "8": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "er_sde"}},
        "10": {"class_type": "BasicScheduler", "inputs": {"model": ["6", 0], "scheduler": "normal", "steps": STEPS, "denoise": 1.0}},
        "11": {"class_type": "BasicGuider", "inputs": {"model": ["6", 0], "conditioning": ["7", 0]}},
        "12": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {"noise": ["8", 0], "guider": ["11", 0], "sampler": ["9", 0], "sigmas": ["10", 0], "latent_image": ["7", 1]},
        },
        "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["4", 0]}},
        "15": {"class_type": "CreateVideo", "inputs": {"images": ["13", 0], "fps": 24.0}},
        "16": {"class_type": "SaveVideo", "inputs": {"video": ["15", 0], "filename_prefix": "zuri/swap", "format": "auto", "codec": "auto"}},
    }
    if has_audio:  # the clip's soundtrack helps H3 keep the timing (lips, beats)
        workflow["7"]["inputs"]["ref_video_audios.ref_video_audio_0"] = ["31", 1]
    if mode == "swap":
        workflow["20"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["6", 0], "lora_name": SWAP_LORA, "strength_model": 1.0}}
        workflow["10"]["inputs"]["model"] = ["20", 0]
        workflow["11"]["inputs"]["model"] = ["20", 0]
    return workflow
