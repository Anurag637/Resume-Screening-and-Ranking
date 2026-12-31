# TalentRank Pro (RSARS v2) — Master Prompt Blueprint

This document defines the complete, sequential prompt suite used to transform the original single-file Streamlit prototype (`Anurag637/Resume-Screening-and-Ranking`) into **TalentRank Pro (RSARS v2)** — a modular, explainable, bias-aware Resume Screening & Ranking Platform.

Each prompt below is executed **one by one**, in order, with each step verified before moving to the next.

---

## Audit Summary of Original Project (v1)

Before redesigning, the legacy repository (`app.py`, 158 lines) was audited and found to have:
- **Runtime breakage on Python 3.13:** `spacy==3.7.2`, `pandas==2.0.3`, `scikit-learn==1.3.0` lack compatible modern wheels, and `spacy.cli.download("en_core_web_sm")` ran uncached on cold start.
- **Naive scoring:** Single TF-IDF cosine similarity without bigrams, skill canonicalization, required vs. preferred weighting, experience matching, education detection, or explainability.
- **Data loss bugs:** Uploaded filenames and candidate identities were discarded (`Resume 1 Extracted Text`); DOCX tables were ignored; empty job descriptions silently produced degenerate scores.
- **No persistence or workflow:** History lived only in `st.session_state` as plain strings (`"Rank 1: Score 0.42"`); no recruiter notes, statuses, comparison, or exports existed.
- **Code & UI bugs:** Unused imports (`pandas`, `subprocess`), malformed LinkedIn anchor (`href=""https://..."`), and rigid Streamlit layout.

---

## Sequential Execution Prompts

### Prompt 1 — Architecture, Project Scaffold & Modern Configuration
> Inspect the legacy repository structure and replace the monolithic prototype with a clean, modular Python package layout (`app/core/`, `app/services/`, `app/api/`, `app/static/`, `sample_data/`, `tests/`). Create modern Python 3.11+–3.13 compatible configuration files (`pyproject.toml`, `requirements.txt`, `.gitignore`, `.env.example`, `Dockerfile`, and `run.py` entrypoint). Define strong Pydantic v2 settings and domain schemas for screening weights, parsed candidate profiles, skill matches, scoring breakdowns, screening runs, and recruiter workflow states (`new`, `shortlisted`, `interview`, `rejected`). Keep the app 100% runnable offline with zero required external API keys or runtime model downloads.

### Prompt 2 — Resilient Multi-Format Resume Parser & Section Extractor
> Build `app/services/parser.py` to extract clean, reading-order text and hyperlinks from `.pdf` (via PyMuPDF `fitz` with `pypdf` fallback), `.docx` (via `python-docx` covering paragraphs, tables, headers, and footers), `.txt`, and `.md` files. Gracefully handle corrupted, encrypted, empty, scanned, or oversized files by returning structured error/warning entries rather than crashing or silently dropping candidates. Implement deterministic extraction of:
> - Candidate identity (name heuristic, email, phone, location, LinkedIn/GitHub/portfolio URLs)
> - Section segmentation (`summary`, `skills`, `experience`, `projects`, `education`, `certifications`, `awards`, `other`)
> - Total years of experience with **interval merging** so overlapping roles are not double-counted
> - Highest degree level (`none`, `diploma`, `associate`, `bachelor`, `master`, `phd`) and field hints
> - SHA-256 content digest for duplicate resume detection within a screening batch.

### Prompt 3 — Curated Skill Taxonomy, Alias Normalizer & JD Analyzer
> Build `app/services/skills.py` with a comprehensive, categorized taxonomy (180+ canonical skills across Languages, Frontend, Backend & APIs, Data & AI/ML, Cloud & DevOps, Databases, Mobile, Security & QA, Product & Design, and Soft/Leadership skills) plus alias mapping (e.g., `k8s` → `Kubernetes`, `reactjs`/`react.js` → `React`, `postgres`/`psql` → `PostgreSQL`, `py` → `Python`, `gcp` → `Google Cloud`). Use safe token/boundary matching that accurately detects symbol skills (`C++`, `C#`, `.NET`, `Node.js`, `CI/CD`, `F#`) and prevents false positives on ambiguous short tokens (e.g., `Go`, `R`, `C`). Build a Job Description analyzer that infers role title, minimum/preferred years of experience, required education level, **required vs. preferred** skill buckets based on section cues, and top domain keyphrases.

