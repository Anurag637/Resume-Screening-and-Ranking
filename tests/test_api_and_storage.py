"""Integration tests for core screening API endpoints, persistence, and all 5 exports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import set_repo
from app.core.config import settings
from app.main import app
from app.services.samples import DEFAULT_JOB_TEMPLATES
from app.services.storage import StorageRepository


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "dev_allow_plan_switch", True)
    monkeypatch.setattr(settings, "rate_limit_auth_per_min", 200)
    monkeypatch.setattr(settings, "rate_limit_screen_per_min", 200)
    db_file = tmp_path / "test_rsars.db"
    repo = StorageRepository(str(db_file))
    set_repo(repo)
    with TestClient(app) as tc:
        # Register & authenticate owner workspace, upgrade to Pro via dev flag to test XLSX/PDF exports
        reg = tc.post(
            "/api/auth/register",
            json={
                "full_name": "Test Owner",
                "email": "owner@example.com",
                "password": "StrongPassword123!",
                "workspace_name": "Test Corp",
            },
        )
        assert reg.status_code == 201, reg.text
        sw = tc.post("/api/billing/dev-switch", json={"plan_id": "pro"})
        assert sw.status_code == 200
        yield tc
    set_repo(StorageRepository())


def test_health_and_taxonomy(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["taxonomy_skill_count"] >= 140
    assert body["db_dialect"] == "sqlite"

    ready = client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True

    tax = client.get("/api/skills/taxonomy")
    assert tax.status_code == 200
    assert "Languages" in tax.json()["categories"]


def test_job_templates_crud(client: TestClient):
    created = client.post(
        "/api/jobs",
        json={
            "title": "DevOps Engineer",
            "department": "Infra",
            "level": "Senior",
            "description": "Required: Kubernetes, Terraform, AWS, Docker, CI/CD, Linux, Python, 4+ years experience.",
        },
    )
    assert created.status_code == 201
    tpl_id = created.json()["id"]

    updated = client.put(
        f"/api/jobs/{tpl_id}",
        json={
            "title": "Staff DevOps Engineer",
            "department": "Platform",
            "level": "Staff",
            "description": "Required: Kubernetes, Terraform, AWS, Docker, CI/CD, Linux, Go, 7+ years experience.",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Staff DevOps Engineer"

    deleted = client.delete(f"/api/jobs/{tpl_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_end_to_end_screen_rescore_compare_notes_and_exports(client: TestClient):
    jd = DEFAULT_JOB_TEMPLATES[0]["description"]
    res = client.post(
        "/api/screen",
        data={
            "job_description": jd,
            "job_title": "Senior Full-Stack Engineer",
            "run_title": "Integration Test Run",
            "use_samples": "true",
            "blind_mode": "false",
            "pasted_resumes": json.dumps(
                [
                    {
                        "name": "Sam_Carter.txt",
                        "text": (
                            "Sam Carter\nsam.carter@example.com\n"
                            "SUMMARY\nFull-stack engineer with 5 years of Python, FastAPI, React, TypeScript, PostgreSQL, Docker, AWS.\n"
                            "EXPERIENCE\nEngineer — CloudCo (2021 - Present)\nBuilt REST APIs serving 1M+ requests daily and improved speed by 40%."
                        ),
                    }
                ]
            ),
        },
        files=[("files", ("bad.exe", b"MZ123", "application/octet-stream"))],
    )
    assert res.status_code == 200, res.text
    run = res.json()
    run_id = run["id"]
    assert len(run["candidates"]) == 7
    assert len(run["failed_files"]) == 1
    assert run["failed_files"][0]["code"] == "unsupported_type"

    top_id = run["candidates"][0]["id"]
    second_id = run["candidates"][1]["id"]
    upd = client.patch(
        f"/api/runs/{run_id}/candidates/{top_id}",
        json={"status": "shortlisted", "notes": "=SUM(A1:A2) Strong system design background."},
    )
    assert upd.status_code == 200
    assert upd.json()["candidate"]["status"] == "shortlisted"

    brief_res = client.post(f"/api/runs/{run_id}/candidates/{top_id}/ai-brief")
    assert brief_res.status_code == 200
    assert "Overall Fit" in brief_res.json()["brief"]

    rescore = client.post(
        f"/api/runs/{run_id}/rescore",
        json={
            "weights": {"skills": 20, "similarity": 20, "experience": 40, "education": 10, "quality": 10},
            "persist": True,
        },
    )
    assert rescore.status_code == 200
    assert rescore.json()["weights"]["experience"] == 40.0

    cmp_res = client.get(f"/api/runs/{run_id}/compare?ids={top_id},{second_id}")
    assert cmp_res.status_code == 200
    assert len(cmp_res.json()["candidates"]) == 2

    # Blind mode redaction in JSON export
    assert client.patch(f"/api/runs/{run_id}", json={"blind_mode": True}).status_code == 200
    json_exp = client.get(f"/api/runs/{run_id}/export/json")
    assert json_exp.status_code == 200
    assert json_exp.json()["candidates"][0]["candidate"] == "Candidate #01"

    # CSV formula injection neutralization
    client.patch(f"/api/runs/{run_id}", json={"blind_mode": False})
    csv_exp = client.get(f"/api/runs/{run_id}/export/csv")
    assert csv_exp.status_code == 200
    assert "'=SUM(A1:A2)" in csv_exp.content.decode("utf-8-sig")

    # Pro exports: XLSX, HTML, PDF
    assert client.get(f"/api/runs/{run_id}/export/xlsx").content[:2] == b"PK"
    assert b"TalentRank Pro Report" in client.get(f"/api/runs/{run_id}/export/html").content
    assert client.get(f"/api/runs/{run_id}/export/pdf").content[:4] == b"%PDF"

    # History & delete
    assert len(client.get("/api/runs?q=Integration").json()) == 1
    assert client.delete(f"/api/runs/{run_id}").status_code == 200
    assert client.get(f"/api/runs/{run_id}").status_code == 404


def test_screen_validation_errors(client: TestClient):
    res = client.post("/api/screen", data={"job_description": "too short", "use_samples": "true"})
    assert res.status_code == 400

    res2 = client.post(
        "/api/screen",
        data={"job_description": "Senior Python Engineer with FastAPI and PostgreSQL experience.", "use_samples": "false"},
    )
    assert res2.status_code == 400


def test_spa_root_and_security_headers(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200
    assert "TalentRank Pro" in res.text
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
