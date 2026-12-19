"""
Your own rented GPU: a Runpod pod running ComfyUI with MiniMax H3.

You press Start in the app and this module does the rest:
  1. rents the GPU on Runpod (REST API v2) with the official ComfyUI template,
  2. downloads the H3 model files into ComfyUI (about 106 GB, a few minutes),
  3. reports "ready" so the h3 provider can send jobs to it,
  4. deletes the pod when you press Stop, after GPU_IDLE_MINUTES with nothing
     to do, or after GPU_MAX_HOURS in total. Deleting (not stopping) matters:
     a stopped pod still bills for its disk.

The pod is billed by the hour from the moment it's created, so the pod id is
saved to DATA_DIR/gpu.json: if the backend restarts, it finds the pod again
instead of forgetting it and leaving it running. The pod is also created with
a `stopAt` time as a last safety net for when the backend is switched off.

Runpod docs: https://docs.runpod.io/api-reference  (OpenAPI: https://api.runpod.io/v2/openapi.json)
"""

import json
import logging
import secrets
import string
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from .providers.base import ProviderError

log = logging.getLogger(__name__)

API_BASE = "https://api.runpod.io/v2"
TEMPLATE_ID = "g6myiqh683"  # Runpod's official "ComfyUI" template (ComfyUI 0.48, CUDA 13.2)
COMFY_PORT = 8188  # the template's password-protected proxy in front of ComfyUI
DISK_GB = 30  # container disk (wiped when the pod goes)
VOLUME_GB = 180  # /workspace: ComfyUI itself (~15 GB) plus the model files (~130 GB), with room to spare
SETUP_TIMEOUT_SECONDS = 40 * 60  # give up (and delete the pod) if it isn't ready by then
# After setup, wait this long for the first video before turning off: you may have started it
# and walked away. After the first video, the normal idle time (GPU_IDLE_MINUTES) applies.
FIRST_USE_SECONDS = 45 * 60

# The H3 files from https://huggingface.co/Comfy-Org/MiniMax-H3 that workflows/h3_i2v_api.json uses.
# What the pod downloads, by Hugging Face repo: repo -> (folder under /workspace/h3, {file: size in bytes}).
# Paths inside a repo keep their folders (diffusion_models/, loras/...), which match ComfyUI's models folders.
MODEL_REPOS = {
    "Comfy-Org/MiniMax-H3": (
        "",
        {
            "diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors": 40_225_724_176,
            "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": 15_687_142_551,
            "vae/minimax_h3_video_vae_fp16.safetensors": 5_207_808_496,  # the official blueprint uses fp16
            "vae/minimax_h3_audio_vae_fp32.safetensors": 605_254_808,
            "loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors": 1_956_193_000,
            # Reference to Video (workflows/h3_r2v_api.json): a second H3 model and its turbo LoRA.
            "diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors": 40_225_724_176,
            "loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors": 1_956_193_000,
        },
    ),
    # The prompt writer: Qwen3.5-9B reads the photo and turns a short idea into a detailed H3 prompt
    # (ComfyUI's own Generate Text node, as in its official llm_qwen3_5_text_gen template).
    "Comfy-Org/Qwen3.5": ("", {"text_encoders/qwen3.5_9b_w4a8_gptq.safetensors": 7_343_591_088}),
    # fal's realism LoRA for people: skin, faces, gestures. Works for image and reference to video.
    "fal/MiniMax-H3-Realism-People-LoRA": ("loras", {"h3-realism-people-t2v-i2v-r2v.safetensors": 131_229_656}),
    # Replace character (gpu_replace.py): akatz-ai's Character Swap LoRA, and the 8-step turbo
    # LoRA (768p) its author tested it with. It runs on the reference model above.
    "akatz-ai/MiniMax-H3-Character-Swap-LoRA": ("loras", {"h3_character_swap_v1.5.safetensors": 155_110_792}),
    "lightx2v/Minimax-h3-Turbo": ("loras", {"minimax_h3_fl2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors": 1_956_193_000}),
    # The upscaler (gpu_upscale.py): SeedVR2 7B "sharp" at full precision, and its VAE.
    "Comfy-Org/SeedVR2": (
        "",
        {
            "diffusion_models/seedvr2_7b_sharp_fp16.safetensors": 16_480_583_960,
            "vae/seedvr2_ema_vae_fp16.safetensors": 501_324_814,
        },
    ),
}
DOWNLOAD_BYTES = sum(size for _, files in MODEL_REPOS.values() for size in files.values())


