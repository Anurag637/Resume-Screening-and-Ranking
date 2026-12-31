"""Resilient multi-format resume parser and deterministic profile extractor."""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime
from pathlib import Path

from app.core.config import settings
from app.core.schemas import (
    EDUCATION_RANK,
    ContactInfo,
    EducationLevel,
    ParsedResume,
    ParseFailure,
)

# ---------------------------------------------------------------------------
# Constants & Patterns
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?)?\d{3,5}[\s.\-]?\d{4,5}\b"
)
URL_RE = re.compile(r"https?://[^\s<>()\[\],\"']+", re.IGNORECASE)
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9\-_.]+/?", re.I)

HEADER_SKIP_WORDS = {
    "resume",
    "curriculum vitae",
    "cv",
    "profile",
    "summary",
    "objective",
    "contact",
    "personal details",
    "bio",
    "about",
    "about me",
    "page",
    "confidential",
}

SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "summary": (
        "summary",
        "professional summary",
        "executive summary",
        "profile",
        "about",
        "about me",
        "objective",
        "career objective",
        "career summary",
    ),
    "skills": (
        "skills",
        "technical skills",
        "core skills",
        "key skills",
        "core competencies",
        "competencies",
        "technologies",
        "tech stack",
        "tools & technologies",
        "tools and technologies",
        "skills & tools",
        "expertise",
        "technical expertise",
    ),
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "career history",
        "relevant experience",
        "work history",
        "internships",
        "internship experience",
        "positions held",
    ),
    "projects": (
        "projects",
        "key projects",
        "selected projects",
        "personal projects",
        "academic projects",
        "notable projects",
        "open source",
        "open-source projects",
    ),
    "education": (
        "education",
        "academic background",
        "academics",
        "qualifications",
        "academic qualifications",
        "education & training",
    ),
    "certifications": (
        "certifications",
        "certificates",
        "licenses",
        "licenses & certifications",
        "certifications & licenses",
        "professional certifications",
        "courses & certifications",
    ),
    "awards": (
        "awards",
        "honors",
        "honors & awards",
        "achievements",
        "accomplishments",
        "recognition",
        "publications",
        "awards & achievements",
    ),
}

# Build reverse lookup for fast heading matching
_HEADING_LOOKUP: dict[str, str] = {}
for _sec_key, _phrases in SECTION_ALIASES.items():
    for _phrase in _phrases:
        _HEADING_LOOKUP[_phrase] = _sec_key

MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

MONTH_TOKEN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
PRESENT_TOKEN = r"(?:present|current|now|till\s+date|to\s+date|ongoing)"
RANGE_DASH = r"[\-\u2010\u2011\u2012\u2013\u2014\u2212~to]+"

MONTH_YEAR_RANGE_RE = re.compile(
    rf"\b(?P<m1>{MONTH_TOKEN})\.?\s+'?(?P<y1>\d{{2,4}})\s*(?:{RANGE_DASH}|to)\s*"
    rf"(?:(?P<m2>{MONTH_TOKEN})\.?\s+'?(?P<y2>\d{{2,4}})|(?P<p>{PRESENT_TOKEN}))\b",
    re.IGNORECASE,
)
NUM_MONTH_YEAR_RANGE_RE = re.compile(
    rf"\b(?P<m1>0?[1-9]|1[0-2])[\/\-](?P<y1>(?:19|20)\d{{2}})\s*(?:{RANGE_DASH}|to)\s*"
    rf"(?:(?P<m2>0?[1-9]|1[0-2])[\/\-](?P<y2>(?:19|20)\d{{2}})|(?P<p>{PRESENT_TOKEN}))\b",
    re.IGNORECASE,
)
YEAR_ONLY_RANGE_RE = re.compile(
    rf"\b(?P<y1>(?:19|20)\d{{2}})\s*(?:[\-\u2013\u2014]|to)\s*"
    rf"(?:(?P<y2>(?:19|20)\d{{2}})|(?P<p>{PRESENT_TOKEN}))\b",
    re.IGNORECASE,
)
EXPLICIT_YEARS_RE = re.compile(
    r"\b(\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:hands-on\s+|industry\s+|professional\s+|relevant\s+|total\s+)?experience\b",
    re.IGNORECASE,
)

