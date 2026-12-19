"""
Routes for your own rented GPU (see gpu.py): its status, Start and Stop.
Only offered when RUNPOD_API_KEY is set; otherwise they answer 404.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from .config import settings
from .gpu import GpuManager, RunpodError, get_gpu_manager

router = APIRouter(prefix="/api/gpu", tags=["gpu"])


class GpuOut(BaseModel):
    state: Literal["off", "starting", "setting_up", "ready", "stopping", "error"]
    message: str
    progress: int | None = None  # setup progress, 0-100
    started_at: str | None = None
    cost_per_hour: float | None = None
    cost_so_far_usd: float | None = None
    balance_usd: float | None = None  # Runpod credit left
    auto_stop_at: str | None = None  # when it turns itself off if nothing else happens
    idle_minutes: int
    busy: bool  # a video is being made right now


def _gpu() -> GpuManager:
    gpu = get_gpu_manager(settings)
    if gpu is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No GPU is set up. Add RUNPOD_API_KEY to the .env file.")
    return gpu


@router.get("", response_model=GpuOut)
def gpu_status() -> GpuOut:
    return GpuOut(**_gpu().status())


@router.post("/start", response_model=GpuOut)
def start_gpu() -> GpuOut:
    """Rent the GPU and set up H3 on it. Billed by the hour until it's stopped."""
    try:
        return GpuOut(**_gpu().start())
    except RunpodError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.post("/stop", response_model=GpuOut)
def stop_gpu() -> GpuOut:
    """Delete the GPU so it stops costing money."""
    try:
        return GpuOut(**_gpu().stop())
    except RunpodError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
