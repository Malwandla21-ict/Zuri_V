"""
Response shapes (Pydantic models). FastAPI uses them to validate output and to
document the API automatically on the /docs page.
"""

from typing import Any, Literal

from pydantic import BaseModel

JobStatus = Literal["queued", "running", "done", "failed"]


class JobOut(BaseModel):
    id: str
    status: JobStatus
    prompt: str
    provider: str
    duration_seconds: float
    seed: int | None = None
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


class Health(BaseModel):
    status: Literal["ok"]
    provider: str
