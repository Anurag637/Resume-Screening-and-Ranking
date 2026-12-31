"""Unit tests for the multi-format resume parser and profile extractor."""

from __future__ import annotations

from app.core.schemas import EducationLevel, ParsedResume, ParseFailure
from app.services.parser import (
    extract_candidate_name,
    extract_years_experience,
    mark_duplicates,
    parse_resume_bytes,
    parse_resume_text,
    segment_sections,
)
from app.services.samples import generate_sample_resumes


def test_parse_all_sample_formats():
    samples = generate_sample_resumes()
    assert len(samples) == 6
    parsed: list[ParsedResume] = []
    for fname, content in samples:
        res = parse_resume_bytes(fname, content)
        assert isinstance(res, ParsedResume), f"Failed to parse {fname}: {res}"
        assert res.word_count >= 60
        assert res.contact.email is not None
        parsed.append(res)

    # Confirm DOCX table layout skills were extracted
    rohan = next(r for r in parsed if "Rohan_Mehta" in r.filename)
    assert "FastAPI" in rohan.raw_text
    assert "PostgreSQL" in rohan.raw_text
    assert "Docker" in rohan.raw_text

    # Confirm PDF education & certs extraction
    priya = next(r for r in parsed if "Priya_Nair" in r.filename)
    assert priya.education_level == EducationLevel.MASTER
    assert any("AWS Certified ML" in c for c in priya.certifications)


def test_overlapping_experience_intervals_not_double_counted():
    text = """EXPERIENCE
Lead Engineer — Acme Corp (Jan 2020 - Dec 2022)
Built APIs.
Advisor — Beta Labs (Jun 2021 - Jun 2022)
Consulted on cloud architecture.
"""
    sections = segment_sections(text)
    years, ranges = extract_years_experience(sections, text)
    assert years is not None
    # Span is Jan 2020 -> Dec 2022 (~3.0 yrs), NOT 4.0 yrs
    assert 2.8 <= years <= 3.1
    assert len(ranges) == 1


def test_invalid_and_edge_case_files():
    assert isinstance(parse_resume_bytes("notes.exe", b"binary"), ParseFailure)
    assert parse_resume_bytes("notes.exe", b"binary").code == "unsupported_type"

    assert isinstance(parse_resume_bytes("empty.txt", b""), ParseFailure)
    assert parse_resume_bytes("empty.txt", b"").code == "empty_file"

    corrupt_pdf = parse_resume_bytes("broken.pdf", b"%PDF-1.4 corrupted garbage bytes")
    assert isinstance(corrupt_pdf, ParseFailure)

    tiny = parse_resume_text("tiny.txt", "Hi")
    assert isinstance(tiny, ParseFailure)


def test_duplicate_detection_in_batch():
    body = (
        "Neha Kapoor\nneha@example.com\n"
        "SUMMARY\nSenior Python developer with 5 years building FastAPI services and PostgreSQL databases."
    )
    r1 = parse_resume_text("neha_v1.txt", body)
    r2 = parse_resume_text("neha_copy.txt", body.replace("\n", "\n  "))
    assert isinstance(r1, ParsedResume) and isinstance(r2, ParsedResume)
    mark_duplicates([r1, r2])
    assert r1.is_duplicate_of is None
    assert r2.is_duplicate_of == "neha_v1.txt"


def test_candidate_name_extraction_handles_headers_and_caps():
    text = "CURRICULUM VITAE\nANURAG PANDEY | Software Engineer\nanurag@example.com"
    assert extract_candidate_name(text, "resume_final_2026.pdf") == "Anurag Pandey"

    fallback = "Email: dev@example.com\nSummary\nBuilt web services."
    assert extract_candidate_name(fallback, "dev_kulkarni_resume_2025.pdf") == "Dev Kulkarni"
