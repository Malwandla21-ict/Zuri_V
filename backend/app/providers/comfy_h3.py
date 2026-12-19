"""
MiniMax H3 on your own rented GPU: ComfyUI on a Runpod pod (see gpu.py).

Each video is one ComfyUI job, sent the same way the ComfyUI web page sends it:
  POST /upload/image  -> the photo goes into ComfyUI's input folder
  POST /prompt        -> the workflow (workflows/h3_i2v_api.json, filled in) -> {"prompt_id": ...}
  GET  /history/{id}  -> empty while it runs, then the outputs (the saved .mp4)
  GET  /view?...      -> download the video
Every request carries the pod's ComfyUI password (the template's proxy checks it).

Two things matter a lot for quality, both learned on the first GPU day:
- H3 stretches the photo to the video's width x height, so the size is worked
  out from the photo's own shape (like ComfyUI's adapt_canvas: 768 px short edge).
- H3 was trained on MiniMax's structured prompts, not plain sentences, so the
  user's words are wrapped in that format (see write_prompt).

Before H3 runs, a prompt writer (Qwen3.5-9B through ComfyUI's Generate Text node) looks at
the photo and turns a short idea into a detailed one: what the body does second by second,
the physics, the camera, the sound. MiniMax's own service does this step for its users,
but it wasn't released, and short prompts are why clips come out slow or off-script.
If the writer fails or declines, the user's own words are used.

Every video also gets fal's realism LoRA for people (skin, faces, natural gestures).
"""

import json
import logging
import secrets
import time
import uuid
from pathlib import Path

import httpx

from .. import media
from .base import (
    MAX_SEED,
    Capabilities,
    GenerationOptions,
    GenerationResult,
    ProgressCallback,
    ProviderError,
    QualityOption,
    VideoProvider,
)

log = logging.getLogger(__name__)

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "workflows" / "h3_i2v_api.json"
REFERENCE_WORKFLOW_PATH = WORKFLOW_PATH.with_name("h3_r2v_api.json")
MAX_REFERENCES = 9  # H3 takes up to 9 reference pictures
FPS = 24
CANVAS_MULTIPLE = 32  # from ComfyUI's comfy_extras/nodes_minimax_h3.py
BASE_SHORT_EDGE = 768
MAX_PIXELS = 768 * 1344

# Quality id -> sampling steps, and whether the turbo LoRA is on.
QUALITIES = {"quick": (8, True), "best": (20, False)}
REFERENCE_QUALITIES = {"quick": (4, True), "best": (20, False)}  # its turbo LoRA is a 4-step one

# Reference to Video has no starting photo, so the shape is a choice: aspect id -> (width, height) ratio.
# ("portrait" is 9:16; the id is kept so older jobs still read right.)
ASPECTS = {"portrait": (9, 16), "portrait_3_4": (3, 4), "square": (1, 1), "landscape": (16, 9)}
SECONDS_PER_STEP = 11.0  # measured on an RTX PRO 6000: 5 s at 768p

# fal's MiniMax-H3-Realism-People-LoRA: its card says start the prompt with the trigger word;
# 1.0 is the intended strength, 0.6-0.8 lighter. Lighter here, as it's stacked on the turbo LoRA.
REALISM_LORA = "h3-realism-people-t2v-i2v-r2v.safetensors"
REALISM_TRIGGER = "r34l1sm"
REALISM_STRENGTH = 0.8