def _download_commands() -> str:
    lines = []
    for repo, (folder, files) in MODEL_REPOS.items():
        local = "/workspace/h3/" + folder if folder else "/workspace/h3"
        lines.append(
            "ok=0\n"
            "for attempt in 1 2 3 4; do\n"
            f"  hf download {repo} {' '.join(files)} --local-dir {local} && {{ ok=1; break; }}\n"
            "  sleep 10  # downloads sometimes drop; a retry carries on where it stopped\n"
            "done\n"
            "[ $ok = 1 ] || fail download\n"
        )
    return "".join(lines)


# Runs once on the pod, in the background. It writes how far it got to /workspace/zuri-state.
# ComfyUI installs itself into /workspace/runpod-slim on first boot, at the same time as the
# download, so the files go to /workspace/h3 first and move in once the models folder exists.
SETUP_SCRIPT = """set -u
S=/workspace/zuri-state
M=/workspace/runpod-slim/ComfyUI/models
fail() { echo "failed $1" > $S; exit 1; }
echo downloading > $S
mkdir -p /workspace/h3
%(downloads)secho installing > $S
i=0
until [ -d $M/diffusion_models ] && [ -d $M/loras ]; do i=$((i+1)); [ $i -gt 360 ] && fail comfyui; sleep 5; done
for d in diffusion_models text_encoders vae loras; do mkdir -p $M/$d; mv /workspace/h3/$d/*.safetensors $M/$d/ || fail move; done
echo ready > $S
""" % {"downloads": _download_commands()}

# One command that starts the setup the first time and reports progress every time, as one line:
# "setup state|bytes downloaded so far|ComfyUI's HTTP status", e.g. "downloading|31000000000|000".
CHECK_COMMAND = (
    "S=/workspace/zuri-state; "
    "if [ ! -f $S ]; then echo started > $S; cat > /workspace/zuri-setup.sh <<'ZURI_EOF'\n"
    + SETUP_SCRIPT
    + "ZURI_EOF\n"
    "nohup sh /workspace/zuri-setup.sh > /workspace/zuri-setup.log 2>&1 & fi; "
    "printf '%s|%s|%s\\n' \"$(cat $S)\" \"$(du -sb /workspace/h3 2>/dev/null | cut -f1)\" "
    "\"$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18188/system_stats)\""
)

GpuState = Literal["off", "starting", "setting_up", "ready", "stopping", "error"]


class RunpodError(Exception):
    """A Runpod API call failed. `str(error)` is safe to show users."""


class PodBusy(RunpodError):
    """The pod's container isn't up yet (exec answered 409 or 503): try again shortly."""