EDUCATION_PATTERNS: list[tuple[EducationLevel, re.Pattern[str]]] = [
    (
        EducationLevel.PHD,
        re.compile(r"\b(?:ph\.?\s*d\.?|doctorate|doctor of philosophy|d\.?phil\.?)\b", re.I),
    ),
    (
        EducationLevel.MASTER,
        re.compile(
            r"\b(?:m\.?\s*s\.?|m\.?\s*sc\.?|m\.?\s*tech\.?|m\.?\s*e\.?|m\.?\s*eng\.?|"
            r"mba|m\.?\s*b\.?\s*a\.?|mca|master(?:'s)?\s+(?:of|in|degree)|masters\s+(?:in|of)|post\s*graduate\s+degree)\b",
            re.I,
        ),
    ),
    (
        EducationLevel.BACHELOR,
        re.compile(
            r"\b(?:b\.?\s*s\.?|b\.?\s*sc\.?|b\.?\s*tech\.?|b\.?\s*e\.?|b\.?\s*eng\.?|"
            r"b\.?\s*a\.?|b\.?\s*com\.?|bca|bachelor(?:'s)?\s+(?:of|in|degree)|undergraduate\s+degree)\b",
            re.I,
        ),
    ),
    (
        EducationLevel.ASSOCIATE,
        re.compile(r"\b(?:associate(?:'s)?\s+degree|a\.?\s*s\.?\s+in|a\.?\s*a\.?\s+in)\b", re.I),
    ),
    (
        EducationLevel.DIPLOMA,
        re.compile(r"\b(?:diploma|pg\s*diploma|polytechnic|bootcamp\s+certificate)\b", re.I),
    ),
]

EDUCATION_FIELDS: dict[str, re.Pattern[str]] = {
    "Computer Science": re.compile(r"\b(?:computer science|cs|software engineering|computing)\b", re.I),
    "Data Science & AI": re.compile(
        r"\b(?:data science|artificial intelligence|machine learning|analytics|ai\/ml|data analytics)\b",
        re.I,
    ),
    "Information Technology": re.compile(r"\b(?:information technology|information systems|it)\b", re.I),
    "Electrical & Electronics": re.compile(
        r"\b(?:electrical|electronics|ece|telecommunications|computer engineering)\b", re.I
    ),
    "Mathematics & Statistics": re.compile(r"\b(?:mathematics|statistics|applied math|physics)\b", re.I),
    "Business & Management": re.compile(
        r"\b(?:business administration|management|mba|economics|finance|marketing|product management)\b",
        re.I,
    ),
    "Design & HCI": re.compile(
        r"\b(?:human[\s\-]computer interaction|hci|interaction design|graphic design|industrial design)\b",
        re.I,
    ),
}

CERT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS Certified Solutions Architect", re.compile(r"\baws\s+certified\s+solutions\s+architect\b", re.I)),
    ("AWS Certified Developer", re.compile(r"\baws\s+certified\s+developer\b", re.I)),
    ("AWS Certified ML Specialty", re.compile(r"\baws\s+certified\s+machine\s+learning\b", re.I)),
    ("AWS Certified", re.compile(r"\baws\s+certified\b", re.I)),
    ("Google Cloud Professional", re.compile(r"\b(?:gcp|google\s+cloud)\s+(?:certified\s+)?professional\b", re.I)),
    ("Google Cloud Associate", re.compile(r"\b(?:gcp|google\s+cloud)\s+(?:certified\s+)?associate\b", re.I)),
    ("Microsoft Azure Certified", re.compile(r"\b(?:azure\s+certified|az-\d{3}|dp-\d{3}|ai-\d{3})\b", re.I)),
    ("CKA / CKAD (Kubernetes)", re.compile(r"\b(?:ckad?|certified\s+kubernetes)\b", re.I)),
    ("Terraform Associate", re.compile(r"\bterraform\s+(?:certified\s+)?associate\b", re.I)),
    ("PMP", re.compile(r"\b(?:pmp|project\s+management\s+professional)\b", re.I)),
    ("Certified ScrumMaster (CSM)", re.compile(r"\b(?:csm|certified\s+scrummaster|scrum\s+master\s+cert)\b", re.I)),
    ("PSPO", re.compile(r"\bpspo\b", re.I)),
    ("CISSP", re.compile(r"\bcissp\b", re.I)),
    ("CompTIA Security+", re.compile(r"\b(?:comptia\s+)?security\+", re.I)),
    ("TensorFlow Developer", re.compile(r"\btensorflow\s+developer\b", re.I)),
    ("Databricks Certified", re.compile(r"\bdatabricks\s+certified\b", re.I)),
    ("Snowflake SnowPro", re.compile(r"\bsnowpro\b", re.I)),
    ("Six Sigma", re.compile(r"\bsix\s+sigma\b", re.I)),
]