PROMPT_WRITER = "qwen3.5_9b_w4a8_gptq.safetensors"
WRITER_SECONDS = 30  # time added to the progress estimate for writing the prompt
LONG_PROMPT = 900  # a prompt this long is already detailed: use it as it is
WRITER_INSTRUCTION = """You write prompts for MiniMax H3, an AI video model with sound. The attached picture is {role}. \
Turn the user's idea into one detailed prompt for a {seconds}-second video.

The user's idea:
\"\"\"
{idea}
\"\"\"

Rules:
- Do exactly what the user asked, all of it, in their order. Add nothing that changes the story. Keep any dialogue word for word, in quotes.
- The action starts at 0 seconds: no slow build-up and no slow motion. Movements happen at real-life speed unless the user asks otherwise.
- Write a timeline that covers the whole {seconds} seconds, like [0s-2s] ..., [2s-4s] ..., up to {seconds}s.
- For each moment, describe the body precisely: which limbs move and how fast, weight shifting, momentum, feet hitting the ground, hair and clothes reacting, breathing, facial expression. Physics must be realistic: gravity, inertia, contact, impacts.
- {keep}
- Say how the camera films it: shot size and movement (for example a handheld medium shot, a slow push-in, a static wide shot).
- Style: photorealistic, natural lighting, realistic skin texture, filmed on a real camera, unless the user asks for another style.
- Plain English sentences, at most 230 words for the scene. No headings, lists, markdown or explanations.
- If the idea has Sound: or Music: lines, use them.

Answer in exactly this form:
<the scene: the style first, then the timeline>
Sound: <what you hear: the actions, the place, any voices>
Music: <the music, or none>"""
ROLE_START = "the first frame of the video: the video starts exactly on it"
KEEP_START = "Keep the same person, face, body, clothing and setting as in the picture, and describe them briefly so they stay the same."
ROLE_REFERENCE = "a reference photo of the character: the video does not start on it, it shows who the character is"
KEEP_REFERENCE = "Keep the character looking exactly like the picture (face, body, hair, clothing unless the user changes them), and describe them briefly. The setting comes from the user's idea."
REFUSALS = ("i can't", "i cannot", "i can not", "i'm sorry", "i am sorry", "sorry", "i'm unable", "i am unable", "as an ai")

TRANSIENT = (502, 503, 504, 520, 522, 524)  # Runpod's proxy while ComfyUI is busy or starting