class RunpodApi:
    """The few Runpod REST calls Zuri needs."""

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(
            base_url=API_BASE,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60,
            transport=transport,
        )

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            log.warning("Runpod request %s %s failed: %s", method, path, exc)
            raise RunpodError("Couldn't reach Runpod. Check your internet connection.") from exc
        if response.status_code in (401, 403):
            raise RunpodError("Runpod rejected the API key. Check RUNPOD_API_KEY in your .env file.")
        return response

    def create_pod(self, body: dict) -> dict:
        response = self._send("POST", "/pods", json=body, headers={"Idempotency-Key": uuid.uuid4().hex})
        if response.is_success:
            return response.json()
        detail = _error_detail(response)
        log.warning("Runpod refused the pod (%s): %s", response.status_code, detail)
        lowered = detail.lower()
        if "balance" in lowered or "funds" in lowered or response.status_code == 402:
            raise RunpodError("Your Runpod balance is too low to rent the GPU. Add credit at runpod.io.")
        if "available" in lowered or "capacity" in lowered or "stock" in lowered or response.status_code == 409:
            raise RunpodError("No free GPU of this type in the allowed regions right now. Try again in a few minutes.")
        raise RunpodError(f"Runpod couldn't rent the GPU: {detail}")

    def get_pod(self, pod_id: str) -> dict | None:
        """The pod, or None if it no longer exists."""
        response = self._send("GET", f"/pods/{pod_id}")
        if response.status_code == 404:
            return None
        if not response.is_success:
            raise RunpodError(f"Runpod couldn't look up the GPU ({response.status_code}).")
        return response.json()

    def delete_pod(self, pod_id: str) -> None:
        response = self._send("DELETE", f"/pods/{pod_id}")
        if response.status_code not in (200, 204, 404):
            raise RunpodError(f"Runpod couldn't delete the GPU ({response.status_code}). Delete it at runpod.io.")

    def exec(self, pod_id: str, command: str, timeout_seconds: int = 20) -> dict:
        body = {"command": ["sh", "-c", command], "timeoutSeconds": timeout_seconds}
        response = self._send("POST", f"/pods/{pod_id}/exec", json=body)
        if response.status_code in (409, 502, 503, 504):
            raise PodBusy("The GPU is still booting.")
        if not response.is_success:
            raise RunpodError(f"Runpod couldn't run the setup on the GPU ({response.status_code}).")
        return response.json()

    def balance(self) -> float:
        response = self._send("GET", "/billing/balance")
        if not response.is_success:
            raise RunpodError("Couldn't read the Runpod balance.")
        return float(response.json()["balanceAmount"])


@dataclass(frozen=True)
class ComfyTarget:
    """Where to send ComfyUI requests, and the password its proxy wants."""

    url: str
    password: str


