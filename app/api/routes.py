"""Core tenant-scoped REST API routes for TalentRank Pro SaaS (v3)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile

from app.api.deps import get_current_user, get_repo, require_role
from app.core.config import settings
from app.core.schemas import (
    EDUCATION_LABEL,
    WEIGHT_PRESETS,
    AuthContext,
    CandidateUpdate,
    JobTemplate,
    JobTemplateCreate,
    ParsedResume,
    ParseFailure,
    RescoreRequest,
    RunUpdate,
    ScoringWeights,
    ScreeningRun,
    ScreeningRunSummary,
    SkillAnalyzeRequest,
)
from app.services.ai_brief import generate_candidate_brief
from app.services.exporter import (
    export_csv,
    export_html,
    export_json,
    export_pdf,
    export_xlsx,
)
from app.services.parser import mark_duplicates, parse_resume_bytes, parse_resume_text
from app.services.quotas import (
    check_export_entitlement,
    check_run_quota,
    check_template_quota,
)
from app.services.ranker import (
    compute_analytics,
    rank_resumes,
    redact_text_for_blind_mode,
    rescore_candidates,
)
from app.services.samples import (
    DEFAULT_JOB_TEMPLATES,
    generate_sample_resumes,
    list_sample_metadata,
)
from app.services.skills import (
    SKILL_TAXONOMY,
    analyze_job_description,
    enrich_parsed_resume_skills,
    extract_skills,
)

router = APIRouter(prefix="/api", tags=["TalentRank SaaS API"])


def _parse_weights_json(raw: str | None) -> ScoringWeights:
    if not raw or not raw.strip():
        return ScoringWeights()
    try:
        return ScoringWeights.model_validate(json.loads(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid weights JSON: {exc}") from exc


def _parse_pasted_resumes(raw: str | None) -> list[dict[str, str]]:
    if not raw or not raw.strip():
        return []
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("pasted_resumes must be a JSON array.")
        return [
            {"name": str(item.get("name", "Pasted Resume")), "text": str(item.get("text", ""))}
            for item in data
            if isinstance(item, dict) and str(item.get("text", "")).strip()
        ]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid pasted_resumes payload: {exc}") from exc


# ---------------------------------------------------------------------------
# Health, Readiness & Public Stateless Utilities
# ---------------------------------------------------------------------------


@router.get("/health")
def health() -> dict[str, Any]:
    repo = get_repo()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "env": settings.app_env,
        "db_dialect": "sqlite" if repo.is_sqlite else "postgresql",
        "ai_enabled": settings.ai_enabled,
        "billing_enabled": settings.billing_enabled,
        "taxonomy_skill_count": len(SKILL_TAXONOMY),
        "weight_presets": WEIGHT_PRESETS,
    }


@router.get("/ready")
def ready() -> Response:
    if get_repo().ping():
        return Response(content='{"ready":true}', media_type="application/json", status_code=200)
    return Response(content='{"ready":false}', media_type="application/json", status_code=503)


@router.get("/samples")
def get_samples() -> dict[str, Any]:
    return list_sample_metadata()


@router.get("/skills/taxonomy")
def get_taxonomy() -> dict[str, Any]:
    by_cat: dict[str, list[str]] = {}
    for canonical, (cat, _) in SKILL_TAXONOMY.items():
        by_cat.setdefault(cat, []).append(canonical)
    return {
        "total": len(SKILL_TAXONOMY),
        "categories": {k: sorted(v) for k, v in sorted(by_cat.items())},
    }


@router.post("/skills/analyze")
def analyze_text(req: SkillAnalyzeRequest) -> dict[str, Any]:
    if req.mode == "jd":
        analysis = analyze_job_description(req.text, title=req.title)
        return {
            "mode": "jd",
            "title": analysis.title,
            "required_skills": analysis.required_skills,
            "preferred_skills": analysis.preferred_skills,
            "all_skills": analysis.all_skills,
            "skill_categories": analysis.skill_categories,
            "min_years_experience": analysis.min_years_experience,
            "required_education": analysis.required_education.value,
            "required_education_label": EDUCATION_LABEL[analysis.required_education],
            "education_fields": analysis.education_fields,
            "certifications": analysis.certifications,
            "keywords": analysis.keywords,
            "word_count": analysis.word_count,
        }
    skills, cats = extract_skills(req.text)
    return {
        "mode": "resume",
        "all_skills": skills,
        "skill_categories": cats,
        "word_count": len(req.text.split()),
    }


@router.post("/demo/screen", response_model=ScreeningRun)
def public_sandbox_demo(
    template_id: str = Form("tpl-fullstack-sr"),
    blind_mode: bool = Form(False),
) -> ScreeningRun:
    """Public non-persisted interactive sandbox demo using built-in sample resumes."""
    tpl = next(
        (t for t in DEFAULT_JOB_TEMPLATES if t["id"] == template_id),
        DEFAULT_JOB_TEMPLATES[0],
    )
    parsed_resumes: list[ParsedResume] = []
    for fname, content in generate_sample_resumes():
        res = parse_resume_bytes(fname, content)
        if isinstance(res, ParsedResume):
            enrich_parsed_resume_skills(res)
            parsed_resumes.append(res)

    mark_duplicates(parsed_resumes)
    weights = ScoringWeights.model_validate(tpl["default_weights"])
    jd_analysis = analyze_job_description(tpl["description"], title=tpl["title"])
    ranked = rank_resumes(jd_analysis, parsed_resumes, weights=weights)
    analytics = compute_analytics(ranked, jd_analysis)
    now = datetime.now(UTC).isoformat()

    return ScreeningRun(
        id="demo-preview",
        title=f"{tpl['title']} — Sandbox Preview",
        job_title=tpl["title"],
        job_description=tpl["description"],
        jd_analysis=jd_analysis,
        weights=weights,
        blind_mode=blind_mode,
        created_at=now,
        updated_at=now,
        candidates=ranked,
        failed_files=[],
        analytics=analytics,
    )


# ---------------------------------------------------------------------------
# Authenticated Tenant-Scoped Screening & Re-Scoring
# ---------------------------------------------------------------------------


@router.post("/screen", response_model=ScreeningRun)
async def screen_resumes(
    job_description: str = Form(...),
    job_title: str = Form(""),
    run_title: str = Form(""),
    weights_json: str = Form(""),
    blind_mode: bool = Form(False),
    use_samples: bool = Form(False),
    save_run: bool = Form(True),
    pasted_resumes: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> ScreeningRun:
    jd_text = job_description.strip()
    if len(jd_text) < 20:
        raise HTTPException(
            status_code=400,
            detail="Job description must be at least 20 characters for accurate screening.",
        )

    weights = _parse_weights_json(weights_json)
    pasted_list = _parse_pasted_resumes(pasted_resumes)
    total_inputs = len(files) + len(pasted_list) + (6 if use_samples else 0)

    if total_inputs == 0:
        raise HTTPException(
            status_code=400,
            detail="Upload at least one resume file, paste resume text, or enable the sample pack.",
        )
    if len(files) > settings.max_files_per_run:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {settings.max_files_per_run} files per screening run.",
        )

    repo = get_repo()
    check_run_quota(repo, ctx, total_inputs)

    parsed_resumes: list[ParsedResume] = []
    failed_files: list[ParseFailure] = []

    if use_samples:
        for fname, content in generate_sample_resumes():
            res = parse_resume_bytes(fname, content)
            if isinstance(res, ParseFailure):
                failed_files.append(res)
            else:
                enrich_parsed_resume_skills(res)
                parsed_resumes.append(res)

    for upload in files:
        content = await upload.read()
        res = parse_resume_bytes(upload.filename or "resume.txt", content)
        if isinstance(res, ParseFailure):
            failed_files.append(res)
        else:
            enrich_parsed_resume_skills(res)
            parsed_resumes.append(res)

    for pasted in pasted_list:
        res = parse_resume_text(pasted["name"], pasted["text"])
        if isinstance(res, ParseFailure):
            failed_files.append(res)
        else:
            enrich_parsed_resume_skills(res)
            parsed_resumes.append(res)

    if not parsed_resumes:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "No valid resumes could be extracted from your inputs.",
                "failed_files": [f.model_dump() for f in failed_files],
            },
        )

    mark_duplicates(parsed_resumes)
    jd_analysis = analyze_job_description(jd_text, title=job_title.strip() or None)
    ranked = rank_resumes(jd_analysis, parsed_resumes, weights=weights)
    analytics = compute_analytics(ranked, jd_analysis)

    now = datetime.now(UTC).isoformat()
    effective_run_title = run_title.strip() or f"{jd_analysis.title} — {datetime.now().strftime('%b %d, %H:%M')}"

    run = ScreeningRun(
        id=f"run-{uuid.uuid4().hex[:10]}",
        title=effective_run_title,
        job_title=jd_analysis.title,
        job_description=jd_text,
        jd_analysis=jd_analysis,
        weights=weights,
        blind_mode=blind_mode,
        created_at=now,
        updated_at=now,
        candidates=ranked,
        failed_files=failed_files,
        analytics=analytics,
    )

    if save_run:
        repo.save_run(ctx.org_id, run, created_by=ctx.user_id)
        repo.record_usage(ctx.org_id, "screening_run", 1)
        repo.record_usage(ctx.org_id, "resumes_parsed", len(parsed_resumes))
        repo.log_audit(
            ctx.org_id,
            "run.created",
            f"Screened {len(parsed_resumes)} resume(s) for '{jd_analysis.title}' ({run.id})",
            actor=ctx,
        )
    return run


@router.post("/runs/{run_id}/rescore", response_model=ScreeningRun)
def rescore_run(
    run_id: str,
    req: RescoreRequest,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> ScreeningRun:
    repo = get_repo()
    run = repo.get_run(ctx.org_id, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")

    run.weights = req.weights
    run.candidates = rescore_candidates(run.candidates, run.jd_analysis, req.weights)
    run.analytics = compute_analytics(run.candidates, run.jd_analysis)
    if req.persist:
        repo.save_run(ctx.org_id, run, created_by=ctx.user_id)
        repo.log_audit(ctx.org_id, "run.rescored", f"Re-weighted {run_id}", actor=ctx)
    return run


# ---------------------------------------------------------------------------
# Tenant-Scoped Runs & Candidates CRUD
# ---------------------------------------------------------------------------


@router.get("/runs", response_model=list[ScreeningRunSummary])
def list_runs(
    q: str = Query(default="", max_length=120),
    ctx: AuthContext = Depends(get_current_user),
) -> list[ScreeningRunSummary]:
    return get_repo().list_runs(ctx.org_id, search=q)


@router.get("/runs/{run_id}", response_model=ScreeningRun)
def get_run(run_id: str, ctx: AuthContext = Depends(get_current_user)) -> ScreeningRun:
    run = get_repo().get_run(ctx.org_id, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")
    return run


@router.patch("/runs/{run_id}", response_model=ScreeningRun)
def update_run(
    run_id: str,
    req: RunUpdate,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> ScreeningRun:
    repo = get_repo()
    run = repo.update_run_meta(ctx.org_id, run_id, title=req.title, blind_mode=req.blind_mode)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")
    if req.blind_mode is not None:
        repo.log_audit(
            ctx.org_id,
            "run.blind_mode",
            f"{run_id} blind_mode={'on' if req.blind_mode else 'off'}",
            actor=ctx,
        )
    return run


@router.delete("/runs/{run_id}")
def delete_run(
    run_id: str,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    repo = get_repo()
    if not repo.delete_run(ctx.org_id, run_id):
        raise HTTPException(status_code=404, detail="Screening run not found.")
    repo.log_audit(ctx.org_id, "run.deleted", run_id, actor=ctx)
    return {"deleted": True, "id": run_id}


@router.patch("/runs/{run_id}/candidates/{candidate_id}")
def update_candidate(
    run_id: str,
    candidate_id: str,
    req: CandidateUpdate,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> dict[str, Any]:
    repo = get_repo()
    updated = repo.update_candidate(
        ctx.org_id, run_id, candidate_id, status=req.status, notes=req.notes
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Candidate not found in run.")
    repo.log_audit(
        ctx.org_id,
        "candidate.updated",
        f"{candidate_id} in {run_id} -> status={updated.status.value}",
        actor=ctx,
    )
    run = repo.get_run(ctx.org_id, run_id)
    return {
        "candidate": updated,
        "status_counts": run.analytics.status_counts if run and run.analytics else {},
    }


@router.post("/runs/{run_id}/candidates/{candidate_id}/ai-brief")
def create_ai_brief(
    run_id: str,
    candidate_id: str,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> dict[str, Any]:
    repo = get_repo()
    run = repo.get_run(ctx.org_id, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")
    cand = next((c for c in run.candidates if c.id == candidate_id), None)
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    brief, provider = generate_candidate_brief(cand, run.jd_analysis, blind_mode=run.blind_mode)
    repo.update_candidate(ctx.org_id, run_id, candidate_id, ai_brief=brief)
    return {"brief": brief, "provider": provider, "ai_enabled": settings.ai_enabled}


@router.get("/runs/{run_id}/compare")
def compare_candidates(
    run_id: str,
    ids: str = Query(..., description="Comma-separated candidate IDs (2 to 4)"),
    ctx: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    run = get_repo().get_run(ctx.org_id, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if len(id_list) < 2 or len(id_list) > 4:
        raise HTTPException(status_code=400, detail="Select between 2 and 4 candidates to compare.")

    by_id = {c.id: c for c in run.candidates}
    selected = [by_id[i] for i in id_list if i in by_id]
    if len(selected) < 2:
        raise HTTPException(status_code=404, detail="Could not find selected candidates.")

    jd_skills = list(
        dict.fromkeys(run.jd_analysis.required_skills + run.jd_analysis.preferred_skills)
    )
    req_set = set(run.jd_analysis.required_skills)
    skill_rows = [
        {
            "skill": sk,
            "required": sk in req_set,
            "present": [sk in c.profile.skills for c in selected],
        }
        for sk in jd_skills
    ]

    blind = run.blind_mode
    return {
        "run_id": run.id,
        "job_title": run.job_title,
        "blind_mode": blind,
        "candidates": [
            {
                "id": c.id,
                "rank": c.rank,
                "display_name": c.blind_label if blind else c.candidate_name,
                "filename": c.blind_label if blind else c.filename,
                "score": c.score,
                "verdict": c.verdict.value,
                "status": c.status.value,
                "years_experience": c.profile.years_experience,
                "education": EDUCATION_LABEL[c.profile.education_level],
                "certifications": c.profile.certifications,
                "signals": [s.model_dump() for s in c.signals],
                "matched_required_count": len(c.matched_required_skills),
                "missing_required_count": len(c.missing_required_skills),
                "quantified_metrics_count": len(c.profile.quantified_metrics),
                "top_evidence": (
                    redact_text_for_blind_mode(c.evidence[0].text, c)
                    if blind and c.evidence
                    else (c.evidence[0].text if c.evidence else "")
                ),
            }
            for c in selected
        ],
        "skill_rows": skill_rows,
    }


@router.get("/runs/{run_id}/export/{fmt}")
def export_run(
    run_id: str,
    fmt: str,
    ctx: AuthContext = Depends(get_current_user),
) -> Response:
    fmt_low = fmt.lower()
    if fmt_low not in ("csv", "json", "xlsx", "html", "pdf"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported export format. Choose: csv, json, xlsx, html, or pdf.",
        )

    check_export_entitlement(ctx, fmt_low)
    repo = get_repo()
    run = repo.get_run(ctx.org_id, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Screening run not found.")

    if fmt_low == "csv":
        data, mime, filename = export_csv(run)
    elif fmt_low == "json":
        data, mime, filename = export_json(run)
    elif fmt_low == "xlsx":
        data, mime, filename = export_xlsx(run)
    elif fmt_low == "html":
        data, mime, filename = export_html(run)
    else:
        data, mime, filename = export_pdf(run)

    repo.log_audit(ctx.org_id, "run.exported", f"Exported {run_id} as {fmt_low}", actor=ctx)
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Tenant-Scoped Job Description Templates CRUD
# ---------------------------------------------------------------------------


@router.get("/jobs", response_model=list[JobTemplate])
def list_job_templates(ctx: AuthContext = Depends(get_current_user)) -> list[JobTemplate]:
    return get_repo().list_templates(ctx.org_id)


@router.post("/jobs", response_model=JobTemplate, status_code=201)
def create_job_template(
    data: JobTemplateCreate,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> JobTemplate:
    repo = get_repo()
    check_template_quota(repo, ctx)
    tpl = repo.create_template(ctx.org_id, data)
    repo.log_audit(ctx.org_id, "template.created", f"Created '{tpl.title}'", actor=ctx)
    return tpl


@router.put("/jobs/{tpl_id}", response_model=JobTemplate)
def update_job_template(
    tpl_id: str,
    data: JobTemplateCreate,
    ctx: AuthContext = Depends(require_role("recruiter")),
) -> JobTemplate:
    updated = get_repo().update_template(ctx.org_id, tpl_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Job template not found.")
    return updated


@router.delete("/jobs/{tpl_id}")
def delete_job_template(
    tpl_id: str,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    if not get_repo().delete_template(ctx.org_id, tpl_id):
        raise HTTPException(status_code=404, detail="Job template not found.")
    return {"deleted": True, "id": tpl_id}