class H3Provider(VideoProvider):
    name = "h3"
    label = "MiniMax H3 (your GPU)"
    capabilities = Capabilities(
        min_duration=5,
        max_duration=15,  # H3 was trained on 5-15 s
        duration_step=1,
        default_duration=5,
        supports_seed=True,
        has_audio=True,
        cost_basis="usd",  # billed per hour of GPU, not per video: the GPU card shows the cost
        qualities=(  # the first is the default: full quality, as the user asked
            QualityOption("best", "Best · full quality, about 5 min"),
            QualityOption("quick", "Quick · turbo, about 2 min"),
        ),
    )

    def __init__(
        self,
        gpu,  # gpu.GpuManager
        poll_interval: float = 4.0,
        timeout_seconds: float = 40 * 60,
        transport: httpx.BaseTransport | None = None,  # lets tests fake ComfyUI
    ) -> None:
        self.gpu = gpu
        self.poll_interval = poll_interval
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    def generate(
        self,
        image_path: Path,
        prompt: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,
    ) -> GenerationResult:
        quality = self.capabilities.quality(options.quality)
        assert quality is not None  # validated by the API route
        steps, turbo = QUALITIES[quality.id]
        width, height = canvas_size(*media.image_size(image_path))
        return self._run(
            [image_path],
            prompt,
            (ROLE_START, KEEP_START),
            lambda names, seed, scene: build_workflow(
                names[0], write_prompt(scene), width, height, frame_count(options.duration_seconds), seed, steps, turbo
            ),
            output_path,
            options,
            on_progress,
        )

    def generate_from_references(
        self,
        reference_paths: list[Path],
        prompt: str,
        aspect: str,
        output_path: Path,
        options: GenerationOptions,
        on_progress: ProgressCallback | None = None,
    ) -> GenerationResult:
        """Reference to Video: a new scene with the character in these photos (up to 9), no starting photo."""
        quality = self.capabilities.quality(options.quality)
        assert quality is not None  # validated by the API route
        steps, turbo = REFERENCE_QUALITIES[quality.id]
        width, height = canvas_size(*ASPECTS[aspect])
        frames = frame_count(options.duration_seconds)
        # Best also reads the photos at full size (up to 2048 px), which keeps the face closest to them.
        ref_size = "max" if not turbo else "match"
        return self._run(
            reference_paths[:MAX_REFERENCES],
            prompt,
            (ROLE_REFERENCE, KEEP_REFERENCE),
            lambda names, seed, scene: build_reference_workflow(
                names, write_reference_prompt(scene, len(names)), width, height, frames, seed, steps, turbo, ref_size
            ),
            output_path,
            options,
            on_progress,
        )

    def _run(self, images, idea, roles, make_workflow, output_path, options, on_progress) -> GenerationResult:
        """
        Upload the pictures, have the prompt writer expand the idea, run the workflow
        make_workflow(uploaded names, seed, scene) builds, download the video.
        """
        target = self.gpu.target()  # raises a friendly error if the GPU isn't on and ready
        seed = options.seed if options.seed is not None else secrets.randbelow(MAX_SEED)
        started = time.monotonic()

        with self.gpu.in_use(), httpx.Client(
            base_url=target.url,
            headers={"Authorization": f"Bearer {target.password}"},
            timeout=120,
            transport=self.transport,
        ) as http:
            names = [self._upload(http, path) for path in images]
            if on_progress:
                on_progress(1)
            scene = self._write_scene(http, names[0], idea, options.duration_seconds, roles, seed) or idea
            workflow = make_workflow(names, seed, scene)
            node = workflow["7"]["inputs"]
            width, height, frames = node["width"], node["height"], node["length"]
            steps = workflow["10"]["inputs"]["steps"]
            response = self._send(http, "POST", "/prompt", json={"prompt": workflow, "client_id": "zuri"})
            if response.status_code == 400:
                log.warning("ComfyUI refused the workflow: %s", response.text[:2000])
                raise ProviderError("The GPU refused this job (the H3 setup may be incomplete). Try Stop and Start.")
            prompt_id = response.json()["prompt_id"]
            log.info("H3 job %s: %dx%d, %d frames, %d steps, seed %d", prompt_id, width, height, frames, steps, seed)

            refs = len(images) - 1  # reference pictures ride along every step
            expected = 40 + WRITER_SECONDS + steps * SECONDS_PER_STEP * (frames / 124) ** 1.3 * (width * height / 983_040) * (1 + 0.3 * refs)
            video = self._wait(http, prompt_id, started, expected, on_progress)
            self._download(http, video, output_path)

        elapsed = time.monotonic() - started
        per_hour = self.gpu.status().get("cost_per_hour") or 0
        return GenerationResult(seed=seed, cost_usd=round(elapsed / 3600 * per_hour, 4))

    def _write_scene(self, http: httpx.Client, image_name: str, idea: str, seconds: float, roles, seed: int) -> str | None:
        """The prompt writer's detailed version of the idea, or None to use the idea as it is."""
        if not needs_writing(idea):
            return None
        role, keep = roles
        instruction = WRITER_INSTRUCTION.format(role=role, keep=keep, seconds=round(seconds), idea=idea.strip())
        try:
            response = self._send(
                http, "POST", "/prompt", json={"prompt": build_writer_workflow(image_name, instruction, seed), "client_id": "zuri"}
            )
            if not response.is_success:
                log.warning("ComfyUI refused the prompt writer: %s", response.text[:1000])
                return None
            prompt_id = response.json()["prompt_id"]
            deadline = time.monotonic() + 5 * 60
            while time.monotonic() < deadline:
                response = self._send(http, "GET", f"/history/{prompt_id}")
                entry = response.json().get(prompt_id) if response.is_success else None
                if entry:
                    if (entry.get("status") or {}).get("status_str") == "error":
                        _failure(entry["status"])  # logs why
                        return None
                    return clean_scene(_find_text(entry.get("outputs") or {}))
                time.sleep(min(self.poll_interval, 2.0))
        except (httpx.HTTPError, ProviderError, KeyError, ValueError) as exc:
            log.warning("The prompt writer failed, using the prompt as written: %s", exc)
        return None

    def _upload(self, http: httpx.Client, image_path: Path) -> str:
        name = f"zuri_{uuid.uuid4().hex[:12]}{image_path.suffix.lower()}"
        with image_path.open("rb") as file:
            files = {"image": (name, file.read(), "application/octet-stream")}
        response = self._send(http, "POST", "/upload/image", files=files, data={"overwrite": "true"})
        if not response.is_success:
            raise ProviderError("Couldn't send the photo to the GPU. Please try again.")
        return response.json()["name"]

    def _wait(
        self, http: httpx.Client, prompt_id: str, started: float, expected: float, on_progress: ProgressCallback | None
    ) -> dict:
        deadline = started + self.timeout_seconds
        while time.monotonic() < deadline:
            response = self._send(http, "GET", f"/history/{prompt_id}")
            entry = response.json().get(prompt_id) if response.is_success else None
            if entry:
                status = entry.get("status") or {}
                if status.get("status_str") == "error" or not status.get("completed", True):
                    raise _failure(status)
                video = _find_video(entry.get("outputs") or {})
                if video is None:
                    raise ProviderError("The GPU finished but didn't save a video. Please try again.")
                return video
            if on_progress:
                # ComfyUI only reports exact progress over a websocket, so estimate it from the time.
                on_progress(min(95, int((time.monotonic() - started) / expected * 100)))
            time.sleep(self.poll_interval)
        raise ProviderError("The GPU took too long to make this video. Please try again.")

    def _download(self, http: httpx.Client, video: dict, output_path: Path) -> None:
        params = {"filename": video["filename"], "subfolder": video.get("subfolder", ""), "type": video.get("type", "output")}
        try:
            with http.stream("GET", "/view", params=params) as response:
                if response.status_code != 200:
                    raise ProviderError("The video was made but couldn't be downloaded. Please try again.")
                with output_path.open("wb") as out:
                    for chunk in response.iter_bytes():
                        out.write(chunk)
        except httpx.HTTPError as exc:
            log.warning("Downloading the H3 video failed: %s", exc)
            raise ProviderError("The video was made but couldn't be downloaded. Please try again.") from exc

    def _send(self, http: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
        """One request, retried a few times while Runpod's proxy says the pod is busy."""
        for attempt in range(6):
            try:
                response = http.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                log.info("ComfyUI %s %s failed (%s), retrying", method, path, exc)
            else:
                if response.status_code == 401:
                    raise ProviderError("The GPU refused Zuri's password. Press Stop, then Start the GPU again.")
                if response.status_code not in TRANSIENT:
                    return response
                log.info("ComfyUI %s %s answered %s, retrying", method, path, response.status_code)
            time.sleep(min(5.0, self.poll_interval * (attempt + 1)))
        raise ProviderError("Couldn't reach the GPU. Check that it's on, then try again.")


def canvas_size(width: int, height: int) -> tuple[int, int]:
    """The video size for a photo: same shape, 768 px short edge, capped at 768x1344 pixels, multiples of 32."""
    ratio = width / height
    if ratio >= 1:
        w, h = BASE_SHORT_EDGE * ratio, float(BASE_SHORT_EDGE)
    else:
        w, h = float(BASE_SHORT_EDGE), BASE_SHORT_EDGE / ratio
    if w * h > MAX_PIXELS:
        scale = (MAX_PIXELS / (w * h)) ** 0.5
        w, h = w * scale, h * scale
    snap = lambda n: max(CANVAS_MULTIPLE, round(n / CANVAS_MULTIPLE) * CANVAS_MULTIPLE)  # noqa: E731
    return snap(w), snap(h)


def frame_count(seconds: float) -> int:
    """H3 makes 17k+5 frames at 24 fps: 124 = 5.2 s, 243 = 10.1 s, 362 = 15.1 s."""
    frames = max(5, round(seconds * FPS))
    while frames % 17 != 5:
        frames += 1
    return frames


def write_prompt(text: str) -> str:
    """
    Wrap plain words in H3's structured prompt format (MiniMax's video prompt guide).
    A prompt that's already structured is sent as it is. Optional lines starting
    with "Sound:" or "Music:" fill those fields; otherwise H3 picks fitting sound.
    """
    text = text.strip()
    if text.startswith("For the target video"):
        return text
    sound, music, scene = "", "", []
    for line in text.splitlines():
        lowered = line.strip().lower()
        if lowered.startswith(("sound:", "audio:")):
            sound = line.split(":", 1)[1].strip()
        elif lowered.startswith("music:"):
            music = line.split(":", 1)[1].strip()
        elif line.strip():
            scene.append(line.strip())
    description = " ".join(scene) or "The scene in <Picture 1> comes to life with natural motion."
    return (
        "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
        f"integrated_multimodal_description: [Shot 1] {description}\n\n"
        f"overall_soundscape: {sound or 'Natural ambient sound that matches the scene.'}\n\n"
        f"non_diegetic_music: {music or 'N/A'}"
    )


def write_reference_prompt(text: str, count: int) -> str:
    """
    Reference to Video prompts are plain sentences that point at the pictures as <Picture 1>,
    <Picture 2>... (like ComfyUI's official H3 reference template). Zuri adds that line.
    """
    text = text.strip()
    if "<Picture" in text:
        return text
    tags = [f"<Picture {i}>" for i in range(1, count + 1)]
    if count == 1:
        lead = f"Use {tags[0]} as the reference for the character."
    else:
        lead = f"Use {', '.join(tags[:-1])} and {tags[-1]} as references: they all show the same character."
    lines, sound, music = [], "", ""
    for line in text.splitlines():
        lowered = line.strip().lower()
        if lowered.startswith(("sound:", "audio:")):
            sound = line.split(":", 1)[1].strip()
        elif lowered.startswith("music:"):
            music = line.split(":", 1)[1].strip()
        elif line.strip():
            lines.append(line.strip())
    parts = [lead, " ".join(lines) or "The character moves naturally."]
    if sound:
        parts.append(f"Sound: {sound}")
    if music:
        parts.append(f"Music: {music}")
    return "\n".join(parts)


def needs_writing(idea: str) -> bool:
    """Short, plain ideas get the prompt writer; prompts already written for H3 are used as they are."""
    text = idea.strip()
    if not text or len(text) >= LONG_PROMPT:
        return False
    return not any(mark in text for mark in ("For the target video", "<Picture", "[0s"))


def clean_scene(text: str | None) -> str | None:
    """The writer's answer without stray formatting, or None if it declined or wrote too little."""
    if not text:
        return None
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    text = text.replace("**", "").replace("```", "").strip()
    for label in ("Scene:", "SCENE:", "Prompt:"):
        if text.startswith(label):
            text = text[len(label):].strip()
    if len(text) < 80 or text.lower().startswith(REFUSALS):
        return None
    return text


def build_writer_workflow(image_name: str, instruction: str, seed: int) -> dict:
    """Qwen3.5-9B looks at the picture and writes the detailed prompt (ComfyUI's Generate Text node)."""
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": PROMPT_WRITER, "type": "stable_diffusion", "device": "default"}},
        "3": {
            "class_type": "TextGenerateV2",
            "inputs": {
                "clip": ["2", 0],
                "prompt": instruction,
                "images.image1": ["1", 0],
                "max_length": 900,
                "sampling_mode": "on",
                "sampling_mode.temperature": 0.6,
                "sampling_mode.top_k": 64,
                "sampling_mode.top_p": 0.95,
                "sampling_mode.min_p": 0.05,
                "sampling_mode.repetition_penalty": 1.05,
                "sampling_mode.presence_penalty": 0.0,
                "sampling_mode.seed": seed,
                "thinking": False,
                "use_default_template": True,
                "mtp": "auto",
            },
        },
        "4": {"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
    }


def add_realism(workflow: dict, prompt_node: str = "7") -> None:
    """Put fal's realism LoRA between the model (after any turbo LoRA) and the sampler, and add its trigger word."""
    feeding = workflow["10"]["inputs"]["model"]
    workflow["20"] = {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {"model": feeding, "lora_name": REALISM_LORA, "strength_model": REALISM_STRENGTH},
    }
    workflow["10"]["inputs"]["model"] = ["20", 0]
    workflow["11"]["inputs"]["model"] = ["20", 0]
    node = workflow[prompt_node]["inputs"]
    node["prompt"] = f"{REALISM_TRIGGER}. {node['prompt']}"


def build_reference_workflow(
    image_names: list[str],
    prompt: str,
    width: int,
    height: int,
    frames: int,
    seed: int,
    steps: int,
    turbo: bool,
    ref_size: str = "match",
) -> dict:
    workflow = json.loads(REFERENCE_WORKFLOW_PATH.read_text(encoding="utf-8"))
    node = workflow["7"]["inputs"]
    node.update(prompt=prompt, width=width, height=height, length=frames, ref_image_size=ref_size)
    for i, name in enumerate(image_names):
        load_id = str(100 + i)
        workflow[load_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
        node[f"ref_images.ref_image_{i}"] = [load_id, 0]  # the node's "Autogrow" inputs, as the web page sends them
    workflow["8"]["inputs"]["noise_seed"] = seed
    workflow["10"]["inputs"]["steps"] = steps
    if not turbo:
        workflow["10"]["inputs"]["model"] = ["2", 0]
        workflow["11"]["inputs"]["model"] = ["2", 0]
        del workflow["6"]
    add_realism(workflow)
    return workflow


def build_workflow(
    image_name: str, prompt: str, width: int, height: int, frames: int, seed: int, steps: int, turbo: bool
) -> dict:
    workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
    workflow["1"]["inputs"]["image"] = image_name
    workflow["7"]["inputs"].update(prompt=prompt, width=width, height=height, length=frames)
    workflow["8"]["inputs"]["noise_seed"] = seed
    workflow["10"]["inputs"]["steps"] = steps
    if not turbo:  # full quality: sample with the plain model and drop the LoRA
        workflow["10"]["inputs"]["model"] = ["2", 0]
        workflow["11"]["inputs"]["model"] = ["2", 0]
        del workflow["6"]
    add_realism(workflow)
    return workflow


def _find_video(outputs: dict) -> dict | None:
    for node in outputs.values():
        for key in ("images", "videos", "gifs"):
            for item in node.get(key) or []:
                if str(item.get("filename", "")).endswith(".mp4"):
                    return item
    return None


def _find_text(outputs: dict) -> str | None:
    """PreviewAny's text output: {"text": ["..."]}."""
    for node in outputs.values():
        for item in node.get("text") or []:
            if isinstance(item, str):
                return item
    return None


def _failure(status: dict) -> ProviderError:
    for kind, data in status.get("messages") or []:
        if kind == "execution_error":
            message = str(data.get("exception_message") or "")
            log.warning("H3 job failed in %s: %s", data.get("node_type"), message[:1000])
            if "out of memory" in message.lower():
                return ProviderError("The GPU ran out of memory. Try a shorter clip or Quick quality.")
            return ProviderError(f"The GPU couldn't make this video: {message[:200]}")
    return ProviderError("The GPU couldn't make this video. Please try again.")