class GpuManager:
    def __init__(
        self,
        api: RunpodApi,
        state_path: Path,
        gpu_type: str,
        data_centers: list[str],
        idle_minutes: float,
        max_hours: float,
        hf_token: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.api = api
        self.state_path = state_path
        self.gpu_type = gpu_type
        self.data_centers = data_centers
        self.idle_seconds = idle_minutes * 60
        self.max_seconds = max_hours * 3600
        self.hf_token = hf_token  # downloads without one get throttled by Hugging Face
        self.clock = clock
        self._lock = threading.RLock()
        self._busy = 0  # jobs using the GPU right now; it's never deleted for being idle while > 0
        self._state: dict | None = self._load()
        self._phase: GpuState = "starting" if self._state else "off"
        self._message = "Checking the GPU…" if self._state else "The GPU is off."
        self._progress: int | None = None
        self._balance: float | None = None
        self._balance_at = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ----- persistence -------------------------------------------------------

    def _load(self) -> dict | None:
        try:
            return json.loads(self.state_path.read_text())
        except (FileNotFoundError, ValueError):
            return None

    def _save(self) -> None:
        if self._state is None:
            self.state_path.unlink(missing_ok=True)
        else:
            self.state_path.write_text(json.dumps(self._state))

    # ----- what the app calls ------------------------------------------------

    def status(self) -> dict:
        with self._lock:
            st = self._state
            now = self.clock()
            cost_per_hour = st.get("cost_per_hour") if st else None
            running_seconds = now - st["created_at"] if st else 0
            auto_stop_at = None
            if st and self._phase == "ready":
                idle_end = st["last_used"] + self._idle_limit(st)
                hard_end = st["created_at"] + self.max_seconds
                auto_stop_at = _iso(min(idle_end, hard_end))
            return {
                "state": self._phase,
                "message": self._message,
                "progress": self._progress,
                "started_at": _iso(st["created_at"]) if st else None,
                "cost_per_hour": cost_per_hour,
                "cost_so_far_usd": round(running_seconds / 3600 * cost_per_hour, 2) if cost_per_hour else None,
                "balance_usd": self._balance,
                "auto_stop_at": auto_stop_at,
                "idle_minutes": round(self.idle_seconds / 60),
                "busy": self._busy > 0,
            }

    def start(self) -> dict:
        with self._lock:
            if self._state:
                return self.status()
            self._refresh_balance(force=True)
            if self._balance is not None and self._balance < 1:
                raise RunpodError(f"Your Runpod balance is ${self._balance:.2f}. Add credit at runpod.io first.")

            password = _password()
            stop_at = datetime.now(UTC) + timedelta(seconds=self.max_seconds + 15 * 60)
            body = {
                "name": "zuri-h3",
                "templateId": TEMPLATE_ID,
                "cloud": "SECURE",
                "gpu": {"id": self.gpu_type, "count": 1, "minCudaVersion": "13.0"},
                "dataCenterIds": self.data_centers,
                "disk": DISK_GB,
                "mounts": {"persistent": {"size": VOLUME_GB, "path": "/workspace"}},
                # Only ComfyUI is reachable from outside, and only with the password.
                "ports": [f"{COMFY_PORT}/http"],
                "env": {
                    "COMFYUI_PASSWORD": password,
                    "FILEBROWSER_PASSWORD": _password(),
                    **({"HF_TOKEN": self.hf_token} if self.hf_token else {}),
                },
                "stopAt": stop_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            pod = self.api.create_pod(body)
            now = self.clock()
            self._state = {
                "pod_id": pod["id"],
                "password": password,
                "created_at": now,
                "last_used": now,
                "ready": False,
                "cost_per_hour": pod.get("cost"),
                "data_center": pod.get("dataCenterId"),
            }
            self._save()
            self._set("starting", "Renting the GPU…", None)
            log.info("Rented GPU pod %s (%s, $%s/hr)", pod["id"], pod.get("dataCenterId"), pod.get("cost"))
            return self.status()

    def stop(self, reason: str = "The GPU is off.") -> dict:
        with self._lock:
            st = self._state
            if not st:
                return self.status()
            self._set("stopping", "Turning the GPU off…", None)
            try:
                self.api.delete_pod(st["pod_id"])
            except RunpodError as exc:
                self._set("error", str(exc), None)
                raise
            self._forget(reason)
            log.info("Deleted GPU pod %s", st["pod_id"])
            return self.status()

    def target(self) -> ComfyTarget:
        """The ready GPU's ComfyUI, or a friendly ProviderError if it isn't ready."""
        with self._lock:
            st = self._state
            if not st:
                raise ProviderError("The GPU is off. Press Start GPU, wait until it says Ready, then try again.")
            if not st.get("ready"):
                raise ProviderError("The GPU is still getting ready. Wait until it says Ready, then try again.")
            return ComfyTarget(f"https://{st['pod_id']}-{COMFY_PORT}.proxy.runpod.net", st["password"])

    @contextmanager
    def in_use(self) -> Iterator[None]:
        """Wrap a job in this so the GPU isn't deleted for being idle while it runs."""
        with self._lock:
            self._busy += 1
        try:
            yield
        finally:
            with self._lock:
                self._busy -= 1
                if self._state:
                    self._state["last_used"] = self.clock()
                    self._state["used"] = True
                    self._save()

    # ----- the watchdog ------------------------------------------------------

    def start_watchdog(self) -> None:
        self._thread = threading.Thread(target=self._watch, name="gpu-watchdog", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()

    def _watch(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # keep watching whatever happens: this thread is what saves money
                log.exception("GPU check failed")
            with self._lock:
                fast = self._phase in ("starting", "setting_up")
            self._stop.wait(10 if fast else 30)

    def tick(self) -> None:
        """Look at the pod once: move setup along, and delete it when it's idle or over time."""
        with self._lock:
            self._refresh_balance()
            st = self._state
            if not st:
                return
            try:
                pod = self.api.get_pod(st["pod_id"])
            except RunpodError as exc:
                self._message = str(exc)
                return

            if pod is None or pod.get("status") == "TERMINATED":
                self._forget("The GPU was deleted on Runpod.")
                return
            if pod.get("status") == "EXITED":  # stopped by stopAt or on the website: it still bills disk
                self.stop("The GPU had stopped, so Zuri deleted it.")
                return
            if pod.get("cost") is not None:
                st["cost_per_hour"] = pod["cost"]

            now = self.clock()
            if not st.get("ready"):
                if now - st["created_at"] > SETUP_TIMEOUT_SECONDS:
                    self.stop("The GPU took too long to set up, so Zuri deleted it. Try Start again.")
                    self._set("error", self._message, None)
                    return
                if pod.get("status") != "RUNNING":
                    self._set("starting", "Renting the GPU…", None)
                    return
                self._check_setup(st)
                return

            if self._phase != "ready":  # e.g. just after a backend restart found the pod again
                self._set("ready", "Ready", None)
            if self._busy == 0:
                if now - st["created_at"] > self.max_seconds:
                    self.stop(f"Turned off after {self.max_seconds / 3600:g} hours, the time limit.")
                elif now - st["last_used"] > self._idle_limit(st):
                    self.stop(f"Turned off after {self._idle_limit(st) / 60:g} minutes with nothing to do.")

    def _check_setup(self, st: dict) -> None:
        try:
            result = self.api.exec(st["pod_id"], CHECK_COMMAND)
        except PodBusy:
            self._set("starting", "The GPU is booting…", None)
            return
        except RunpodError as exc:
            self._message = str(exc)
            return

        fields = (result.get("stdout") or "").strip().split("|") + ["", "", ""]
        state, downloaded, http = (field.strip() for field in fields[:3])
        if state.startswith("failed"):
            log.warning("GPU setup failed (%s); log: /workspace/zuri-setup.log", state)
            self.stop("Setting up the GPU failed, so Zuri deleted it. Try Start again.")
            self._set("error", self._message, None)
        elif state == "ready" and http == "200":
            st["ready"] = True
            st["last_used"] = self.clock()
            self._save()
            self._set("ready", "Ready", None)
        elif state == "ready" or state == "installing":
            self._set("setting_up", "Starting ComfyUI…", 100)
        else:
            done = int(downloaded) if downloaded.isdigit() else 0
            percent = min(99, round(done / DOWNLOAD_BYTES * 100))
            self._set("setting_up", "Downloading the H3 model…", percent)

    # ----- helpers -----------------------------------------------------------

    def _idle_limit(self, st: dict) -> float:
        """How long it may sit idle: longer before the first video, so starting it and walking away is fine."""
        return self.idle_seconds if st.get("used") else max(self.idle_seconds, FIRST_USE_SECONDS)

    def _set(self, phase: GpuState, message: str, progress: int | None) -> None:
        self._phase, self._message, self._progress = phase, message, progress

    def _forget(self, message: str) -> None:
        self._state = None
        self._save()
        self._set("off", message, None)

    def _refresh_balance(self, force: bool = False) -> None:
        if not force and self.clock() - self._balance_at < 120:
            return
        self._balance_at = self.clock()
        try:
            self._balance = round(self.api.balance(), 2)
        except RunpodError as exc:
            log.info("Couldn't read the Runpod balance: %s", exc)


def _password(length: int = 24) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat()


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    if isinstance(body, dict):
        return str(body.get("detail") or body.get("title") or body.get("error") or body)[:300]
    return str(body)[:300]


def create_gpu_manager(settings) -> GpuManager | None:
    """The GPU manager, or None when RUNPOD_API_KEY isn't set (the h3 provider is then not offered)."""
    if not settings.runpod_api_key:
        return None
    return GpuManager(
        api=RunpodApi(settings.runpod_api_key),
        state_path=settings.data_dir / "gpu.json",
        gpu_type=settings.runpod_gpu,
        data_centers=settings.runpod_data_centers,
        idle_minutes=settings.gpu_idle_minutes,
        max_hours=settings.gpu_max_hours,
        hf_token=settings.hf_token,
    )


_manager: GpuManager | None = None


def get_gpu_manager(settings) -> GpuManager | None:
    """The one GPU manager for the app (created on first use), or None without RUNPOD_API_KEY."""
    global _manager
    if _manager is None:
        _manager = create_gpu_manager(settings)
    return _manager
