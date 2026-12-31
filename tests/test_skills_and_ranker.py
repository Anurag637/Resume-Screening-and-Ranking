"""Unit tests for skill taxonomy canonicalization, JD analysis, and hybrid ranking."""

from __future__ import annotations

from app.core.schemas import EducationLevel, ParsedResume, ScoringWeights, VerdictTier
from app.services.parser import parse_resume_bytes
from app.services.ranker import (
    compute_analytics,
    rank_resumes,
    redact_text_for_blind_mode,
    rescore_candidates,
)
from app.services.samples import DEFAULT_JOB_TEMPLATES, generate_sample_resumes
from app.services.skills import analyze_job_description, enrich_parsed_resume_skills, extract_skills


def test_skill_aliases_and_symbol_tokens():
    text = (
        "Stack: C++, C#, .NET Core, Node.js, reactjs, psql, k8s, gcp, CI/CD, "
        "scikit-learn, Tailwind CSS, FastAPI, Go, Python, PostgreSQL."
    )
    skills, _ = extract_skills(text)
    for expected in (
        "C++",
        "C#",
        ".NET",
        "Node.js",
        "React",
        "PostgreSQL",
        "Kubernetes",
        "Google Cloud",
        "CI/CD",
        "scikit-learn",
        "Tailwind CSS",
        "FastAPI",
        "Go",
        "Python",
    ):
        assert expected in skills, f"Expected '{expected}' in {skills}"


def test_ambiguous_short_tokens_avoid_false_positives():
    prose = (
        "We are ready to go ahead and go live with our campaign. "
        "Built interfaces with JavaScript and React Native. Section C review complete."
    )
    skills, _ = extract_skills(prose)
    assert "Go" not in skills
    assert "Java" not in skills
    assert "React" not in skills
    assert "React Native" in skills
    assert "JavaScript" in skills
    assert "C" not in skills
    assert "R" not in skills


def test_jd_analyzer_splits_required_and_preferred():
    fs_tpl = next(t for t in DEFAULT_JOB_TEMPLATES if t["id"] == "tpl-fullstack-sr")
    jd = analyze_job_description(fs_tpl["description"])
    assert jd.title == "Senior Full-Stack Engineer"
    assert jd.min_years_experience == 4.0
    assert jd.required_education == EducationLevel.BACHELOR
    assert "Python" in jd.required_skills
    assert "FastAPI" in jd.required_skills
    assert "React" in jd.required_skills
    assert "Kubernetes" in jd.preferred_skills
    assert "Terraform" in jd.preferred_skills


def test_ranking_monotonicity_and_analytics():
    fs_tpl = next(t for t in DEFAULT_JOB_TEMPLATES if t["id"] == "tpl-fullstack-sr")
    jd = analyze_job_description(fs_tpl["description"])

    resumes: list[ParsedResume] = []
    for fname, content in generate_sample_resumes():
        parsed = parse_resume_bytes(fname, content)
        assert isinstance(parsed, ParsedResume)
        enrich_parsed_resume_skills(parsed)
        resumes.append(parsed)

    ranked = rank_resumes(jd, resumes)
    assert len(ranked) == 6
    assert ranked[0].candidate_name == "Aarav Sharma"
    assert ranked[0].verdict == VerdictTier.STRONG
    assert ranked[-1].candidate_name == "Vikram Desai"
    assert ranked[-1].verdict == VerdictTier.LOW
    assert ranked[0].score > ranked[2].score > ranked[-1].score

    analytics = compute_analytics(ranked, jd)
    assert analytics.total_candidates == 6
    assert analytics.top_score == ranked[0].score
    assert len(analytics.score_histogram) == 5
    assert len(analytics.skill_matrix["rows"]) == 6


def test_rescore_and_weight_normalization():
    zero_weights = ScoringWeights(skills=0, similarity=0, experience=0, education=0, quality=0)
    norm = zero_weights.normalized()
    assert abs(sum(norm.values()) - 1.0) < 1e-6

    ml_tpl = next(t for t in DEFAULT_JOB_TEMPLATES if t["id"] == "tpl-ml-engineer")
    jd = analyze_job_description(ml_tpl["description"])
    resumes: list[ParsedResume] = []
    for fname, content in generate_sample_resumes():
        parsed = parse_resume_bytes(fname, content)
        assert isinstance(parsed, ParsedResume)
        enrich_parsed_resume_skills(parsed)
        resumes.append(parsed)

    ranked = rank_resumes(jd, resumes, weights=ScoringWeights(skills=80, similarity=10, experience=5, education=5, quality=0))
    assert ranked[0].candidate_name == "Priya Nair"

    # Re-score emphasizing education heavily
    rescored = rescore_candidates(
        ranked,
        jd,
        ScoringWeights(skills=10, similarity=10, experience=10, education=70, quality=0),
    )
    assert rescored[0].rank == 1
    assert rescored[0].signals[3].weight_pct == 70.0


def test_blind_mode_redacts_pii_without_changing_score():
    fs_tpl = next(t for t in DEFAULT_JOB_TEMPLATES if t["id"] == "tpl-fullstack-sr")
    jd = analyze_job_description(fs_tpl["description"])
    samples = generate_sample_resumes()
    aarav = parse_resume_bytes(*samples[0])
    assert isinstance(aarav, ParsedResume)
    enrich_parsed_resume_skills(aarav)
    ranked = rank_resumes(jd, [aarav])
    cand = ranked[0]
    original_score = cand.score

    redacted = redact_text_for_blind_mode(cand.profile.raw_text, cand)
    assert "aarav.sharma@example.com" not in redacted.lower()
    assert "aarav" not in redacted.lower()
    assert "linkedin.com/in/" not in redacted.lower()
    assert "github.com/" not in redacted.lower()
    assert cand.score == original_score
