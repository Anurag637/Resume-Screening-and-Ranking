"""Explainable 5-signal hybrid resume ranking engine, analytics, and blind-mode redaction."""

from __future__ import annotations

import math
import re
import statistics
import uuid

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.core.schemas import (
    EDUCATION_LABEL,
    EDUCATION_RANK,
    CandidateStatus,
    EvidenceSnippet,
    JDAnalysis,
    ParsedResume,
    RankedCandidate,
    ScoringWeights,
    ScreeningAnalytics,
    SignalScore,
    VerdictTier,
)
from app.services.parser import EMAIL_RE, GITHUB_RE, LINKEDIN_RE, PHONE_RE, URL_RE
from app.services.skills import SKILL_TO_CATEGORY, get_skill_aliases

SIGNAL_LABELS: dict[str, str] = {
    "skills": "Skills Match",
    "similarity": "Contextual Fit",
    "experience": "Experience",
    "education": "Education & Certs",
    "quality": "Profile Impact",
}

_STOP_TITLE_WORDS = {
    "senior", "sr", "jr", "junior", "staff", "principal", "lead", "head", "of", "the", "and",
    "for", "in", "at", "with", "i", "ii", "iii", "iv", "remote", "hybrid", "onsite", "role",
    "position", "job", "untitled",
}


# ---------------------------------------------------------------------------
# Individual Signal Scorers (each returns raw 0..100 + human detail string)
# ---------------------------------------------------------------------------


def _score_skills(
    resume: ParsedResume, jd: JDAnalysis
) -> tuple[float, str, list[str], list[str], list[str], list[str], list[str]]:
    res_set = set(resume.skills)
    req = list(jd.required_skills)
    pref = list(jd.preferred_skills)

    matched_req = [s for s in req if s in res_set]
    missing_req = [s for s in req if s not in res_set]
    matched_pref = [s for s in pref if s in res_set]
    missing_pref = [s for s in pref if s not in res_set]
    jd_union = set(req) | set(pref)
    bonus = sorted(res_set - jd_union)[:18]

    if not req and not pref:
        # Fallback to keyword coverage if JD has no recognized taxonomy skills
        if not jd.keywords:
            return 50.0, "No structured skills found in JD; neutral baseline.", [], [], [], [], bonus
        low_text = resume.raw_text.lower()
        hits = [kw for kw in jd.keywords if kw in low_text]
        ratio = len(hits) / len(jd.keywords)
        score = round(min(100.0, ratio * 115.0), 1)
        return (
            score,
            f"Matched {len(hits)}/{len(jd.keywords)} extracted JD keywords (no taxonomy skills detected).",
            hits[:10],
            [k for k in jd.keywords if k not in hits][:10],
            [],
            [],
            bonus,
        )

    req_ratio = len(matched_req) / len(req) if req else 1.0
    pref_ratio = len(matched_pref) / len(pref) if pref else 1.0

    if req and pref:
        base = (0.76 * req_ratio + 0.24 * pref_ratio) * 100.0
    elif req:
        base = req_ratio * 100.0
    else:
        base = pref_ratio * 100.0

    # Small category adjacency credit (helps e.g. Vue.js candidate on React JD)
    jd_cats = {SKILL_TO_CATEGORY.get(s) for s in jd_union if SKILL_TO_CATEGORY.get(s)}
    res_cats = {SKILL_TO_CATEGORY.get(s) for s in res_set if SKILL_TO_CATEGORY.get(s)}
    adj_bonus = 0.0
    if jd_cats and base < 100.0:
        cat_overlap = len(jd_cats & res_cats) / len(jd_cats)
        adj_bonus = min(100.0 - base, cat_overlap * 8.0)

    final = round(max(0.0, min(100.0, base + adj_bonus)), 1)
    parts: list[str] = []
    if req:
        parts.append(f"{len(matched_req)}/{len(req)} required")
    if pref:
        parts.append(f"{len(matched_pref)}/{len(pref)} preferred")
    if adj_bonus >= 1.5:
        parts.append(f"+{adj_bonus:.1f} domain alignment")
    detail = f"Matched {', '.join(parts)} skills."
    return final, detail, matched_req, missing_req, matched_pref, missing_pref, bonus