METRIC_RE = re.compile(
    r"(?:\$[\d,]+(?:\.\d+)?\s*[kmbKMB]?\+?|\b\d+(?:\.\d+)?\s*%(?:\s*(?:increase|decrease|reduction|growth|improvement|faster|less|more))?|\b\d+(?:\.\d+)?x\b|\b\d{1,3}(?:,\d{3})+\+?|\b\d+(?:\.\d+)?\s*(?:k|m|b)\+?\s*(?:users?|requests?|req\/s|rps|daily|monthly|downloads?|records?|rows?|customers?|events?))",
    re.IGNORECASE,
)

ACTION_VERBS = {
    "architected",
    "automated",
    "built",
    "created",
    "delivered",
    "deployed",
    "designed",
    "developed",
    "drove",
    "engineered",
    "established",
    "executed",
    "expanded",
    "grew",
    "implemented",
    "improved",
    "increased",
    "integrated",
    "launched",
    "led",
    "managed",
    "mentored",
    "migrated",
    "modernized",
    "optimized",
    "orchestrated",
    "owned",
    "pioneered",
    "reduced",
    "refactored",
    "scaled",
    "shipped",
    "spearheaded",
    "streamlined",
    "transformed",
}

LOCATION_HINT_RE = re.compile(
    r"\b([A-Z][a-zA-Z.\s]{1,22},\s*(?:[A-Z]{2}|India|USA|United States|UK|United Kingdom|Canada|Germany|Singapore|Remote|Bangalore|Bengaluru|Hyderabad|Mumbai|Delhi|Pune|Noida|Gurugram|Chennai|California|New York|Texas|Washington|London|Toronto|Berlin))\b"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def sanitize_filename(filename: str) -> str:
    """Keep only a safe display basename."""
    raw = Path(filename or "resume.txt").name
    cleaned = re.sub(r"[^\w.\- ()]", "_", raw).strip(" .")
    return cleaned or "resume.txt"


def compute_content_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.lower()).strip()
    return hashlib.sha256(normalized.encode("utf-8", errors="ignore")).hexdigest()[:20]


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    # Normalize common PDF bullet characters
    text = re.sub(r"[\u2022\u25aa\u25cf\u25e6\uf0b7]", "• ", text)
    # Collapse excessive blank lines while preserving section breaks
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalize_year(y_str: str) -> int:
    y = int(y_str)
    if y < 100:
        return 2000 + y if y <= 35 else 1900 + y
    return y


def _current_year_month() -> int:
    now = datetime.now()
    return now.year * 12 + now.month


# ---------------------------------------------------------------------------
# Low-level File Extractors
# ---------------------------------------------------------------------------


