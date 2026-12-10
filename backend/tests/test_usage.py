"""
Tests for GET /api/usage and the checks behind it. The Hugging Face and xAI
calls are faked: no network, no keys, nothing spent.
"""

import dataclasses
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app import db, main, usage
from app.providers import ProviderEntry
from app.providers.hf_space import HFSpaceProvider
from app.providers.xai import XAIProvider


@pytest.fixture
def paid_and_free(client):
    """Offer hf_space and xai next to mock, without real keys."""
    providers = client.app.state.providers
    client.app.state.providers = {
        **providers,
        "hf_space": ProviderEntry(HFSpaceProvider(space_id="someone/wan", token="hf_test"), None),
        "xai": ProviderEntry(XAIProvider(api_key="xai_test"), None),
    }
    yield client
    client.app.state.providers = providers


def by_id(response):
    return {p["id"]: p for p in response.json()["providers"]}


def test_mock_alone_has_nothing_to_track(client):
    response = client.get("/api/usage")
    assert response.status_code == 200
    assert response.json() == {"providers": []}


def test_usage_shows_the_free_gpu_quota(paid_and_free, monkeypatch):
    resets = datetime(2026, 12, 11, 10, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(usage, "hf_gpu_quota", lambda token: usage.GpuQuota(241.23, 300, resets))

    hf = by_id(paid_and_free.get("/api/usage"))["hf_space"]
    assert hf["gpu_quota"] == {"remaining_seconds": 241.2, "total_seconds": 300, "resets_at": "2026-12-11T10:30:00+00:00"}
    assert hf["note"] is None


def test_quota_check_failure_becomes_a_note(paid_and_free, monkeypatch):
    def broken(token):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(usage, "hf_gpu_quota", broken)
    hf = by_id(paid_and_free.get("/api/usage"))["hf_space"]
    assert hf["gpu_quota"] is None
    assert hf["note"] == "Couldn't check the free GPU quota right now."


def test_xai_shows_spending_and_no_credit_without_a_management_key(paid_and_free, monkeypatch):
    monkeypatch.setattr(usage, "hf_gpu_quota", lambda token: usage.GpuQuota(300, 300, None))
    xai = by_id(paid_and_free.get("/api/usage"))["xai"]
    assert xai["spending"] == {"today_usd": 0, "month_usd": 0}
    assert xai["credit_usd"] is None
    assert xai["note"] is None


def test_xai_credit_with_a_management_key(paid_and_free, monkeypatch):
    monkeypatch.setattr(usage, "hf_gpu_quota", lambda token: usage.GpuQuota(300, 300, None))
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, xai_management_key="mk", xai_team_id="team"))
    monkeypatch.setattr(usage, "xai_credit_usd", lambda key, team: 12.5)
    assert by_id(paid_and_free.get("/api/usage"))["xai"]["credit_usd"] == 12.5

    def broken(key, team):
        raise httpx.HTTPStatusError("401", request=None, response=None)

    monkeypatch.setattr(usage, "xai_credit_usd", broken)
    xai = by_id(paid_and_free.get("/api/usage"))["xai"]
    assert xai["credit_usd"] is None
    assert xai["note"] == "Couldn't check the xAI credit right now."
    assert xai["spending"] is not None  # spending still shows


def add_job(provider, cost, status="done", created_at=None):
    job_id = db.create_job(prompt="p", provider=provider, image_filename="x.png", duration_seconds=5)["id"]
    db.update_job(job_id, status=status, cost_usd=cost)
    if created_at:
        with db.connect() as conn:
            conn.execute("UPDATE jobs SET created_at = ? WHERE id = ?", (created_at.isoformat(), job_id))


def test_spending_adds_up_finished_jobs_by_day_and_month(client):  # client: sets up the database
    now = datetime.now(timezone.utc)
    add_job("paid_test", 0.10)
    add_job("paid_test", 0.30)
    add_job("paid_test", 0.40, status="failed")  # failed jobs cost nothing
    add_job("other_paid", 5.00)  # another provider
    add_job("paid_test", 1.00, created_at=now - timedelta(days=40))  # an earlier month

    spent = usage.spending("paid_test")
    assert spent.today_usd == pytest.approx(0.40)
    assert spent.month_usd == pytest.approx(0.40)


def test_hf_gpu_quota_reads_the_hugging_face_account(monkeypatch):
    calls = []

    def fake_quota(token):
        calls.append(token)
        return SimpleNamespace(base=300, remaining=120.5, resets_at=None)

    monkeypatch.setattr(usage, "get_zero_gpu_quota", fake_quota)
    assert usage.hf_gpu_quota("hf_test") == usage.GpuQuota(120.5, 300, None)
    assert calls == ["hf_test"]


def test_xai_credit_reads_the_prepaid_balance():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        # xAI counts purchases as negative cents: -1250 = $12.50 of credit left.
        return httpx.Response(200, json={"changes": [], "total": {"val": "-1250"}})

    credit = usage.xai_credit_usd("mk_test", "team-1", transport=httpx.MockTransport(handler))
    assert credit == 12.5
    assert seen["url"] == "https://management-api.x.ai/v1/billing/teams/team-1/prepaid/balance"
    assert seen["auth"] == "Bearer mk_test"
