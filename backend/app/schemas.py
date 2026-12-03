"""
Response shapes (Pydantic models). FastAPI uses them to validate output and to
document the API automatically on the /docs page.
"""

from typing import Any, Literal

from pydantic import BaseModel

from .providers import Capabilities

JobStatus = Literal["queued", "running", "done", "failed"]


class JobOut(BaseModel):
    id: str
    status: JobStatus
    prompt: str
    provider: str
    duration_seconds: float
    seed: int | None = None
    quality: str | None = None
    progress: int | None = None
    cost_usd: float | None = None
    error_code: str | None = None
    error_message: str | None = None
    # Relative URLs, e.g. "/media/videos/abc.mp4". The frontend adds the API's base URL.
    image_url: str
    video_url: str | None = None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "JobOut":
        return cls(
            id=row["id"],
            status=row["status"],
            prompt=row["prompt"],
            provider=row["provider"],
            duration_seconds=row["duration_seconds"],
            seed=row["seed"],
            quality=row["quality"],
            progress=row["progress"],
            cost_usd=row["cost_usd"],
            error_code=row["error_code"],
            error_message=row["error_message"],
            image_url=f"/media/uploads/{row['image_filename']}",
            video_url=f"/media/videos/{row['video_filename']}" if row["video_filename"] else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class JobCreated(BaseModel):
    job_id: str
    status: JobStatus


class QualityOut(BaseModel):
    id: str
    label: str
    usd_per_second: float | None = None


class CapabilitiesOut(BaseModel):
    min_duration: float
    max_duration: float
    duration_step: float
    default_duration: float
    supports_seed: bool
    has_audio: bool
    cost_basis: Literal["free", "gpu_quota", "usd"]
    qualities: list[QualityOut]

    @classmethod
    def from_capabilities(cls, caps: Capabilities) -> "CapabilitiesOut":
        return cls(
            min_duration=caps.min_duration,
            max_duration=caps.max_duration,
            duration_step=caps.duration_step,
            default_duration=caps.default_duration,
            supports_seed=caps.supports_seed,
            has_audio=caps.has_audio,
            cost_basis=caps.cost_basis,
            qualities=[QualityOut(id=q.id, label=q.label, usd_per_second=q.usd_per_second) for q in caps.qualities],
        )


class Health(BaseModel):
    status: Literal["ok"]
    provider: str
    capabilities: CapabilitiesOut