### Prompt 4 — Explainable 5-Signal Hybrid Ranking Engine & Blind Mode
> Build `app/services/ranker.py` replacing single-metric TF-IDF with a transparent, configurable 5-signal scoring engine (weights auto-normalize to 100%):
> 1. **Skills Match:** Weighted coverage of canonical required (higher weight) and preferred skills, plus partial domain/category alignment.
> 2. **Contextual Similarity:** Sublinear TF-IDF (unigrams + bigrams) cosine similarity blending full-document similarity with section-weighted similarity (prioritizing Skills, Experience, and Projects) plus BM25-style keyword saturation.
> 3. **Experience Relevance:** Smooth ratio curve comparing candidate years against JD threshold, combined with role-title token overlap and seniority clues.
> 4. **Education & Certifications:** Degree-level fulfillment score plus field relevance and detected certification bonuses.
> 5. **Profile Quality & Impact:** Action verbs, quantified achievements (`%`, `$`, multipliers, scale numbers), structural section completeness, and contact clarity.
>
> Output per candidate: composite score (0–100), rank, verdict tier (`Strong Match`, `Good Fit`, `Potential`, `Low Match`), per-signal raw & weighted contributions, matched/missing required skills, matched/missing preferred skills, bonus skills, quoted evidence snippets, actionable warnings/gaps, and deterministic Blind Screening redaction (masking identity, contact info, URLs, and location cues while keeping score identical). Support instant re-scoring from cached parsed profiles with new weights.

### Prompt 5 — SQLite Persistence, Sample Dataset Generator & Multi-Format Exports
> Build:
> - `app/services/storage.py`: Thread-safe SQLite repository (`data/rsars.db`) storing `screening_runs`, `candidates`, and `job_templates` with full CRUD, recruiter statuses, notes, and run deletion/renaming.
> - `app/services/samples.py`: Programmatic generator producing 6 realistic, diverse sample resumes (PDF via ReportLab and DOCX via `python-docx`, including a table-based DOCX layout and an intentionally mismatched resume) plus 3 rich preset Job Descriptions (Senior Full-Stack Engineer, ML & Data Engineer, Technical Product Manager).
> - `app/services/exporter.py`: Export ranked screening runs to **CSV**, **JSON**, **Excel Workbook (.xlsx)** (with styled headers, widths, and conditional formatting via `xlsxwriter`), **Standalone HTML Report**, and **Executive PDF Summary Report** (via `reportlab`).

### Prompt 6 — FastAPI REST API, Live Re-Scoring & Security Hardening
> Build `app/api/routes.py` and `app/main.py` exposing clean REST endpoints:
> - `GET /api/health` (status, version, AI-optional availability, DB stats)
> - `GET /api/samples`, `GET /api/jobs`, `POST /api/jobs`, `PUT /api/jobs/{id}`, `DELETE /api/jobs/{id}`
> - `POST /api/skills/analyze` (live JD & text skill taxonomy preview)
> - `POST /api/screen` (multipart uploads + pasted resumes + optional sample pack + custom weights + blind mode + save toggle)
> - `POST /api/runs/{id}/rescore` (instant re-ranking with updated weights without re-parsing files)
> - `GET /api/runs`, `GET /api/runs/{id}`, `PATCH /api/runs/{id}`, `DELETE /api/runs/{id}`
> - `PATCH /api/runs/{id}/candidates/{cid}` (recruiter status & notes)
> - `GET /api/runs/{id}/compare?ids=a,b,c` (structured side-by-side matrix)
> - `GET /api/runs/{id}/export/{format}` (`csv`, `json`, `xlsx`, `html`, `pdf`)
> - `POST /api/runs/{id}/candidates/{cid}/ai-brief` (optional Gemini executive summary if `GEMINI_API_KEY` is configured; clean 501/fallback message otherwise).
>
> Enforce file-size caps, extension validation, filename sanitization, safe in-memory parsing, proper HTTP error codes, HTML/CSV formula-injection safety, and static SPA serving with clean fallback.

