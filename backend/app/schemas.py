"""
Response shapes (Pydantic models). FastAPI uses them to validate output and to
document the API automatically on the /docs page.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from .providers import Capabilities, ImageEditor, ProviderEntry

JobStatus = Literal["queued", "running", "done", "failed"]
JobKind = Literal["video", "image"]
# upscale, smooth and extend are made from another job; replace (Replace character) from a scene video;
# reference (Reference to Video) from a character's photos.
JobAction = Literal["upscale", "smooth", "extend", "replace", "reference"]


class JobOut(BaseModel):
    id: str
    status: JobStatus
    kind: JobKind  # "image" = an image edit
    prompt: str
    title: str | None = None  # a name the user gave it in History
    starred: bool = False
    # Made from another job's result (null for a normal generation or edit).
    action: JobAction | None = None
    parent_id: str | None = None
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
    edited_image_url: str | None = None
    # Replace character only: the scene clip it started from, and swap | motion.
    scene_video_url: str | None = None
    replace_mode: Literal["swap", "motion"] | None = None
    # Reference to Video only: the character photos it used.
    reference_image_urls: list[str] = []
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "JobOut":
        return cls(
            id=row["id"],
            status=row["status"],
            kind=row["kind"],
            prompt=row["prompt"],
            title=row["title"],
            starred=bool(row["starred"]),
            action=row["action"],
            parent_id=row["parent_id"],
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
            edited_image_url=f"/media/edits/{row['edited_filename']}" if row["edited_filename"] else None,
            scene_video_url=f"/media/uploads/{row['scene_filename']}" if row["scene_filename"] else None,
            replace_mode=row["replace_mode"],
            reference_image_urls=[f"/media/uploads/{name}" for name in json.loads(row["ref_filenames"] or "[]")],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class JobUpdate(BaseModel):
    """PATCH /api/jobs/{id}: send only what changes. A blank title removes it."""

    title: str | None = Field(None, max_length=100)
    starred: bool | None = None


class DeleteJobs(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=200)


class DeletedJobs(BaseModel):
    deleted: list[str]
    skipped: list[str]  # still queued or running, or not found


class ExtendRequest(BaseModel):
    """POST /api/jobs/{id}/extend: what happens in the next clip."""

    prompt: str = Field(..., min_length=1, max_length=500)
    duration_seconds: float | None = None  # the new clip's length; empty = the model's default


class JobCreated(BaseModel):
    job_id: str
    status: JobStatus


class QualityOut(BaseModel):
    id: str
    label: str
    usd_per_second: float | None = None
    usd_per_image: float | None = None


def _qualities_out(qualities) -> list[QualityOut]:
    return [
        QualityOut(id=q.id, label=q.label, usd_per_second=q.usd_per_second, usd_per_image=q.usd_per_image)
        for q in qualities
    ]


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
            qualities=_qualities_out(caps.qualities),
        )


class ImageEditCapabilitiesOut(BaseModel):
    label: str  # the editing model's name, which can differ from the provider's video model
    cost_basis: Literal["free", "gpu_quota", "usd"]
    qualities: list[QualityOut]
    min_pixels: int  # smallest input image the service accepts (width x height)
    supports_seed: bool

    @classmethod
    def from_editor(cls, editor: ImageEditor) -> "ImageEditCapabilitiesOut":
        caps = editor.capabilities
        return cls(
            label=editor.label,
            cost_basis=caps.cost_basis,
            qualities=_qualities_out(caps.qualities),
            min_pixels=caps.min_pixels,
            supports_seed=caps.supports_seed,
        )


class GpuQuotaOut(BaseModel):
    remaining_seconds: float
    total_seconds: float
    resets_at: str | None = None  # ISO time; None until the quota is first used


class SpendingOut(BaseModel):
    today_usd: float
    month_usd: float


class ProviderUsageOut(BaseModel):
    id: str
    gpu_quota: GpuQuotaOut | None = None  # hf_space: free GPU time left today
    spending: SpendingOut | None = None  # paid providers: from the job history
    credit_usd: float | None = None  # xai: prepaid credit left (needs XAI_MANAGEMENT_KEY)
    note: str | None = None  # why something couldn't be checked


class UsageOut(BaseModel):
    providers: list[ProviderUsageOut]


class ProviderOut(BaseModel):
    id: str  # send this as `provider` when creating a job
    label: str
    capabilities: CapabilitiesOut
    # None when this provider can't edit images (it's then left out of Edit mode).
    image_edit: ImageEditCapabilitiesOut | None = None

    @classmethod
    def from_entry(cls, entry: ProviderEntry) -> "ProviderOut":
        return cls(
            id=entry.name,
            label=entry.video.label,
            capabilities=CapabilitiesOut.from_capabilities(entry.video.capabilities),
            image_edit=ImageEditCapabilitiesOut.from_editor(entry.editor) if entry.editor else None,
        )


class UpscalerOut(BaseModel):
    label: str
    cost_basis: Literal["free", "gpu_quota", "usd"]  # usd: your rented GPU, billed by the hour
    gpu_seconds: int | None  # GPU quota a run needs (you must have this much left)
    uses_gpu: bool = False  # runs on your rented GPU: it must be on, and any video can be uploaded
    max_video_seconds: float  # longer videos can't be upscaled
    video_short_side: int  # videos already this big (e.g. 720 = 720p) can't be upscaled
    image_size: str
    video_size: str


class ReplaceQualityOut(BaseModel):
    id: str
    label: str
    size: str  # for a landscape clip; portrait clips come out the same size turned upright


class ReplacerOut(BaseModel):
    """Replace character: what the service accepts and what a run costs."""

    label: str
    cost_basis: Literal["free", "gpu_quota", "usd"]  # usd: your rented GPU, billed by the hour
    uses_gpu: bool = False  # your rented GPU must be on
    min_seconds: int
    max_seconds: int
    default_seconds: int
    qualities: list[ReplaceQualityOut]
    # GPU quota one run needs, per quality id: item 0 is min_seconds long, item 1 a second longer...
    gpu_seconds: dict[str, list[int | None]] | None
    max_upload_mb: int  # the scene video; only the chosen seconds are kept


class ToolsOut(BaseModel):
    """Things you can do to a finished result, and Replace character."""

    upscale: UpscalerOut | None  # null when no upscaler is set up
    smooth: bool
    extend: bool
    max_extended_seconds: float  # an extended video can't grow past this
    replace: ReplacerOut | None = None  # null when Replace character isn't set up


class Health(BaseModel):
    status: Literal["ok"]
    provider: str  # the one selected by default (AI_PROVIDER)
    providers: list[ProviderOut]  # every provider on offer, the default first
    tools: ToolsOut