def _extract_pdf(content: bytes) -> tuple[str, int, list[str], str, list[str]]:
    """Return (text, page_count, embedded_urls, parser_used, warnings)."""
    warnings: list[str] = []
    urls: list[str] = []

    # Primary: PyMuPDF
    try:
        import pymupdf as fitz

        doc = fitz.open(stream=content, filetype="pdf")
        try:
            if doc.is_encrypted:
                if not doc.authenticate(""):
                    raise ValueError("PDF is password-protected / encrypted.")
            page_texts: list[str] = []
            image_count = 0
            for page in doc:
                page_texts.append(page.get_text("text", sort=False) or "")
                image_count += len(page.get_images(full=False))
                for link in page.get_links() or []:
                    uri = link.get("uri")
                    if uri:
                        urls.append(str(uri).strip())
            full_text = "\n\n".join(t.strip() for t in page_texts if t.strip())
            page_count = max(1, len(doc))
            if len(full_text.strip()) < 40 and image_count > 0:
                warnings.append(
                    "PDF appears scanned or image-based; very little selectable text was extracted."
                )
            return full_text, page_count, _dedup_preserve(urls), "pymupdf", warnings
        finally:
            doc.close()
    except ValueError:
        raise
    except Exception as exc:
        warnings.append(f"PyMuPDF fallback triggered: {type(exc).__name__}")

    # Fallback: pypdf
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        if not reader.decrypt(""):
            raise ValueError("PDF is password-protected / encrypted.")
    pages: list[str] = []
    for page in reader.pages:
        pages.append(page.extract_text() or "")
        annots = page.get("/Annots") or []
        for annot in annots:
            try:
                obj = annot.get_object()
                action = obj.get("/A")
                if action and "/URI" in action:
                    urls.append(str(action["/URI"]).strip())
            except Exception:
                continue
    full_text = "\n\n".join(p.strip() for p in pages if p.strip())
    return full_text, max(1, len(reader.pages)), _dedup_preserve(urls), "pypdf", warnings


def _extract_docx(content: bytes) -> tuple[str, int, list[str], str, list[str]]:
    """Extract DOCX headers, body paragraphs & tables in document order, footers, and hyperlinks."""
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(io.BytesIO(content))
    parts: list[str] = []
    urls: list[str] = []
    warnings: list[str] = []

    # Collect embedded hyperlink relationship targets
    try:
        for rel in doc.part.rels.values():
            if rel.reltype.endswith("/hyperlink") and getattr(rel, "target_ref", None):
                urls.append(str(rel.target_ref).strip())
    except Exception:
        pass

    # Headers
    for sec in doc.sections:
        for p in sec.header.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())

    # Body elements in true XML reading order (paragraphs + tables)
    def _iter_table(tbl: Table) -> list[str]:
        rows_out: list[str] = []
        for row in tbl.rows:
            seen_tc = set()
            cells_text: list[str] = []
            for cell in row.cells:
                tc_id = id(cell._tc)
                if tc_id in seen_tc:
                    continue
                seen_tc.add(tc_id)
                cell_lines = [p.text.strip() for p in cell.paragraphs if p.text.strip()]
                if cell_lines:
                    cells_text.append(" | ".join(cell_lines))
            if cells_text:
                rows_out.append("  |  ".join(cells_text))
        return rows_out

    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            para = Paragraph(child, doc)
            if para.text.strip():
                parts.append(para.text.strip())
        elif child.tag == qn("w:tbl"):
            tbl = Table(child, doc)
            parts.extend(_iter_table(tbl))

    # Footers
    for sec in doc.sections:
        for p in sec.footer.paragraphs:
            if p.text.strip():
                parts.append(p.text.strip())

    full_text = "\n".join(_dedup_adjacent(parts))
    page_estimate = max(1, round(len(full_text.split()) / 450))
    return full_text, page_estimate, _dedup_preserve(urls), "python-docx", warnings


def _extract_plain(content: bytes) -> tuple[str, int, list[str], str, list[str]]:
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            text = content.decode(encoding)
            page_estimate = max(1, round(len(text.split()) / 450))
            return text, page_estimate, [], f"text/{encoding}", []
        except UnicodeDecodeError:
            continue
    raise ValueError("Unable to decode text file encoding.")


def _dedup_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().rstrip("/").lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _dedup_adjacent(lines: list[str]) -> list[str]:
    out: list[str] = []
    prev = None
    for line in lines:
        if line != prev:
            out.append(line)
        prev = line
    return out


# ---------------------------------------------------------------------------
# Deterministic Profile Extraction
# ---------------------------------------------------------------------------


