"""Optional Gemini AI executive candidate brief generator with offline fallback."""

from __future__ import annotations

from app.core.config import settings
from app.core.schemas import EDUCATION_LABEL, JDAnalysis, RankedCandidate
from app.services.ranker import redact_text_for_blind_mode


def generate_candidate_brief(
    candidate: RankedCandidate,
    jd: JDAnalysis,
    *,
    blind_mode: bool = False,
) -> tuple[str, str]:
    """Return (brief_text, provider) where provider is 'gemini' or 'local-rules'."""
    name = candidate.blind_label if blind_mode else candidate.candidate_name
    matched_req = ", ".join(candidate.matched_required_skills) or "None"
    missing_req = ", ".join(candidate.missing_required_skills) or "None"
    matched_pref = ", ".join(candidate.matched_preferred_skills) or "None"
    exp = (
        f"{candidate.profile.years_experience:.1f} years"
        if candidate.profile.years_experience is not None
        else "unspecified"
    )
    edu = EDUCATION_LABEL[candidate.profile.education_level]

    if settings.ai_enabled:
        try:
            from google import genai

            excerpt = candidate.profile.raw_text[:3000]
            if blind_mode:
                excerpt = redact_text_for_blind_mode(excerpt, candidate)
            prompt = (
                "Write a concise, objective recruiter brief (4-5 crisp bullet points) "
                "evaluating this candidate against the job description. Include: "
                "1) Overall fit, 2) Top strengths, 3) Skill/experience gaps, 4) One targeted interview question. "
                "Do not speculate on demographics or protected attributes.\n\n"
                f"Role: {jd.title}\n"
                f"Candidate: {name}\n"
                f"Composite Score: {candidate.score}/100 ({candidate.verdict.value})\n"
                f"Matched Required Skills: {matched_req}\n"
                f"Missing Required Skills: {missing_req}\n"
                f"Matched Preferred Skills: {matched_pref}\n"
                f"Experience: {exp} | Education: {edu}\n\n"
                f"Resume Excerpt:\n{excerpt}"
            )
            client = genai.Client(api_key=settings.gemini_api_key)
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
            )
            if getattr(resp, "text", None):
                return resp.text.strip(), "gemini"
        except Exception:
            pass

    # Deterministic offline executive brief (works with zero API keys)
    top_ev = candidate.evidence[0].text if candidate.evidence else "No high-signal quote extracted."
    if blind_mode and candidate.evidence:
        top_ev = redact_text_for_blind_mode(top_ev, candidate)
    focus_gap = candidate.missing_required_skills[0] if candidate.missing_required_skills else None
    question = (
        f"Can you share a production project where you used or learned something adjacent to {focus_gap}, and how you would ramp up quickly?"
        if focus_gap
        else f"Walk us through your highest-impact {jd.title} decision and how you measured its outcome."
    )
    lines = [
        f"• Overall Fit: {candidate.verdict.value} ({candidate.score:.1f}/100) for {jd.title} — {exp} experience, {edu}.",
        f"• Core Strengths: Matches {len(candidate.matched_required_skills)}/{len(jd.required_skills) or len(candidate.matched_required_skills)} required skills ({matched_req}).",
        f"• Notable Evidence: \"{top_ev}\"",
        f"• Key Gaps: {missing_req if candidate.missing_required_skills else 'No required skill gaps detected.'}",
        f"• Suggested Interview Probe: {question}",
    ]
    return "\n".join(lines), "local-rules"
