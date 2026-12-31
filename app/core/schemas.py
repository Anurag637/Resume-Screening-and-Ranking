"""Pydantic v2 domain models for TalentRank Pro (RSARS v2)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class CandidateStatus(StrEnum):
    NEW = "new"
    SHORTLISTED = "shortlisted"
    INTERVIEW = "interview"
    REJECTED = "rejected"


class VerdictTier(StrEnum):
    STRONG = "Strong Match"
    GOOD = "Good Fit"
    POTENTIAL = "Potential"
    LOW = "Low Match"


class EducationLevel(StrEnum):
    NONE = "none"
    DIPLOMA = "diploma"
    ASSOCIATE = "associate"
    BACHELOR = "bachelor"
    MASTER = "master"
    PHD = "phd"


EDUCATION_RANK: dict[EducationLevel, int] = {
    EducationLevel.NONE: 0,
    EducationLevel.DIPLOMA: 1,
    EducationLevel.ASSOCIATE: 2,
    EducationLevel.BACHELOR: 3,
    EducationLevel.MASTER: 4,
    EducationLevel.PHD: 5,
}

EDUCATION_LABEL: dict[EducationLevel, str] = {
    EducationLevel.NONE: "Not specified",
    EducationLevel.DIPLOMA: "Diploma / Certificate",
    EducationLevel.ASSOCIATE: "Associate Degree",
    EducationLevel.BACHELOR: "Bachelor's Degree",
    EducationLevel.MASTER: "Master's Degree",
    EducationLevel.PHD: "Doctorate / PhD",
}


class ScoringWeights(BaseModel):
    """Relative weights for the 5-signal ranking engine (auto-normalized)."""

    skills: float = Field(default=40.0, ge=0.0, le=100.0)
    similarity: float = Field(default=25.0, ge=0.0, le=100.0)
    experience: float = Field(default=15.0, ge=0.0, le=100.0)
    education: float = Field(default=10.0, ge=0.0, le=100.0)
    quality: float = Field(default=10.0, ge=0.0, le=100.0)

    def normalized(self) -> dict[str, float]:
        raw = {
            "skills": float(self.skills),
            "similarity": float(self.similarity),
            "experience": float(self.experience),
            "education": float(self.education),
            "quality": float(self.quality),
        }
        total = sum(raw.values())
        if total <= 0.0:
            return {
                "skills": 0.40,
                "similarity": 0.25,
                "experience": 0.15,
                "education": 0.10,
                "quality": 0.10,
            }
        return {k: v / total for k, v in raw.items()}

    def normalized_percentages(self) -> dict[str, float]:
        return {k: round(v * 100.0, 1) for k, v in self.normalized().items()}


WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "balanced": {"skills": 40, "similarity": 25, "experience": 15, "education": 10, "quality": 10},
    "skills_first": {"skills": 55, "similarity": 20, "experience": 12, "education": 5, "quality": 8},
    "experience_first": {
        "skills": 28,
        "similarity": 22,
        "experience": 35,
        "education": 7,
        "quality": 8,
    },
    "academic": {"skills": 25, "similarity": 22, "experience": 10, "education": 33, "quality": 10},
}


class ContactInfo(BaseModel):
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None
    urls: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    filename: str
    file_type: str
    size_bytes: int = 0
    content_hash: str
    raw_text: str
    word_count: int = 0
    page_count: int = 1
    candidate_name: str = "Unknown Candidate"
    contact: ContactInfo = Field(default_factory=ContactInfo)
    sections: dict[str, str] = Field(default_factory=dict)
    years_experience: float | None = None
    experience_ranges: list[tuple[int, int]] = Field(default_factory=list)
    education_level: EducationLevel = EducationLevel.NONE
    education_fields: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    skill_categories: dict[str, list[str]] = Field(default_factory=dict)
    quantified_metrics: list[str] = Field(default_factory=list)
    action_verb_count: int = 0
    parse_warnings: list[str] = Field(default_factory=list)
    parser_used: str = "unknown"
    is_duplicate_of: str | None = None


class ParseFailure(BaseModel):
    filename: str
    error: str
    code: str = "parse_error"


class JDAnalysis(BaseModel):
    title: str = "Untitled Role"
    raw_text: str
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    all_skills: list[str] = Field(default_factory=list)
    skill_categories: dict[str, list[str]] = Field(default_factory=dict)
    min_years_experience: float | None = None
    required_education: EducationLevel = EducationLevel.NONE
    education_fields: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    word_count: int = 0


class SignalScore(BaseModel):
    key: str
    label: str
    raw_score: float = Field(ge=0.0, le=100.0)
    weight_pct: float = Field(ge=0.0, le=100.0)
    weighted_points: float = Field(ge=0.0, le=100.0)
    detail: str


class EvidenceSnippet(BaseModel):
    section: str
    text: str
    matched_terms: list[str] = Field(default_factory=list)


class RankedCandidate(BaseModel):
    id: str
    rank: int
    filename: str
    candidate_name: str
    blind_label: str
    score: float = Field(ge=0.0, le=100.0)
    verdict: VerdictTier
    signals: list[SignalScore] = Field(default_factory=list)
    matched_required_skills: list[str] = Field(default_factory=list)
    missing_required_skills: list[str] = Field(default_factory=list)
    matched_preferred_skills: list[str] = Field(default_factory=list)
    missing_preferred_skills: list[str] = Field(default_factory=list)
    bonus_skills: list[str] = Field(default_factory=list)
    evidence: list[EvidenceSnippet] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    summary_line: str = ""
    status: CandidateStatus = CandidateStatus.NEW
    notes: str = ""
    ai_brief: str | None = None
    profile: ParsedResume


class ScreeningRunSummary(BaseModel):
    id: str
    title: str
    job_title: str
    created_at: str
    updated_at: str
    candidate_count: int
    strong_count: int
    shortlisted_count: int
    avg_score: float
    top_score: float
    top_candidate: str
    blind_mode: bool = False
    weights: ScoringWeights = Field(default_factory=ScoringWeights)


class ScreeningAnalytics(BaseModel):
    total_candidates: int
    strong_matches: int
    good_fits: int
    potential_matches: int
    low_matches: int
    avg_score: float
    median_score: float
    top_score: float
    score_histogram: list[dict[str, Any]] = Field(default_factory=list)
    skill_gaps: list[dict[str, Any]] = Field(default_factory=list)
    skill_matrix: dict[str, Any] = Field(default_factory=dict)
    signal_averages: dict[str, float] = Field(default_factory=dict)
    status_counts: dict[str, int] = Field(default_factory=dict)


class ScreeningRun(BaseModel):
    id: str
    title: str
    job_title: str
    job_description: str
    jd_analysis: JDAnalysis
    weights: ScoringWeights
    blind_mode: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    candidates: list[RankedCandidate] = Field(default_factory=list)
    failed_files: list[ParseFailure] = Field(default_factory=list)
    analytics: ScreeningAnalytics | None = None


class JobTemplate(BaseModel):
    id: str
    title: str
    department: str = "Engineering"
    level: str = "Mid-Senior"
    description: str
    default_weights: ScoringWeights = Field(default_factory=ScoringWeights)
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class JobTemplateCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    department: str = Field(default="Engineering", max_length=80)
    level: str = Field(default="Mid-Senior", max_length=60)
    description: str = Field(min_length=20, max_length=30_000)
    default_weights: ScoringWeights = Field(default_factory=ScoringWeights)


class CandidateUpdate(BaseModel):
    status: CandidateStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)


class RunUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=140)
    blind_mode: bool | None = None


class RescoreRequest(BaseModel):
    weights: ScoringWeights
    persist: bool = True


class SkillAnalyzeRequest(BaseModel):
    text: str = Field(default="", max_length=50_000)
    mode: str = Field(default="jd", pattern="^(jd|resume)$")
    title: str | None = None


class PastedResumeInput(BaseModel):
    name: str = Field(default="Pasted Resume", max_length=120)
    text: str = Field(min_length=1, max_length=250_000)

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()


# ---------------------------------------------------------------------------
# SaaS Multi-Tenant Auth, Team, Billing, API Keys & Audit Schemas
# ---------------------------------------------------------------------------


class UserRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    RECRUITER = "recruiter"
    VIEWER = "viewer"


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    workspace_name: str | None = Field(default=None, max_length=120)
    invite_token: str | None = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    workspace_name: str | None = Field(default=None, min_length=2, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class InviteCreateRequest(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    role: UserRole = UserRole.RECRUITER


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class CheckoutRequest(BaseModel):
    plan_id: str = Field(pattern="^(pro|enterprise)$")


class DevPlanSwitchRequest(BaseModel):
    plan_id: str = Field(pattern="^(free|pro|enterprise)$")


class AuthContext(BaseModel):
    user_id: str
    org_id: str
    email: str
    full_name: str
    role: str
    org_name: str
    org_slug: str
    plan_id: str
    auth_via: str = "session"