def extract_contact_info(text: str, embedded_urls: list[str] | None = None) -> ContactInfo:
    email_match = EMAIL_RE.search(text)
    email = email_match.group(0) if email_match else None

    phone = None
    for m in PHONE_RE.finditer(text):
        candidate = m.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        # Skip plain year ranges (e.g., 2020-2024) and short numbers
        if 10 <= len(digits) <= 15 and not re.match(r"^(19|20)\d{2}[\s\-]+(19|20)\d{2}$", candidate):
            phone = candidate
            break

    all_urls = list(embedded_urls or []) + URL_RE.findall(text)
    all_urls = _dedup_preserve(all_urls)

    linkedin = None
    github = None
    portfolio = None

    li_match = LINKEDIN_RE.search(text)
    if li_match:
        linkedin = li_match.group(0)
    gh_match = GITHUB_RE.search(text)
    if gh_match:
        github = gh_match.group(0)

    for u in all_urls:
        ul = u.lower()
        if ul.startswith("mailto:") or ul.startswith("tel:"):
            continue
        if not linkedin and "linkedin.com/in/" in ul:
            linkedin = u
        elif not github and "github.com/" in ul:
            github = u
        elif (
            not portfolio
            and "linkedin.com" not in ul
            and "github.com" not in ul
            and "schemas." not in ul
        ):
            portfolio = u

    # Location heuristic restricted to top header lines
    top_chunk = "\n".join(text.splitlines()[:8])
    loc_match = LOCATION_HINT_RE.search(top_chunk)
    location = loc_match.group(1).strip() if loc_match else None

    clean_urls = [
        u for u in all_urls if not u.lower().startswith(("mailto:", "tel:")) and "schemas." not in u.lower()
    ][:8]

    return ContactInfo(
        email=email,
        phone=phone,
        location=location,
        linkedin=linkedin,
        github=github,
        portfolio=portfolio,
        urls=clean_urls,
    )


