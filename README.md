# TalentRank Pro (Free v3.1)

**100% Free, multi-tenant Resume Screening & Ranking platform** — transformed from the original single-file Streamlit prototype (`Anurag637/Resume-Screening-and-Ranking`) into a production-ready **FastAPI + SQLAlchemy 2.0 (SQLite / PostgreSQL) + Hybrid NLP + Modern Web SPA** product with **Email Sign Up & Log In**.

![CI](https://github.com/Anurag637/Resume-Screening-and-Ranking/actions/workflows/ci.yml/badge.svg)

---

## Platform Features (100% Free — No Payments or Paywalls)

- **Email Sign Up & Log In:** Create a private workspace using just your name, email, and password (`bcrypt` salted hashing + signed `HttpOnly` JWT session cookies).
- **Multi-Tenant Isolation:** Every screening run, candidate, template, API key, and audit log is strictly isolated by `org_id`.
- **All Features Unlocked Free:** No credit card, no pricing tiers, no billing gateway — unlimited runs, up to 100 resumes per batch, all 5 exports (**CSV, HTML, JSON, Excel `.xlsx`, Executive PDF**), Blind Screening Mode, team seats, and developer API keys.
- **Team Collaboration & RBAC:** `owner`, `admin`, `recruiter`, and `viewer` roles with expiring single-use invite links (`/?invite=<token>`).
- **Developer API Keys:** Issue/revoke SHA-256 hashed `trp_live_...` keys (`X-API-Key` header) for ATS or automation workflows.
- **Public Live Sandbox Demo:** Visitors can test the 6-resume ranking demo straight from the landing page before signing up.
- **Database Portability:** Works out of the box with **SQLite** locally and switches seamlessly to **PostgreSQL** in production via `DATABASE_URL` (auto-normalizing `postgres://` URLs).

---

## Screening & Ranking Engine

| Area | Legacy v1 (`app.py`) | TalentRank Pro (v3.1) |
| --- | --- | --- |
| **Parsing** | Basic PDF + DOCX paragraphs | **PyMuPDF** (+ `pypdf` fallback + links), **DOCX paragraphs/tables/headers/footers/links**, TXT/MD, SHA-256 duplicate detection, encrypted/scanned PDF warnings |
| **Skills** | Simple stopword removal | **163 canonical skills**, alias normalization (`k8s` → `Kubernetes`, `reactjs` → `React`, `psql` → `PostgreSQL`), symbol-safe regex (`C++`, `C#`, `.NET`, `CI/CD`), ambiguity guards (`Go`, `R`, `Java`, `React Native`) |
| **Scoring** | Single TF-IDF cosine | **5-Signal Hybrid Engine** (Skills, TF-IDF 1–2 n-gram Context, Merged Non-Overlapping Experience, Education/Certs, Profile Impact) + domain-relevance damping + live re-scoring |
| **Fairness** | Full PII exposed | Non-destructive **Blind Screening Mode** (redacts names, emails, phones, locations, URLs without changing scores) |
| **Analytics & Exports** | None | Pure-SVG Histogram, Skill Gap bars, Coverage Matrix Heatmap, Radar Drawer, Side-by-Side Compare (2–4), **CSV / HTML / JSON / Excel (.xlsx) / Executive PDF** |
| **Persistence** | Session strings only | Multi-tenant **SQLAlchemy 2.0** (SQLite locally, PostgreSQL in prod) |

---

## Architecture

```mermaid
flowchart LR
    Guest["Landing Page & Public Sandbox"]
    App["Authenticated SPA (Studio / Results / History / Templates / Settings)"]
    API["FastAPI API + Rate Limiter + Security Headers"]
    Auth["Email Auth / RBAC / API Keys (bcrypt + JWT)"]
    NLP["Parser + 163-Skill Taxonomy + 5-Signal Ranker"]
    DB["SQLAlchemy 2.0 (SQLite / PostgreSQL)"]
    EXP["Exporter (CSV, HTML, JSON, XLSX, PDF)"]

    Guest --> API
    App --> API
    API --> Auth
    API --> NLP --> DB
    API --> EXP
```

---

## Local Quick Start

```bash
pip install -r requirements.txt
cp .env.example .env   # optional — works out of the box with SQLite
python run.py
```

Open **http://127.0.0.1:8000** (`http://127.0.0.1:8000/api/docs` for interactive OpenAPI docs).

### Full Local Stack with PostgreSQL (Docker Compose)

```bash
docker compose up --build
```

---

## One-Click Cloud Deployment

### Option A — Render (Recommended, includes Managed Postgres)
This repo ships with [render.yaml](render.yaml).
1. Go to [render.com](https://render.com) → **New +** → **Blueprint** → select `Anurag637/Resume-Screening-and-Ranking`.
2. Render automatically provisions the **Docker web service** (`talentrank-pro`), **PostgreSQL database** (`talentrank-db`), `JWT_SECRET_KEY`, and `/api/ready` healthcheck.
3. Set `APP_PUBLIC_URL` and `CORS_ORIGINS` to your deployed `https://<service>.onrender.com` URL.
4. *(Optional)* Add `GEMINI_API_KEY` to upgrade offline candidate briefs to Gemini AI.

### Option B — Railway
Ships with [railway.json](railway.json) and non-root [Dockerfile](Dockerfile). Connect the GitHub repo, attach a PostgreSQL plugin (`DATABASE_URL` auto-injected), set `APP_ENV=production`, `COOKIE_SECURE=true`, `JWT_SECRET_KEY`, `APP_PUBLIC_URL`, and `CORS_ORIGINS`.

---

## Key Environment Variables

| Variable | Required in Prod | Description |
| --- | --- | --- |
| `APP_ENV` | Yes | Set to `production` |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (empty falls back to local SQLite) |
| `JWT_SECRET_KEY` | Yes | 32+ char random secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `COOKIE_SECURE` | Yes | `true` on HTTPS deployments |
| `APP_PUBLIC_URL` | Yes | Public origin URL (used for team invite links) |
| `CORS_ORIGINS` | Yes | Comma-separated allowed origins |
| `GEMINI_API_KEY` | Optional | Upgrades candidate briefs to Gemini AI |

---

## Verification

```bash
python -m pytest
python -m ruff check app tests run.py app.py
```

---

## Author

Created & engineered by **Anurag Pandey** — [GitHub](https://github.com/Anurag637) · [LinkedIn](https://www.linkedin.com/in/anurag-pandey-15559534a)