def _core_weighted_text(resume: ParsedResume) -> str:
    """Emphasize high-signal sections for similarity comparison."""
    sec = resume.sections
    chunks = [
        sec.get("skills", ""),
        sec.get("skills", ""),
        sec.get("experience", ""),
        sec.get("experience", ""),
        sec.get("projects", ""),
        sec.get("summary", ""),
    ]
    joined = "\n".join(c for c in chunks if c.strip())
    return joined if joined.strip() else resume.raw_text


def _batch_tfidf_similarities(jd_text: str, resumes: list[ParsedResume]) -> list[tuple[float, float]]:
    """Compute (full_cosine, core_cosine) for each resume against JD."""
    if not jd_text.strip() or not resumes:
        return [(0.0, 0.0) for _ in resumes]

    full_docs = [jd_text] + [r.raw_text for r in resumes]
    core_docs = [jd_text] + [_core_weighted_text(r) for r in resumes]

    def _cos_vec(docs: list[str]) -> list[float]:
        try:
            vec = TfidfVectorizer(
                lowercase=True,
                ngram_range=(1, 2),
                sublinear_tf=True,
                stop_words="english",
                max_features=8000,
                token_pattern=r"(?u)\b[a-zA-Z0-9+#][a-zA-Z0-9+#.\-]*\b",
            )
            mat = vec.fit_transform(docs)
            sims = cosine_similarity(mat[0:1], mat[1:]).flatten()
            return [float(0.0 if math.isnan(s) else max(0.0, min(1.0, s))) for s in sims]
        except ValueError:
            return [0.0 for _ in range(len(docs) - 1)]

    full_sims = _cos_vec(full_docs)
    core_sims = _cos_vec(core_docs)
    return list(zip(full_sims, core_sims, strict=False))