def extract_candidate_name(text: str, filename: str) -> str:
    """Heuristically extract candidate name from top lines, else filename stem."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:8]
    for raw_line in lines:
        # Take left segment if header uses pipes/bullets (e.g., "Aarav Sharma | Senior Engineer")
        line = re.split(r"[|•·—–]| {3,}", raw_line)[0].strip()
        line = re.sub(r"^#+\s*", "", line).strip()
        if not line or len(line) > 48:
            continue
        low = line.lower().rstrip(":")
        if low in HEADER_SKIP_WORDS or low in _HEADING_LOOKUP:
            continue
        if any(ch in line for ch in ("@", "/", "\\", ":", ";")):
            continue
        if re.search(r"\d", line):
            continue
        words = line.split()
        if not (2 <= len(words) <= 4):
            continue
        if not all(re.match(r"^[A-Za-z][A-Za-z'.\-]*$", w) for w in words):
            continue
        # Reject full sentences ending in a period (allow single-letter initials like "M.")
        if words[-1].endswith(".") and len(words[-1]) > 2:
            continue
        # Reject lines that look like generic job titles or resume sentences
        title_noise = {
            "senior",
            "junior",
            "lead",
            "software",
            "engineer",
            "developer",
            "manager",
            "analyst",
            "scientist",
            "designer",
            "architect",
            "product",
            "full",
            "stack",
            "data",
            "machine",
            "learning",
            "intern",
            "resume",
            "curriculum",
            "vitae",
            "summary",
            "remote",
            "built",
            "developed",
            "designed",
            "managed",
            "seeking",
            "experienced",
            "passionate",
            "web",
            "services",
            "systems",
            "projects",
            "skills",
            "experience",
            "education",
            "profile",
        }
        if any(w.lower() in title_noise for w in words):
            continue
        if line.isupper():
            return " ".join(w.title() for w in words)
        return " ".join(words)

    # Fallback: humanize filename stem
    stem = Path(filename).stem
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"(?i)\b(resume|cv|final|updated|v\d+|copy|\d{4})\b", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if stem and len(stem) >= 2:
        return stem.title()
    return "Unknown Candidate"


def _match_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 64:
        return None
    # Strip markdown hashes, numbering, trailing colons, decorative symbols
    cleaned = re.sub(r"^[#*\-_=•\d.)\s]+", "", stripped)
    cleaned = re.sub(r"[:\-_=*\s]+$", "", cleaned)
    cleaned_low = re.sub(r"\s+", " ", cleaned.lower()).strip()
    if not cleaned_low:
        return None
    if cleaned_low in _HEADING_LOOKUP:
        return _HEADING_LOOKUP[cleaned_low]
    # Markdown or ALL-CAPS short line prefix match (e.g., "EXPERIENCE (6+ Years)")
    if stripped.startswith("#") or stripped.isupper():
        for phrase, key in _HEADING_LOOKUP.items():
            if cleaned_low.startswith(phrase) and len(cleaned_low) <= len(phrase) + 18:
                return key
    return None


def segment_sections(text: str) -> dict[str, str]:
    """Segment resume text into canonical sections."""
    sections: dict[str, list[str]] = {"other": []}
    current = "other"

    for line in text.splitlines():
        heading = _match_heading(line)
        if heading:
            current = heading
            sections.setdefault(current, [])
            continue
        # Handle inline "Skills: Python, SQL, ..."
        inline_match = re.match(r"^([A-Za-z &/\-]{3,28}):\s+(.+)$", line.strip())
        if inline_match:
            maybe_key = _HEADING_LOOKUP.get(inline_match.group(1).strip().lower())
            if maybe_key and maybe_key == "skills":
                sections.setdefault("skills", []).append(inline_match.group(2).strip())
                continue
        sections.setdefault(current, []).append(line)

    return {
        k: "\n".join(v).strip()
        for k, v in sections.items()
        if "\n".join(v).strip()
    }


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    sorted_iv = sorted(intervals, key=lambda x: (x[0], x[1]))
    merged = [sorted_iv[0]]
    for start, end in sorted_iv[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def extract_years_experience(
    sections: dict[str, str], full_text: str
) -> tuple[float | None, list[tuple[int, int]]]:
    """Compute non-overlapping total experience years from date ranges + explicit mentions."""
    now_ym = _current_year_month()
    exp_text = sections.get("experience", "")
    # Prefer experience section; avoid counting education dates if falling back
    search_text = exp_text
    if not search_text:
        search_text = "\n".join(
            val for key, val in sections.items() if key not in {"education", "certifications", "awards"}
        )

    intervals: list[tuple[int, int]] = []
    consumed_spans: list[tuple[int, int]] = []

    def _add_if_valid(s_ym: int, e_ym: int, span: tuple[int, int]) -> None:
        if s_ym > now_ym + 1 or s_ym < 1975 * 12:
            return
        e_clamped = min(e_ym, now_ym)
        if e_clamped < s_ym:
            return
        # Ignore unrealistically huge single-role span (> 45 yrs)
        if e_clamped - s_ym > 45 * 12:
            return
        intervals.append((s_ym, max(s_ym + 1, e_clamped)))
        consumed_spans.append(span)

    def _overlaps(span: tuple[int, int]) -> bool:
        return any(not (span[1] <= cs[0] or span[0] >= cs[1]) for cs in consumed_spans)

    for m in MONTH_YEAR_RANGE_RE.finditer(search_text):
        m1 = MONTH_MAP[m.group("m1").lower()]
        y1 = _normalize_year(m.group("y1"))
        if m.group("p"):
            e_ym = now_ym
        else:
            m2 = MONTH_MAP[m.group("m2").lower()]
            y2 = _normalize_year(m.group("y2"))
            e_ym = y2 * 12 + m2
        _add_if_valid(y1 * 12 + m1, e_ym, m.span())

    for m in NUM_MONTH_YEAR_RANGE_RE.finditer(search_text):
        if _overlaps(m.span()):
            continue
        m1, y1 = int(m.group("m1")), int(m.group("y1"))
        e_ym = now_ym if m.group("p") else int(m.group("y2")) * 12 + int(m.group("m2"))
        _add_if_valid(y1 * 12 + m1, e_ym, m.span())

    for m in YEAR_ONLY_RANGE_RE.finditer(search_text):
        if _overlaps(m.span()):
            continue
        y1 = int(m.group("y1"))
        if m.group("p"):
            e_ym = now_ym
        else:
            y2 = int(m.group("y2"))
            e_ym = y2 * 12 + 6
        _add_if_valid(y1 * 12 + 6, e_ym, m.span())

    merged = _merge_intervals(intervals)
    total_months = sum(max(1, end - start) for start, end in merged)
    years_from_dates = round(total_months / 12.0, 1) if total_months > 0 else None

    explicit_candidates = [float(m.group(1)) for m in EXPLICIT_YEARS_RE.finditer(full_text)]
    explicit_candidates = [v for v in explicit_candidates if 0.0 < v <= 45.0]
    years_explicit = max(explicit_candidates) if explicit_candidates else None

    if years_from_dates is not None and years_explicit is not None:
        return round(max(years_from_dates, years_explicit), 1), merged
    if years_from_dates is not None:
        return years_from_dates, merged
    if years_explicit is not None:
        return round(years_explicit, 1), []
    return None, []


def extract_education(sections: dict[str, str], full_text: str) -> tuple[EducationLevel, list[str]]:
    edu_text = sections.get("education", "")
    search_pool = edu_text if edu_text else full_text

    highest = EducationLevel.NONE
    for level, pattern in EDUCATION_PATTERNS:
        if pattern.search(search_pool):
            if EDUCATION_RANK[level] > EDUCATION_RANK[highest]:
                highest = level
    # If education section existed but didn't hit pattern, double check full text
    if highest == EducationLevel.NONE and edu_text:
        for level, pattern in EDUCATION_PATTERNS:
            if pattern.search(full_text):
                if EDUCATION_RANK[level] > EDUCATION_RANK[highest]:
                    highest = level

    fields: list[str] = []
    field_pool = edu_text if edu_text else full_text
    for label, pattern in EDUCATION_FIELDS.items():
        if pattern.search(field_pool):
            fields.append(label)

    return highest, fields


def extract_certifications(sections: dict[str, str], full_text: str) -> list[str]:
    found: list[str] = []
    cert_text = sections.get("certifications", "")
    pool = f"{cert_text}\n{full_text}" if cert_text else full_text
    for label, pattern in CERT_PATTERNS:
        if pattern.search(pool):
            # Avoid duplicating generic "AWS Certified" if a specific AWS cert already matched
            if label == "AWS Certified" and any(c.startswith("AWS Certified ") for c in found):
                continue
            found.append(label)
    return _dedup_preserve(found)


def extract_quality_signals(text: str, sections: dict[str, str]) -> tuple[list[str], int]:
    metrics = _dedup_preserve([m.group(0).strip() for m in METRIC_RE.finditer(text)])[:20]
    exp_and_proj = f"{sections.get('experience', '')}\n{sections.get('projects', '')}\n{text}"
    tokens = set(re.findall(r"\b[a-z]+\b", exp_and_proj.lower()))
    verb_count = len(tokens & ACTION_VERBS)
    return metrics, verb_count


# ---------------------------------------------------------------------------
# Public Entry Points
# ---------------------------------------------------------------------------


def parse_resume_bytes(filename: str, content: bytes) -> ParsedResume | ParseFailure:
    """Parse raw uploaded file bytes into a structured ParsedResume or ParseFailure."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in settings.allowed_extensions:
        return ParseFailure(
            filename=safe_name,
            error=f"Unsupported file format '{ext}'. Allowed: {', '.join(settings.allowed_extensions)}.",
            code="unsupported_type",
        )
    if not content:
        return ParseFailure(filename=safe_name, error="File is empty.", code="empty_file")
    if len(content) > settings.max_upload_bytes:
        return ParseFailure(
            filename=safe_name,
            error=f"File exceeds {settings.max_upload_mb} MB limit.",
            code="file_too_large",
        )

    try:
        if ext == ".pdf":
            raw_text, page_count, embedded_urls, parser_used, warnings = _extract_pdf(content)
        elif ext == ".docx":
            raw_text, page_count, embedded_urls, parser_used, warnings = _extract_docx(content)
        else:
            raw_text, page_count, embedded_urls, parser_used, warnings = _extract_plain(content)
    except ValueError as exc:
        return ParseFailure(filename=safe_name, error=str(exc), code="encrypted_or_invalid")
    except Exception as exc:
        return ParseFailure(
            filename=safe_name,
            error=f"Could not parse file: {exc}",
            code="parse_error",
        )

    normalized = _normalize_text(raw_text)
    if len(normalized) > settings.max_text_chars:
        normalized = normalized[: settings.max_text_chars]
        warnings.append("Resume text truncated to maximum supported length.")

    if len(normalized.strip()) < 20:
        msg = "No readable text could be extracted."
        if warnings:
            msg = f"{msg} {warnings[0]}"
        return ParseFailure(filename=safe_name, error=msg, code="no_text")

    return _build_parsed_resume(
        filename=safe_name,
        file_type=ext.lstrip("."),
        size_bytes=len(content),
        text=normalized,
        page_count=page_count,
        embedded_urls=embedded_urls,
        parser_used=parser_used,
        warnings=warnings,
    )


