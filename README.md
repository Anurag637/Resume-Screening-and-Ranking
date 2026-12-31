# TalentRank Pro (SaaS v3)

**Multi-tenant SaaS platform for explainable, bias-aware Resume Screening & Ranking** — transformed from the original single-file Streamlit prototype (`Anurag637/Resume-Screening-and-Ranking`) into a production-ready **FastAPI + SQLAlchemy 2.0 (SQLite / PostgreSQL) + Hybrid NLP + Modern Web SPA** product.

![CI](https://github.com/Anurag637/Resume-Screening-and-Ranking/actions/workflows/ci.yml/badge.svg)

---

## SaaS Capabilities (v3.0)

- **Multi-Tenant Accounts & Workspaces:** Registration, login, logout, profile updates, password changes, salted `bcrypt` password hashing, and signed `HttpOnly` JWT session cookies (`PyJWT`). Every run, candidate, template, API key, and audit log is strictly isolated by `org_id`.
- **Role-Based Access Control (RBAC):** `owner`, `admin`, `recruiter`, and `viewer` roles with expiring single-use workspace invite links (`/?invite=<token>`).
- **Plans, Quotas & Billing Hooks:** `Starter (Free)`, `Pro`, and `Enterprise` tiers enforcing monthly runs, batch size, templates, team seats, API keys, and PDF/Excel export entitlements (`HTTP 402` upgrade prompts). Includes production-ready **Razorpay** order creation + HMAC-SHA256 webhook verification.
- **Developer API Keys:** Create/revoke `trp_live_...` keys (SHA-256 hashed in DB) to authenticate ATS/Zapier integrations via `X-API-Key`.
- **Immutable Audit Trail & Rate Limiting:** Tracks workspace events (auth, runs, blind mode, exports, invites, billing, keys) plus sliding-window IP rate limits on auth & screening routes.
- **Public Live Sandbox Demo:** Guests can test the 6-resume ranking demo straight from the landing page with zero signup friction.
- **Database Portability:** Works with **SQLite** locally out of the box and switches seamlessly to **PostgreSQL** in production via `DATABASE_URL` (auto-normalizing Render/Railway `postgres://` URLs).

---

## Screening & Ranking Engine

| Area | Legacy v1 (`app.py`) | TalentRank Pro SaaS v3 |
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
    API["FastAPI SaaS API + Rate Limiter + Security Headers"]
    Auth["Auth / RBAC / API Keys (bcrypt + JWT)"]
    Quota["Plans, Quotas & Razorpay Webhook"]
    NLP["Parser + 163-Skill Taxonomy + 5-Signal Ranker"]
    DB["SQLAlchemy 2.0 (SQLite / PostgreSQL)"]
    EXP["Exporter (CSV, HTML, JSON, XLSX, PDF)"]

    Guest --> API
    App --> API
    API --> Auth
    API --> Quota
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
4. *(Optional)* Add `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, and/or `GEMINI_API_KEY`.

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
| `RAZORPAY_KEY_ID` / `SECRET` / `WEBHOOK_SECRET` | Optional | Enables real Razorpay order checkout & webhook upgrades |
| `GEMINI_API_KEY` | Optional | Upgrades candidate briefs to Gemini AI |
| `DEV_ALLOW_PLAN_SWITCH` | Keep `false` | Local demo flag only — never enable in production |

---

## Verification

```bash
python -m pytest
python -m ruff check app tests run.py app.py
```

---

## Author

Created & engineered by **Anurag Pandey** — [GitHub](https://github.com/Anurag637) · [LinkedIn](https://www.linkedin.com/in/anurag-pandey-15559534a)