def _score_similarity(
    resume: ParsedResume, jd: JDAnalysis, full_cos: float, core_cos: float
) -> tuple[float, str]:
    if not jd.raw_text.strip():
        return 0.0, "Job description is empty."
    blended_cos = 0.50 * full_cos + 0.50 * core_cos
    # Calibrate real-world TF-IDF cosine (~0.05..0.48) onto an intuitive 0..100 scale
    calibrated_tfidf = min(100.0, (blended_cos / 0.44) ** 0.85 * 100.0) if blended_cos > 0 else 0.0

    # Keyword coverage reinforces exact domain vocabulary beyond IDF variance
    kw_ratio = 0.0
    hits = 0
    if jd.keywords:
        low_text = resume.raw_text.lower()
        hits = sum(1 for kw in jd.keywords if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", low_text))
        kw_ratio = hits / len(jd.keywords)

    score = round(max(0.0, min(100.0, 0.68 * calibrated_tfidf + 0.32 * (kw_ratio * 100.0))), 1)
    detail = f"TF-IDF cosine {blended_cos:.2f} (core {core_cos:.2f}); {hits}/{len(jd.keywords)} JD keyphrases."
    return score, detail


def _role_title_overlap(resume: ParsedResume, jd_title: str) -> float:
    tokens = [
        t for t in re.findall(r"[a-zA-Z0-9+#]+", jd_title.lower())
        if t not in _STOP_TITLE_WORDS and len(t) >= 2
    ]
    if not tokens:
        return 0.5
    header_and_exp = (
        "\n".join(resume.raw_text.splitlines()[:10])
        + "\n"
        + resume.sections.get("summary", "")
        + "\n"
        + resume.sections.get("experience", "")[:1200]
    ).lower()
    hits = sum(1 for t in tokens if t in header_and_exp)
    return hits / len(tokens)


def _score_experience(resume: ParsedResume, jd: JDAnalysis) -> tuple[float, str]:
    title_fit = _role_title_overlap(resume, jd.title)
    yrs = resume.years_experience
    min_yrs = jd.min_years_experience

    if min_yrs is not None and min_yrs > 0:
        if yrs is None:
            yrs_score = 45.0 if "experience" in resume.sections else 28.0
            yrs_label = "duration not detected"
        elif yrs >= min_yrs:
            excess = yrs - min_yrs
            if excess <= 4.0:
                yrs_score = min(100.0, 88.0 + excess * 3.0)
            else:
                yrs_score = max(86.0, 100.0 - (excess - 4.0) * 1.2)
            yrs_label = f"{yrs:.1f} yrs vs {min_yrs:.0f}+ required"
        else:
            ratio = max(0.0, yrs / min_yrs)
            yrs_score = min(84.0, (ratio ** 0.88) * 86.0)
            yrs_label = f"{yrs:.1f} yrs vs {min_yrs:.0f}+ required"
    else:
        if yrs is None:
            yrs_score = 55.0 if "experience" in resume.sections else 38.0
            yrs_label = "no JD minimum stated; dates unspecified"
        else:
            yrs_score = min(98.0, 58.0 + min(yrs, 8.0) * 5.0)
            yrs_label = f"{yrs:.1f} yrs detected (no JD minimum)"

    final = round(max(0.0, min(100.0, 0.78 * yrs_score + 0.22 * (title_fit * 100.0))), 1)
    detail = f"{yrs_label}; role-title fit {round(title_fit * 100)}%."
    return final, detail


def _score_education(resume: ParsedResume, jd: JDAnalysis) -> tuple[float, str]:
    cand_rank = EDUCATION_RANK[resume.education_level]
    req_rank = EDUCATION_RANK[jd.required_education]

    if req_rank == 0:
        base = 70.0 + min(15.0, cand_rank * 4.0)
        edu_note = f"{EDUCATION_LABEL[resume.education_level]} (no strict degree required)"
    elif cand_rank >= req_rank:
        base = 88.0 if cand_rank == req_rank else 92.0
        edu_note = f"{EDUCATION_LABEL[resume.education_level]} meets {EDUCATION_LABEL[jd.required_education]}"
    elif cand_rank == req_rank - 1:
        base = 58.0
        edu_note = f"{EDUCATION_LABEL[resume.education_level]} (1 tier below {EDUCATION_LABEL[jd.required_education]})"
    else:
        base = 30.0
        edu_note = f"{EDUCATION_LABEL[resume.education_level]} (below {EDUCATION_LABEL[jd.required_education]})"

    field_bonus = 0.0
    if jd.education_fields and resume.education_fields:
        if set(jd.education_fields) & set(resume.education_fields):
            field_bonus = 8.0
            edu_note += ", relevant field"

    cert_bonus = 0.0
    matched_certs = set(jd.certifications) & set(resume.certifications)
    if matched_certs:
        cert_bonus = min(12.0, len(matched_certs) * 8.0)
        edu_note += f", {len(matched_certs)} target cert(s)"
    elif resume.certifications:
        cert_bonus = min(8.0, len(resume.certifications) * 4.0)
        edu_note += f", {len(resume.certifications)} cert(s)"

    final = round(max(0.0, min(100.0, base + field_bonus + cert_bonus)), 1)
    return final, edu_note + "."


def _score_quality(resume: ParsedResume) -> tuple[float, str]:
    metrics_pts = min(35.0, len(resume.quantified_metrics) * 7.5)
    verbs_pts = min(25.0, resume.action_verb_count * 2.5)
    core_sections = {"summary", "skills", "experience", "projects", "education"}
    present_sections = len(core_sections & set(resume.sections.keys()))
    structure_pts = min(25.0, present_sections * 5.0)
    contact_pts = 0.0
    if resume.contact.email:
        contact_pts += 5.0
    if resume.contact.phone:
        contact_pts += 3.0
    if resume.contact.linkedin:
        contact_pts += 3.5
    if resume.contact.github or resume.contact.portfolio:
        contact_pts += 3.5
    score = round(max(0.0, min(100.0, metrics_pts + verbs_pts + structure_pts + contact_pts)), 1)
    detail = (
        f"{len(resume.quantified_metrics)} quantified metric(s), "
        f"{resume.action_verb_count} action verbs, {present_sections}/5 core sections."
    )
    return score, detail


# ---------------------------------------------------------------------------
# Explainability Helpers
# ---------------------------------------------------------------------------


def _extract_evidence(
    resume: ParsedResume, target_skills: list[str], limit: int = 5
) -> list[EvidenceSnippet]:
    if not target_skills and not resume.quantified_metrics:
        return []

    alias_map: dict[str, list[str]] = {sk: get_skill_aliases(sk) for sk in target_skills}
    ordered_sections = [
        "experience",
        "projects",
        "summary",
        "skills",
        "certifications",
        "education",
        "other",
    ]
    candidates: list[tuple[int, EvidenceSnippet]] = []
    seen_norm: set[str] = set()

    for sec in ordered_sections:
        block = resume.sections.get(sec, "")
        if not block:
            continue
        # Rejoin soft-wrapped PDF lines before splitting into bullets/sentences
        unwrapped = re.sub(r"\n(?![•\-*\u2022]|[A-Z][A-Za-z &/\-]{2,26}:)", " ", block)
        unwrapped = re.sub(r"[ \t]{2,}", " ", unwrapped)
        # Split into bullet lines / sentences
        raw_lines = re.split(r"(?:\n+|(?<=[.!?])\s+)", unwrapped)
        for line in raw_lines:
            cleaned = re.sub(r"^[•\-*\s]+", "", line).strip()
            if len(cleaned) < 28 or len(cleaned) > 260:
                continue
            key = re.sub(r"\W+", " ", cleaned.lower()).strip()[:80]
            if key in seen_norm:
                continue
            low = cleaned.lower()
            hits: list[str] = []
            for sk, aliases in alias_map.items():
                if any(re.search(rf"(?<![a-z0-9]){re.escape(al)}(?![a-z0-9])", low) for al in aliases):
                    hits.append(sk)
            has_metric = bool(re.search(r"(?:\d+%|\$\d|\d+(?:\.\d+)?x\b)", cleaned, re.I))
            if not hits and not (sec in {"experience", "projects"} and has_metric):
                continue
            seen_norm.add(key)
            sec_bonus = 2 if sec == "experience" else 1 if sec == "projects" else 0
            metric_bonus = 2 if has_metric else 0
            priority = len(hits) * 3 + sec_bonus + metric_bonus
            candidates.append(
                (
                    priority,
                    EvidenceSnippet(section=sec.title(), text=cleaned, matched_terms=hits[:8]),
                )
            )

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [snip for _, snip in candidates[:limit]]


def _verdict_for_score(score: float) -> VerdictTier:
    if score >= 78.0:
        return VerdictTier.STRONG
    if score >= 60.0:
        return VerdictTier.GOOD
    if score >= 42.0:
        return VerdictTier.POTENTIAL
    return VerdictTier.LOW


def _build_flags(
    resume: ParsedResume,
    jd: JDAnalysis,
    missing_req: list[str],
) -> list[str]:
    flags: list[str] = []
    if resume.is_duplicate_of:
        flags.append(f"Duplicate of {resume.is_duplicate_of}")
    if missing_req:
        shown = ", ".join(missing_req[:4])
        extra = f" (+{len(missing_req) - 4} more)" if len(missing_req) > 4 else ""
        flags.append(f"Missing {len(missing_req)} required skill(s): {shown}{extra}")
    if jd.min_years_experience and resume.years_experience is not None:
        if resume.years_experience + 0.3 < jd.min_years_experience:
            flags.append(
                f"Below target experience ({resume.years_experience:.1f} vs {jd.min_years_experience:.0f}+ yrs)"
            )
    elif jd.min_years_experience and resume.years_experience is None:
        flags.append("Experience duration not clearly stated")
    for w in resume.parse_warnings:
        if "Duplicate content" not in w:
            flags.append(w)
    return flags


def _compose_summary(
    verdict: VerdictTier,
    resume: ParsedResume,
    jd: JDAnalysis,
    matched_req: list[str],
    missing_req: list[str],
) -> str:
    bits: list[str] = []
    if jd.required_skills:
        bits.append(f"{len(matched_req)}/{len(jd.required_skills)} required skills")
    if resume.years_experience is not None:
        bits.append(f"{resume.years_experience:.1f} yrs exp")
    if resume.quantified_metrics:
        bits.append(f"{len(resume.quantified_metrics)} quantified wins")
    if missing_req:
        bits.append(f"gaps: {', '.join(missing_req[:2])}")
    core = "; ".join(bits) if bits else f"{resume.word_count} words parsed"
    return f"{verdict.value} — {core}."


def _combine_signals(
    raw_signals: list[tuple[str, float, str]], weights: ScoringWeights
) -> tuple[float, list[SignalScore]]:
    norm = weights.normalized()
    pct = weights.normalized_percentages()
    total = 0.0
    items: list[SignalScore] = []
    for key, raw, detail in raw_signals:
        wp = round(raw * norm[key], 2)
        total += wp
        items.append(
            SignalScore(
                key=key,
                label=SIGNAL_LABELS[key],
                raw_score=round(raw, 1),
                weight_pct=pct[key],
                weighted_points=wp,
                detail=detail,
            )
        )
    return round(max(0.0, min(100.0, total)), 1), items


# ---------------------------------------------------------------------------
# Public Ranking & Re-Scoring Functions
# ---------------------------------------------------------------------------


def rank_resumes(
    jd: JDAnalysis,
    resumes: list[ParsedResume],
    weights: ScoringWeights | None = None,
) -> list[RankedCandidate]:
    """Score and rank parsed resumes against an analyzed Job Description."""
    if not resumes:
        return []
    w = weights or ScoringWeights()
    sims = _batch_tfidf_similarities(jd.raw_text, resumes)

    scored: list[RankedCandidate] = []
    for idx, (res, (full_cos, core_cos)) in enumerate(zip(resumes, sims, strict=False)):
        sk_score, sk_detail, m_req, miss_req, m_pref, miss_pref, bonus = _score_skills(res, jd)
        sim_score, sim_detail = _score_similarity(res, jd, full_cos, core_cos)
        exp_score, exp_detail = _score_experience(res, jd)
        edu_score, edu_detail = _score_education(res, jd)
        qual_score, qual_detail = _score_quality(res)

        # Soft relevance damping prevents totally unrelated professions (e.g., Sales vs Engineering)
        # from scoring mid-40s purely off unrelated degree/years when skills & context are near zero.
        relevance_signal = max(sk_score, sim_score)
        if relevance_signal < 32.0:
            damping = 0.28 + 0.72 * (relevance_signal / 32.0)
            exp_score = round(exp_score * damping, 1)
            edu_score = round(edu_score * damping, 1)
            exp_detail = f"{exp_detail} (domain-adjusted)"
            edu_detail = f"{edu_detail} (domain-adjusted)"

        total, signals = _combine_signals(
            [
                ("skills", sk_score, sk_detail),
                ("similarity", sim_score, sim_detail),
                ("experience", exp_score, exp_detail),
                ("education", edu_score, edu_detail),
                ("quality", qual_score, qual_detail),
            ],
            w,
        )
        verdict = _verdict_for_score(total)
        evidence = _extract_evidence(res, m_req + m_pref, limit=5)
        flags = _build_flags(res, jd, miss_req)
        summary = _compose_summary(verdict, res, jd, m_req, miss_req)

        scored.append(
            RankedCandidate(
                id=uuid.uuid4().hex[:12],
                rank=idx + 1,
                filename=res.filename,
                candidate_name=res.candidate_name,
                blind_label=f"Candidate {idx + 1:02d}",
                score=total,
                verdict=verdict,
                signals=signals,
                matched_required_skills=m_req,
                missing_required_skills=miss_req,
                matched_preferred_skills=m_pref,
                missing_preferred_skills=miss_pref,
                bonus_skills=bonus,
                evidence=evidence,
                flags=flags,
                summary_line=summary,
                status=CandidateStatus.NEW,
                notes="",
                profile=res,
            )
        )

    scored.sort(key=lambda c: (-c.score, -len(c.matched_required_skills), c.candidate_name.lower()))
    for rank_i, cand in enumerate(scored, start=1):
        cand.rank = rank_i
        cand.blind_label = f"Candidate #{rank_i:02d}"
    return scored


def rescore_candidates(
    candidates: list[RankedCandidate],
    jd: JDAnalysis,
    weights: ScoringWeights,
) -> list[RankedCandidate]:
    """Re-weight and re-rank existing candidates instantaneously without re-parsing."""
    for cand in candidates:
        raw_signals = [(sig.key, sig.raw_score, sig.detail) for sig in cand.signals]
        total, updated_signals = _combine_signals(raw_signals, weights)
        cand.score = total
        cand.signals = updated_signals
        cand.verdict = _verdict_for_score(total)
        cand.summary_line = _compose_summary(
            cand.verdict,
            cand.profile,
            jd,
            cand.matched_required_skills,
            cand.missing_required_skills,
        )

    candidates.sort(key=lambda c: (-c.score, -len(c.matched_required_skills), c.candidate_name.lower()))
    for rank_i, cand in enumerate(candidates, start=1):
        cand.rank = rank_i
        cand.blind_label = f"Candidate #{rank_i:02d}"
    return candidates


def compute_analytics(candidates: list[RankedCandidate], jd: JDAnalysis) -> ScreeningAnalytics:
    """Generate aggregate dashboard statistics, histogram, skill gaps, and coverage matrix."""
    if not candidates:
        return ScreeningAnalytics(
            total_candidates=0,
            strong_matches=0,
            good_fits=0,
            potential_matches=0,
            low_matches=0,
            avg_score=0.0,
            median_score=0.0,
            top_score=0.0,
        )

    scores = [c.score for c in candidates]
    strong = sum(1 for c in candidates if c.verdict == VerdictTier.STRONG)
    good = sum(1 for c in candidates if c.verdict == VerdictTier.GOOD)
    potential = sum(1 for c in candidates if c.verdict == VerdictTier.POTENTIAL)
    low = sum(1 for c in candidates if c.verdict == VerdictTier.LOW)

    # 5 histogram bins
    bins = [
        ("0–19", 0, 20),
        ("20–39", 20, 40),
        ("40–59", 40, 60),
        ("60–79", 60, 80),
        ("80–100", 80, 101),
    ]
    histogram = [
        {
            "label": label,
            "count": sum(1 for s in scores if lo <= s < hi),
        }
        for label, lo, hi in bins
    ]

    # Skill gaps across candidate pool
    total = len(candidates)
    target_skills = list(dict.fromkeys(jd.required_skills + jd.preferred_skills))
    req_set = set(jd.required_skills)
    skill_gaps = []
    for sk in target_skills:
        matched_cnt = sum(1 for c in candidates if sk in c.profile.skills)
        skill_gaps.append(
            {
                "skill": sk,
                "required": sk in req_set,
                "matched": matched_cnt,
                "missing": total - matched_cnt,
                "coverage_pct": round((matched_cnt / total) * 100.0, 1),
            }
        )
    skill_gaps.sort(key=lambda x: (not x["required"], x["coverage_pct"], x["skill"]))

    # Heatmap matrix: top 12 skills x top 12 candidates
    matrix_skills = [g["skill"] for g in skill_gaps[:12]]
    matrix_candidates = candidates[:12]
    matrix = {
        "skills": [{"name": s, "required": s in req_set} for s in matrix_skills],
        "rows": [
            {
                "id": c.id,
                "rank": c.rank,
                "name": c.candidate_name,
                "blind_label": c.blind_label,
                "score": c.score,
                "cells": [1 if s in c.profile.skills else 0 for s in matrix_skills],
            }
            for c in matrix_candidates
        ],
    }

    # Signal averages
    sig_buckets: dict[str, list[float]] = {k: [] for k in SIGNAL_LABELS}
    for c in candidates:
        for sig in c.signals:
            sig_buckets.setdefault(sig.key, []).append(sig.raw_score)
    sig_avgs = {
        k: round(float(np.mean(vals)), 1) if vals else 0.0 for k, vals in sig_buckets.items()
    }

    status_counts = {st.value: 0 for st in CandidateStatus}
    for c in candidates:
        status_counts[c.status.value] = status_counts.get(c.status.value, 0) + 1

    return ScreeningAnalytics(
        total_candidates=total,
        strong_matches=strong,
        good_fits=good,
        potential_matches=potential,
        low_matches=low,
        avg_score=round(float(statistics.mean(scores)), 1),
        median_score=round(float(statistics.median(scores)), 1),
        top_score=round(max(scores), 1),
        score_histogram=histogram,
        skill_gaps=skill_gaps[:14],
        skill_matrix=matrix,
        signal_averages=sig_avgs,
        status_counts=status_counts,
    )


# ---------------------------------------------------------------------------
# Blind Screening Redaction (Non-Destructive View Transform)
# ---------------------------------------------------------------------------


def redact_text_for_blind_mode(text: str, cand: RankedCandidate) -> str:
    """Mask PII (email, URLs, phone, location, name) from free text in safe order."""
    out = text
    # Mask structured tokens FIRST so name replacement never breaks email/URL regexes
    out = EMAIL_RE.sub("[REDACTED EMAIL]", out)
    out = LINKEDIN_RE.sub("[REDACTED PROFILE]", out)
    out = GITHUB_RE.sub("[REDACTED REPO]", out)
    out = URL_RE.sub("[REDACTED URL]", out)
    out = PHONE_RE.sub("[REDACTED PHONE]", out)
    if cand.profile.contact.location:
        out = re.sub(re.escape(cand.profile.contact.location), "[REDACTED LOCATION]", out, flags=re.I)
    # Mask full name & individual name parts (>= 3 chars) LAST
    name = cand.candidate_name.strip()
    if name and name.lower() != "unknown candidate":
        out = re.sub(re.escape(name), "[REDACTED NAME]", out, flags=re.I)
        for token in name.split():
            if len(token) >= 3:
                out = re.sub(rf"\b{re.escape(token)}\b", "[REDACTED]", out, flags=re.I)
    return out