### Prompt 7 — Modern Web Design System & Accessibility Foundations
> Consult modern web best practices before crafting the UI. Design a bespoke, editorial, daylight-first SaaS visual system (`app/static/css/styles.css`) using Slate neutrals, Deep Teal primary accents, and Warm Amber/Rose semantic status tokens, with a crisp Dark Mode toggle respecting `prefers-color-scheme`. Enforce high WCAG AA contrast, tabular numerals for scores/ranks, hairline borders, smooth CSS transitions (honoring `prefers-reduced-motion`), responsive desktop/tablet/mobile layouts, native `<dialog>` modals/drawers, accessible custom range sliders, toast notifications, and zero external CDN font/icon failures.

### Prompt 8 — Interactive Single-Page Application (5 Views & Pure-SVG Charts)
> Build modular ES-module frontend (`app/static/index.html` and `app/static/js/*.js`) with 5 cohesive views:
> 1. **Screening Studio:** Split workspace with JD editor + live skill/requirement pill detector, 1-click sample loader, accessible drag-and-drop multi-file uploader with file chips, interactive 5-signal weight sliders with presets (`Balanced`, `Skills-First`, `Experience-First`, `Academic`), Blind Mode toggle, and submission progress feedback.
> 2. **Results & Analytics:** KPI strip, pure-SVG **Score Distribution Histogram**, **Skill Coverage Matrix Heatmap**, live weight-tuning drawer/bar (instant re-ranking via API), search/tier/status filters, sortable responsive candidate table, quick shortlist actions, Blind Mode toggle, and multi-format export menu.
> 3. **Candidate Deep-Dive Drawer & Compare Modal:** Slide-over native `<dialog>` drawer displaying a pure-SVG 5-axis radar/bar chart, matched/missing/bonus skill chips, evidence quote highlights, extracted profile metadata (cleanly redacted in Blind Mode), recruiter status & persistent notes, optional AI brief button, and collapsible raw text view; plus side-by-side **Compare (2–3 candidates)** dialog.
> 4. **History & Pipeline:** Searchable list of persisted SQLite runs with quick reopen, inline rename, candidate funnel counts, and delete confirmation dialog.
> 5. **Templates & Skill Lab:** CRUD manager for reusable Job Description templates plus an interactive live Skill Extractor & Scoring Explainer Lab.

### Prompt 9 — Automated Test Suite & Code Quality Verification
> Build comprehensive `pytest` tests in `tests/` covering resume parsing (PDF, DOCX paragraphs + tables, TXT, corrupt/empty files, duplicate detection), skill extraction & alias normalization (`C++`, `.NET`, `Go`/`R` ambiguity, required vs. preferred sections), ranking engine (score monotonicity, weight normalization, overlapping date merging, blind redaction, empty JD edge case, instant rescoring), SQLite repository CRUD, all 5 export formats, and FastAPI end-to-end API routes via `TestClient`. Run `pytest` and `ruff check` and fix all failures or warnings.

### Prompt 10 — Live Runtime Verification, Visual Audit, Documentation & Polish
> Launch the live FastAPI server, run automated Playwright verification across Desktop (`1440×900`), Mobile (`390×844`), Dark Mode, Results Analytics, Candidate Deep-Dive Drawer, Compare Modal, History, and Skill Lab views. Visually inspect captured screenshots, assert zero console/network errors and zero horizontal overflow, and polish any visual/UX friction found. Update `README.md` with Mermaid architecture diagram, v1 vs. v2 comparison table, installation/usage guide, scoring formula, and API reference. Verify git working tree cleanliness.