def parse_resume_text(name: str, text: str) -> ParsedResume | ParseFailure:
    """Parse pasted resume text into a structured ParsedResume."""
    safe_name = sanitize_filename(name if "." in name else f"{name}.txt")
    normalized = _normalize_text(text)
    if len(normalized.strip()) < 20:
        return ParseFailure(
            filename=safe_name,
            error="Pasted resume text is too short (minimum 20 characters).",
            code="no_text",
        )
    if len(normalized) > settings.max_text_chars:
        normalized = normalized[: settings.max_text_chars]
    return _build_parsed_resume(
        filename=safe_name,
        file_type="text",
        size_bytes=len(normalized.encode("utf-8")),
        text=normalized,
        page_count=max(1, round(len(normalized.split()) / 450)),
        embedded_urls=[],
        parser_used="pasted-text",
        warnings=[],
    )


def _build_parsed_resume(
    *,
    filename: str,
    file_type: str,
    size_bytes: int,
    text: str,
    page_count: int,
    embedded_urls: list[str],
    parser_used: str,
    warnings: list[str],
) -> ParsedResume:
    sections = segment_sections(text)
    contact = extract_contact_info(text, embedded_urls)
    candidate_name = extract_candidate_name(text, filename)
    years_exp, exp_ranges = extract_years_experience(sections, text)
    edu_level, edu_fields = extract_education(sections, text)
    certs = extract_certifications(sections, text)
    metrics, verb_count = extract_quality_signals(text, sections)

    word_count = len(text.split())
    if word_count < 80:
        warnings.append("Resume text is unusually short (< 80 words); scoring confidence may be lower.")
    if "experience" not in sections and years_exp is None:
        warnings.append("No explicit experience section or date ranges detected.")

    return ParsedResume(
        filename=filename,
        file_type=file_type,
        size_bytes=size_bytes,
        content_hash=compute_content_hash(text),
        raw_text=text,
        word_count=word_count,
        page_count=page_count,
        candidate_name=candidate_name,
        contact=contact,
        sections=sections,
        years_experience=years_exp,
        experience_ranges=exp_ranges,
        education_level=edu_level,
        education_fields=edu_fields,
        certifications=certs,
        quantified_metrics=metrics,
        action_verb_count=verb_count,
        parse_warnings=warnings,
        parser_used=parser_used,
    )


def mark_duplicates(resumes: list[ParsedResume]) -> list[ParsedResume]:
    """Flag duplicate resumes within the same batch using SHA-256 content hash."""
    seen: dict[str, str] = {}
    for res in resumes:
        if res.content_hash in seen:
            res.is_duplicate_of = seen[res.content_hash]
            res.parse_warnings.append(f"Duplicate content of '{seen[res.content_hash]}'.")
        else:
            seen[res.content_hash] = res.filename
    return resumes
