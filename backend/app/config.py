"""
App settings, read once from environment variables.

Locally the values come from the repo-root .env file. On Hugging Face Spaces
they come from the Space's "Variables and secrets" settings instead. The code
doesn't care where they came from; it just reads os.environ.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

# Load .env if it exists. It never overrides variables that are already set,
# so real environment variables (e.g. Space secrets) always win.
load_dotenv(REPO_ROOT / ".env")


def _csv(value: str) -> list[str]:
    return [item.strip().rstrip("/") for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    ai_provider: str  # the provider selected by default
    providers: list[str]  # PROVIDERS: the ones to offer; empty = every one that's set up
    hf_token: str | None
    hf_space_id: str
    hf_edit_space_id: str
    xai_api_key: str | None
    xai_management_key: str | None  # optional: only to show the credit left
    xai_team_id: str | None
    upscaler: str  # UPSCALER: seedvr2 | mock | none; empty = SeedVR2 with an HF token, else the mock
    hf_upscale_space_id: str
    replacer: str  # REPLACER: wan_animate | mock | none; empty = Wan Animate with an HF token, else the mock
    hf_animate_space_id: str
    cors_origins: list[str]
    cors_origin_regex: str | None
    data_dir: Path
    mock_delay_seconds: float
    max_upload_mb: int
    max_video_upload_mb: int  # videos for Replace and Upscale (only the chosen seconds are kept)
    # Your own rented GPU (MiniMax H3 through ComfyUI on Runpod). Off without RUNPOD_API_KEY.
    runpod_api_key: str | None
    runpod_gpu: str  # Runpod's GPU type id
    runpod_data_centers: list[str]  # where pods may run (H3's licence excludes the US, EU, UK and South Korea)
    gpu_idle_minutes: float  # delete the GPU after this long with nothing to do
    gpu_max_hours: float  # ...and after this long in total, however busy

    @property
    def db_path(self) -> Path:
        return self.data_dir / "zuri.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def videos_dir(self) -> Path:
        return self.data_dir / "videos"

    @property
    def edits_dir(self) -> Path:
        return self.data_dir / "edits"

    @property
    def characters_dir(self) -> Path:
        return self.data_dir / "characters"


def load_settings() -> Settings:
    return Settings(
        ai_provider=os.getenv("AI_PROVIDER", "mock").strip().lower(),
        providers=[name.lower() for name in _csv(os.getenv("PROVIDERS", ""))],
        hf_token=os.getenv("HF_TOKEN") or None,
        hf_space_id=os.getenv("HF_SPACE_ID") or "zerogpu-aoti/wan2-2-fp8da-aoti-faster",
        hf_edit_space_id=os.getenv("HF_EDIT_SPACE_ID") or "LPX55/Qwen-Image-Edit-2511-Turbo-Lightning",
        xai_api_key=os.getenv("XAI_API_KEY") or None,
        xai_management_key=os.getenv("XAI_MANAGEMENT_KEY") or None,
        xai_team_id=os.getenv("XAI_TEAM_ID") or None,
        upscaler=os.getenv("UPSCALER", "").strip().lower(),
        hf_upscale_space_id=os.getenv("HF_UPSCALE_SPACE_ID") or "ByteDance-Seed/SeedVR2-3B",
        replacer=os.getenv("REPLACER", "").strip().lower(),
        hf_animate_space_id=os.getenv("HF_ANIMATE_SPACE_ID") or "alexnasa/Wan2.2-Animate-ZEROGPU",
        cors_origins=_csv(os.getenv("CORS_ORIGINS", "http://localhost:5173")),
        cors_origin_regex=os.getenv("CORS_ORIGIN_REGEX") or None,
        data_dir=Path(os.getenv("DATA_DIR") or BACKEND_DIR / "data"),
        mock_delay_seconds=float(os.getenv("MOCK_DELAY_SECONDS", "8")),
        max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "10")),
        max_video_upload_mb=int(os.getenv("MAX_VIDEO_UPLOAD_MB", "2048")),
        runpod_api_key=os.getenv("RUNPOD_API_KEY") or None,
        runpod_gpu=os.getenv("RUNPOD_GPU") or "NVIDIA RTX PRO 6000 Blackwell Server Edition",
        runpod_data_centers=_csv(os.getenv("RUNPOD_DATA_CENTERS", "EUR-IS-1,EUR-IS-2,CA-MTL-3,OC-AU-1")),
        gpu_idle_minutes=float(os.getenv("GPU_IDLE_MINUTES", "15")),
        gpu_max_hours=float(os.getenv("GPU_MAX_HOURS", "3")),
    )


settings = load_settings()
