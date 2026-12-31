"""SaaS security, multi-tenant isolation, RBAC, quota, webhook, and API-key tests."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_repo, set_repo
from app.core.config import normalize_database_url, settings
from app.main import app
from app.services.samples import DEFAULT_JOB_TEMPLATES
from app.services.storage import StorageRepository


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "dev_allow_plan_switch", False)
    monkeypatch.setattr(settings, "rate_limit_auth_per_min", 200)
    monkeypatch.setattr(settings, "rate_limit_screen_per_min", 200)
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "whsec_test_secret_123")
    r = StorageRepository(str(tmp_path / "saas_test.db"))
    set_repo(r)
    yield r
    set_repo(StorageRepository())


def _register(client: TestClient, email: str, name: str, workspace: str, invite_token: str | None = None):
    payload = {
        "full_name": name,
        "email": email,
        "password": "SecurePassword!23",
        "workspace_name": workspace,
    }
    if invite_token:
        payload["invite_token"] = invite_token
    return client.post("/api/auth/register", json=payload)


def test_database_url_normalization():
    assert normalize_database_url("postgres://u:p@host:5432/db", "x.db").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgresql://u:p@host:5432/db", "x.db").startswith("postgresql+psycopg://")
    assert normalize_database_url("", "data/local.db").startswith("sqlite:///")


def test_unauthenticated_protection_and_public_sandbox(repo: StorageRepository):
    with TestClient(app) as c:
        assert c.get("/api/auth/me").json()["authenticated"] is False
        assert c.get("/api/runs").status_code == 401
        assert c.get("/api/jobs").status_code == 401
        assert c.get("/api/billing/plans").status_code == 200

        demo = c.post("/api/demo/screen", data={"template_id": "tpl-fullstack-sr"})
        assert demo.status_code == 200
        assert len(demo.json()["candidates"]) == 6
        assert demo.json()["id"] == "demo-preview"


def test_multi_tenant_isolation(repo: StorageRepository):
    jd = DEFAULT_JOB_TEMPLATES[0]["description"]
    with TestClient(app) as client_a, TestClient(app) as client_b:
        ra = _register(client_a, "alice@alpha.io", "Alice", "Alpha Org")
        assert ra.status_code == 201
        rb = _register(client_b, "bob@beta.io", "Bob", "Beta Org")
        assert rb.status_code == 201

        run_a = client_a.post(
            "/api/screen",
            data={"job_description": jd, "use_samples": "true", "run_title": "Alpha Secret"},
        )
        assert run_a.status_code == 200
        run_id = run_a.json()["id"]

        # Bob cannot list, read, export, or delete Alice's run
        assert client_b.get("/api/runs").json() == []
        assert client_b.get(f"/api/runs/{run_id}").status_code == 404
        assert client_b.get(f"/api/runs/{run_id}/export/csv").status_code == 404
        assert client_b.delete(f"/api/runs/{run_id}").status_code == 404


def test_free_quotas_and_razorpay_webhook_upgrade(repo: StorageRepository):
    jd = DEFAULT_JOB_TEMPLATES[0]["description"]
    with TestClient(app) as c:
        reg = _register(c, "founder@startup.io", "Founder", "Startup Inc")
        assert reg.status_code == 201
        org_id = reg.json()["user"]["org_id"]

        # Dev switch is disabled in prod mode
        assert c.post("/api/billing/dev-switch", json={"plan_id": "pro"}).status_code == 403

        run = c.post("/api/screen", data={"job_description": jd, "use_samples": "true"})
        assert run.status_code == 200
        run_id = run.json()["id"]

        # Free plan allows CSV but locks PDF/XLSX & API keys & invites
        assert c.get(f"/api/runs/{run_id}/export/csv").status_code == 200
        assert c.get(f"/api/runs/{run_id}/export/pdf").status_code == 402
        assert c.get(f"/api/runs/{run_id}/export/xlsx").status_code == 402
        assert c.post("/api/keys", json={"name": "ATS Sync"}).status_code == 402
        assert c.post("/api/team/invite", json={"email": "v@startup.io", "role": "viewer"}).status_code == 402

        # Seed a pending Razorpay order & test invalid + valid HMAC webhooks
        order_id = "order_test_999"
        get_repo().create_billing_order(order_id, org_id, "pro", 249900)
        wh_payload = json.dumps(
            {
                "event": "payment.captured",
                "payload": {"payment": {"entity": {"order_id": order_id}}},
            }
        ).encode("utf-8")

        bad_wh = c.post(
            "/api/billing/webhook",
            content=wh_payload,
            headers={"Content-Type": "application/json", "x-razorpay-signature": "invalid"},
        )
        assert bad_wh.status_code == 401

        good_sig = hmac.new(b"whsec_test_secret_123", wh_payload, hashlib.sha256).hexdigest()
        good_wh = c.post(
            "/api/billing/webhook",
            content=wh_payload,
            headers={"Content-Type": "application/json", "x-razorpay-signature": good_sig},
        )
        assert good_wh.status_code == 200

        # Now Pro features are unlocked!
        assert c.get(f"/api/runs/{run_id}/export/pdf").status_code == 200
        assert c.get(f"/api/runs/{run_id}/export/xlsx").status_code == 200

        # API Key lifecycle
        key_res = c.post("/api/keys", json={"name": "Greenhouse Sync"})
        assert key_res.status_code == 201
        raw_key = key_res.json()["secret_key"]
        key_id = key_res.json()["id"]
        assert raw_key.startswith("trp_live_")

        # Authenticate via X-API-Key in a clean cookie-less client
        with TestClient(app) as api_client:
            assert api_client.get("/api/runs", headers={"X-API-Key": raw_key}).status_code == 200
        assert c.delete(f"/api/keys/{key_id}").status_code == 200
        with TestClient(app) as api_client:
            assert api_client.get("/api/runs", headers={"X-API-Key": raw_key}).status_code == 401

        # Team invite + RBAC (viewer cannot screen/delete/invite)
        inv = c.post("/api/team/invite", json={"email": "viewer@startup.io", "role": "viewer"})
        assert inv.status_code == 201
        tok = inv.json()["invite_token"]

        with TestClient(app) as viewer_client:
            vr = _register(viewer_client, "viewer@startup.io", "View Only", "", invite_token=tok)
            assert vr.status_code == 201
            assert viewer_client.get("/api/runs").status_code == 200
            assert viewer_client.post("/api/screen", data={"job_description": jd, "use_samples": "true"}).status_code == 403
            assert viewer_client.delete(f"/api/runs/{run_id}").status_code == 403

        # Audit log recorded workspace events
        aud = c.get("/api/audit-logs")
        assert aud.status_code == 200
        actions = {log["action"] for log in aud.json()["logs"]}
        assert "billing.upgraded" in actions
        assert "apikey.created" in actions
        assert "team.invited" in actions
