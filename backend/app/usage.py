"""
What's left to spend: the free Hugging Face GPU quota, and xAI spending and credit.

GET /api/usage calls these after every generation so the UI can show, for the
selected model, how much quota or money is left. Each check is optional: if a
service can't be reached, that line simply says so instead of breaking the page.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from huggingface_hub import get_zero_gpu_quota

from . import db

log = logging.getLogger(__name__)

XAI_MANAGEMENT_URL = "https://management-api.x.ai/v1"


@dataclass(frozen=True)
class GpuQuota:
    remaining_seconds: float
    total_seconds: float
    resets_at: datetime | None  # None until the quota is first used


@dataclass(frozen=True)
class Spending:
    today_usd: float
    month_usd: float


def hf_gpu_quota(token: str | None) -> GpuQuota:
    """The free ZeroGPU time left on the Hugging Face account that owns HF_TOKEN."""
    quota = get_zero_gpu_quota(token=token)
    return GpuQuota(remaining_seconds=quota.remaining, total_seconds=quota.base, resets_at=quota.resets_at)


def xai_credit_usd(
    management_key: str, team_id: str, transport: httpx.BaseTransport | None = None  # lets tests fake the API
) -> float:
    """
    Prepaid credit left on the xAI team, in dollars.

    Needs a management key (not the normal API key). xAI reports the balance in
    cents from its own point of view: purchases are negative and spending is
    positive, so a total of -1000 means $10 of credit left.
    """
    with httpx.Client(transport=transport, timeout=10) as client:
        response = client.get(
            f"{XAI_MANAGEMENT_URL}/billing/teams/{team_id}/prepaid/balance",
            headers={"Authorization": f"Bearer {management_key}"},
        )
    response.raise_for_status()
    total_cents = int(response.json()["total"]["val"])
    return -total_cents / 100


def spending(provider: str, now: datetime | None = None) -> Spending:
    """What finished jobs with this provider cost today and this month (local time), from the job history."""
    now = (now or datetime.now()).astimezone()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)
    # Jobs store created_at in UTC ISO format, so compare against UTC strings in the same format.
    since_day = day_start.astimezone(timezone.utc).isoformat()
    since_month = month_start.astimezone(timezone.utc).isoformat()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN created_at >= ? THEN cost_usd END), 0) AS today, "
            "COALESCE(SUM(cost_usd), 0) AS month "
            "FROM jobs WHERE provider = ? AND status = 'done' AND created_at >= ?",
            (since_day, provider, since_month),
        ).fetchone()
    return Spending(today_usd=round(row["today"], 4), month_usd=round(row["month"], 4))
