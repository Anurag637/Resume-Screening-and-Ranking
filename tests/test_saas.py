"""Tests for free email auth, multi-tenant isolation, RBAC, API keys, and removed billing."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import set_repo
from app.core.config import normalize_database_url, settings
from app.main import app
from app.services.samples import DEFAULT_JOB_TEMPLATES
from app.services.storage import StorageRepository


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "rate_limit_auth_per_min", 200)
    monkeypatch.setattr(settings, "rate_limit_screen_per_min", 200)
    r = StorageRepository(str(tmp_path / "free_test.db"))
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


def test_billing_routes_removed_and_sandbox_public(repo: StorageRepository):
    with TestClient(app) as c:
        assert c.get("/api/auth/me").json()["authenticated"] is False
        assert c.get("/api/runs").status_code == 401
        assert c.get("/api/jobs").status_code == 401

        # Payment / billing routes must no longer exist
        assert c.get("/api/billing/plans").status_code == 404
        assert c.post("/api/billing/checkout", json={"plan_id": "pro"}).status_code == 404
        assert c.post("/api/billing/webhook", json={}).status_code == 404

        demo = c.post("/api/demo/screen", data={"template_id": "tpl-fullstack-sr"})
        assert demo.status_code == 200
        assert len(demo.json()["candidates"]) == 6
        assert demo.json()["id"] == "demo-preview"


def test_email_signup_login_logout_and_password_change(repo: StorageRepository):
    with TestClient(app) as c:
        reg = _register(c, "user@example.com", "Email User", "Email Space")
        assert reg.status_code == 201
        assert reg.json()["user"]["email"] == "user@example.com"

        # Duplicate email blocked
        assert _register(c, "user@example.com", "Dup", "Dup Space").status_code == 400

        # Logout clears session
        assert c.post("/api/auth/logout").status_code == 200
        assert c.get("/api/auth/me").json()["authenticated"] is False

        # Wrong password rejected
        bad = c.post("/api/auth/login", json={"email": "user@example.com", "password": "WrongPassword"})
        assert bad.status_code == 401

        # Valid email login succeeds
        good = c.post("/api/auth/login", json={"email": "user@example.com", "password": "SecurePassword!23"})
        assert good.status_code == 200
        assert good.json()["authenticated"] is True

        # Change password and re-login
        chg = c.post(
            "/api/auth/change-password",
            json={"current_password": "SecurePassword!23", "new_password": "BrandNewPassword99!"},
        )
        assert chg.status_code == 200
        c.post("/api/auth/logout")
        relog = c.post("/api/auth/login", json={"email": "user@example.com", "password": "BrandNewPassword99!"})
        assert relog.status_code == 200


def test_multi_tenant_isolation(repo: StorageRepository):
    jd = DEFAULT_JOB_TEMPLATES[0]["description"]
    with TestClient(app) as client_a, TestClient(app) as client_b:
        assert _register(client_a, "alice@alpha.io", "Alice", "Alpha Org").status_code == 201
        assert _register(client_b, "bob@beta.io", "Bob", "Beta Org").status_code == 201

        run_a = client_a.post(
            "/api/screen",
            data={"job_description": jd, "use_samples": "true", "run_title": "Alpha Secret"},
        )
        assert run_a.status_code == 200
        run_id = run_a.json()["id"]

        assert client_b.get("/api/runs").json() == []
        assert client_b.get(f"/api/runs/{run_id}").status_code == 404
        assert client_b.get(f"/api/runs/{run_id}/export/csv").status_code == 404
        assert client_b.delete(f"/api/runs/{run_id}").status_code == 404


def test_all_features_free_plus_api_keys_rbac_and_audit(repo: StorageRepository):
    jd = DEFAULT_JOB_TEMPLATES[0]["description"]
    with TestClient(app) as c:
        reg = _register(c, "founder@startup.io", "Founder", "Startup Inc")
        assert reg.status_code == 201

        run = c.post("/api/screen", data={"job_description": jd, "use_samples": "true"})
        assert run.status_code == 200
        run_id = run.json()["id"]

        # ALL exports unlocked immediately for free accounts
        for fmt in ("csv", "html", "json", "xlsx", "pdf"):
            assert c.get(f"/api/runs/{run_id}/export/{fmt}").status_code == 200

        # Usage endpoint reports counts without limits
        usage = c.get("/api/usage")
        assert usage.status_code == 200
        assert usage.json()["usage"]["runs_used"] == 1

        # API Key unlocked immediately for free accounts
        key_res = c.post("/api/keys", json={"name": "Greenhouse Sync"})
        assert key_res.status_code == 201
        raw_key = key_res.json()["secret_key"]
        key_id = key_res.json()["id"]
        assert raw_key.startswith("trp_live_")

        with TestClient(app) as api_client:
            assert api_client.get("/api/runs", headers={"X-API-Key": raw_key}).status_code == 200
        assert c.delete(f"/api/keys/{key_id}").status_code == 200
        with TestClient(app) as api_client:
            assert api_client.get("/api/runs", headers={"X-API-Key": raw_key}).status_code == 401

        # Team invite + RBAC unlocked immediately for free accounts
        inv = c.post("/api/team/invite", json={"email": "viewer@startup.io", "role": "viewer"})
        assert inv.status_code == 201
        tok = inv.json()["invite_token"]

        with TestClient(app) as viewer_client:
            assert _register(viewer_client, "viewer@startup.io", "View Only", "", invite_token=tok).status_code == 201
            assert viewer_client.get("/api/runs").status_code == 200
            assert viewer_client.post("/api/screen", data={"job_description": jd, "use_samples": "true"}).status_code == 403
            assert viewer_client.delete(f"/api/runs/{run_id}").status_code == 403

        aud = c.get("/api/audit-logs")
        assert aud.status_code == 200
        actions = {log["action"] for log in aud.json()["logs"]}
        assert "apikey.created" in actions
        assert "team.invited" in actions
