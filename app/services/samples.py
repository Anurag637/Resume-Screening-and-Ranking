"""Programmatic sample Job Descriptions and multi-format sample resumes (PDF, DOCX, TXT)."""

from __future__ import annotations

import io
from typing import Any

import docx
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

DEFAULT_JOB_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "tpl-fullstack-sr",
        "title": "Senior Full-Stack Engineer",
        "department": "Platform Engineering",
        "level": "Senior",
        "default_weights": {
            "skills": 42,
            "similarity": 24,
            "experience": 16,
            "education": 8,
            "quality": 10,
        },
        "description": """Senior Full-Stack Engineer

About the Role
We are hiring a Senior Full-Stack Engineer to architect and ship core customer-facing workflows, high-throughput APIs, and polished web interfaces across our SaaS analytics platform.

Responsibilities
- Design and maintain scalable REST APIs and background services using Python (FastAPI) and PostgreSQL.
- Build accessible, responsive interfaces in React and TypeScript with strong performance benchmarks.
- Partner with Product and Design to drive features from PRD to production launch.
- Mentor junior engineers through code review, architecture feedback, and automated testing standards.

Required Qualifications
- 4+ years of professional software engineering experience building production web applications.
- Strong proficiency in Python, FastAPI, TypeScript, React, SQL, and PostgreSQL.
- Hands-on experience with Docker, CI/CD, Git, and automated testing (pytest or Jest).
- Experience designing REST APIs, Redis caching, and cloud deployments on AWS.
- Bachelor's degree in Computer Science, Software Engineering, or equivalent practical experience.

Preferred Qualifications
- Experience with Kubernetes, Terraform, GitHub Actions, and Observability (Prometheus/Grafana).
- Familiarity with Next.js, Tailwind CSS, GraphQL, or End-to-End Testing (Playwright).
- AWS Certified Solutions Architect or Developer certification is a plus.
- Track record of mentoring engineers and delivering measurable performance improvements.""",
    },
    {
        "id": "tpl-ml-engineer",
        "title": "ML & Generative AI Engineer",
        "department": "Applied AI",
        "level": "Mid-Senior",
        "default_weights": {
            "skills": 46,
            "similarity": 24,
            "experience": 14,
            "education": 8,
            "quality": 8,
        },
        "description": """ML & Generative AI Engineer

Overview
Join our Applied AI team to build production NLP pipelines, RAG retrieval systems, and scalable ML microservices powering automated talent intelligence.

Required Skills
- 3+ years of experience in Machine Learning, NLP, or Python backend engineering.
- Strong hands-on expertise in Python, PyTorch, scikit-learn, NLP, and LLMs.
- Experience designing RAG pipelines with Vector Databases, Embeddings, and FastAPI.
- Solid understanding of Docker, SQL, PostgreSQL, and MLOps model deployment.
- Bachelor's or Master's degree in Computer Science, Data Science, AI, or Mathematics.

Preferred Qualifications
- Hands-on work with LangChain, Hugging Face, Prompt Engineering, and Generative AI evaluation.
- Experience with AWS or Google Cloud, Kubernetes, Apache Airflow, and CI/CD.
- Published work or measurable latency/accuracy improvements on production models.""",
    },
    {
        "id": "tpl-product-mgr",
        "title": "Technical Product Manager",
        "department": "Product",
        "level": "Mid-Senior",
        "default_weights": {
            "skills": 36,
            "similarity": 26,
            "experience": 18,
            "education": 8,
            "quality": 12,
        },
        "description": """Technical Product Manager

About the Role
Own the roadmap for our developer APIs and analytics dashboards, working closely with engineering, design, and enterprise customers.

Requirements
- 4+ years of Product Management experience in B2B SaaS or developer-facing platforms.
- Strong skills in Product Roadmapping, PRDs & Specs, User Research, and KPIs & OKRs.
- Data-driven decision making using SQL, A/B Testing, and product analytics tools (Mixpanel or Amplitude).
- Proven Cross-Functional Collaboration, Agile / Scrum delivery, and Go-to-Market execution.
- Bachelor's degree in Business, Computer Science, or related field.

Nice to Have
- Experience with Figma wireframing, API Testing (Postman/Swagger), and Pricing & Monetization.
- Background in Python, SaaS metrics (ARR, churn), or MBA / PMP / CSPO certification.""",
    },
]


SAMPLE_RESUMES_DATA: list[dict[str, Any]] = [
    {
        "filename": "Aarav_Sharma_Senior_FullStack.pdf",
        "format": "pdf",
        "category": "Strong Full-Stack Match",
        "name": "Aarav Sharma",
        "header": "aarav.sharma@example.com | +91 98201 44510 | Bengaluru, India | linkedin.com/in/aarav-sharma-dev | github.com/aaravsharma",
        "sections": [
            (
                "SUMMARY",
                "Senior Full-Stack Engineer with 6+ years of experience architecting Python/FastAPI microservices and React/TypeScript web platforms on AWS. Passionate about distributed systems, developer experience, and shipping measurable outcomes.",
            ),
            (
                "TECHNICAL SKILLS",
                "Languages: Python, TypeScript, JavaScript, SQL, Go, Bash\n"
                "Frontend: React, Next.js, Tailwind CSS, Redux, Accessibility (a11y), Playwright\n"
                "Backend & Data: FastAPI, Django, Node.js, REST APIs, GraphQL, PostgreSQL, Redis, SQLAlchemy\n"
                "Cloud & DevOps: AWS, Docker, Kubernetes, Terraform, GitHub Actions, CI/CD, Git, Prometheus, Grafana\n"
                "Testing: pytest, Jest, End-to-End Testing, Automated Testing, Code Review",
            ),
            (
                "EXPERIENCE",
                "Senior Full-Stack Engineer — NovaGrid Cloud (Jan 2022 - Present)\n"
                "• Architected a multi-tenant analytics API using FastAPI, PostgreSQL, and Redis serving 1.8M daily requests with 99.98% uptime.\n"
                "• Led the frontend migration from legacy JS to React, TypeScript, and Tailwind CSS, cutting bundle size by 43% and improving LCP by 1.4s.\n"
                "• Automated CI/CD pipelines with GitHub Actions, Docker, and Terraform on AWS EKS, reducing deployment lead time by 68%.\n"
                "• Mentored 5 engineers via structured code reviews and Playwright E2E coverage raising release confidence across 120k+ users.\n\n"
                "Software Engineer — FinPulse Technologies (Jun 2019 - Dec 2021)\n"
                "• Built real-time settlement dashboards in React, TypeScript, and GraphQL handling $45M+ monthly volume.\n"
                "• Engineered Python REST APIs backed by PostgreSQL and Celery workers, reducing batch latency by 52%.\n"
                "• Implemented automated pytest and Jest regression suites reaching 91% test coverage.",
            ),
            (
                "EDUCATION",
                "B.Tech in Computer Science & Engineering — NIT Karnataka (2015 - 2019)",
            ),
            (
                "CERTIFICATIONS",
                "AWS Certified Solutions Architect — Associate (2023)",
            ),
        ],
    },
    {
        "filename": "Priya_Nair_ML_AI_Engineer.pdf",
        "format": "pdf",
        "category": "Strong AI/ML & Backend Match",
        "name": "Priya Nair",
        "header": "priya.nair@example.com | +91 98450 22319 | Hyderabad, India | linkedin.com/in/priyanair-ai | github.com/priyanairml",
        "sections": [
            (
                "SUMMARY",
                "Applied ML & Generative AI Engineer with 4.5 years of experience deploying NLP pipelines, RAG systems, and scalable FastAPI inference services on AWS and GCP.",
            ),
            (
                "SKILLS",
                "AI/ML: Machine Learning, Deep Learning, NLP, LLMs, Generative AI, RAG, LangChain, PyTorch, scikit-learn, Hugging Face, Prompt Engineering, Embeddings\n"
                "Backend & Data: Python, FastAPI, SQL, PostgreSQL, Vector Databases (Qdrant, pgvector), Pandas, NumPy, Apache Airflow, MLOps\n"
                "Infra: Docker, Kubernetes, AWS, Google Cloud, Git, CI/CD, Automated Testing (pytest), Redis",
            ),
            (
                "EXPERIENCE",
                "ML Engineer — SynthDocs AI (Apr 2023 - Present)\n"
                "• Designed and deployed a production RAG document intelligence system using Python, FastAPI, LangChain, pgvector, and OpenAI/Gemini embeddings, lifting retrieval precision by 31%.\n"
                "• Fine-tuned transformer NLP classifiers in PyTorch and Hugging Face, cutting manual triage workload by 64% across 250k+ documents.\n"
                "• Orchestrated containerized MLOps deployments on AWS EKS with Docker, Kubernetes, and GitHub Actions CI/CD.\n\n"
                "Data Scientist — OrbitCart (Aug 2021 - Mar 2023)\n"
                "• Built XGBoost and scikit-learn ranking models in Python and SQL that drove a 14% increase in checkout conversion.\n"
                "• Engineered Airflow ETL pipelines feeding PostgreSQL feature stores for 3M+ monthly shoppers.",
            ),
            (
                "EDUCATION",
                "M.S. in Data Science & Artificial Intelligence — IIIT Hyderabad (2019 - 2021)\n"
                "B.Tech in Information Technology — VIT Vellore (2015 - 2019)",
            ),
            (
                "CERTIFICATIONS",
                "AWS Certified Machine Learning Specialty (2024)\nTensorFlow Developer Certificate (2022)",
            ),
        ],
    },
    {
        "filename": "Rohan_Mehta_Backend_TableLayout.docx",
        "format": "docx_table",
        "category": "Good Backend Fit (DOCX Table)",
        "name": "Rohan Mehta",
        "header": "rohan.mehta@example.com | +1 415-555-0192 | Austin, TX | github.com/rohanmehta",
        "summary": "Backend-focused Software Engineer (5 years) specializing in Python, Django, FastAPI, PostgreSQL, Docker, and AWS. Looking to deepen frontend TypeScript and React expertise.",
        "skill_rows": [
            ("Languages", "Python, SQL, JavaScript, Bash"),
            ("Backend", "FastAPI, Django, Flask, REST APIs, Celery, Microservices"),
            ("Data & Infra", "PostgreSQL, Redis, MongoDB, Docker, AWS, Linux, Git, CI/CD, Jenkins"),
            ("Testing", "pytest, Postman, API Testing, Unit Testing"),
        ],
        "experience": [
            "Backend Engineer — DataWeave Systems (Mar 2022 - Present)",
            "• Scaled Python FastAPI ingestion microservices processing 900k+ events/hour using Redis and PostgreSQL.",
            "• Migrated legacy monolith endpoints to Dockerized AWS ECS services, lowering infra spend by 28%.",
            "• Improved API p95 response time by 37% via SQL query tuning and caching.",
            "Software Developer — CloudLeaf (May 2020 - Feb 2022)",
            "• Developed Django REST APIs and automated pytest pipelines achieving 86% coverage.",
            "• Maintained Jenkins CI/CD workflows and PostgreSQL schema migrations.",
        ],
        "education": "B.S. in Computer Science — University of Texas at Dallas (2016 - 2020)",
    },
    {
        "filename": "Ananya_Verma_Product_Manager.pdf",
        "format": "pdf",
        "category": "Strong PM / Low Engineering Fit",
        "name": "Ananya Verma",
        "header": "ananya.verma@example.com | +91 99100 77812 | Gurugram, India | linkedin.com/in/ananya-verma-pm",
        "sections": [
            (
                "SUMMARY",
                "Technical Product Manager with 5+ years leading B2B SaaS analytics and API platform products. Focused on customer discovery, PRDs, OKRs, SQL analytics, and cross-functional execution.",
            ),
            (
                "CORE SKILLS",
                "Product Management, Product Roadmapping, PRDs & Specs, User Research, KPIs & OKRs, A/B Testing, Go-to-Market, Agile / Scrum, Cross-Functional Collaboration, Stakeholder Management, Figma, Jira / Linear, SQL, Mixpanel, Amplitude, Pricing & Monetization, API Testing (Postman)",
            ),
            (
                "EXPERIENCE",
                "Senior Product Manager — MetricFlow SaaS (Feb 2023 - Present)\n"
                "• Owned developer analytics roadmap across 3 engineering squads, growing ARR by $2.4M and reducing enterprise churn by 19%.\n"
                "• Authored 24+ PRDs and ran 18 A/B experiments driving a 27% lift in activation rate.\n"
                "• Led GTM launches and executive stakeholder alignment across Sales, Design, and Engineering.\n\n"
                "Product Manager — PayLink Digital (Jul 2020 - Jan 2023)\n"
                "• Conducted 60+ customer interviews and partnered with UX in Figma to redesign onboarding flows.\n"
                "• Queried product funnels with SQL and Amplitude to boost week-4 retention by 15%.",
            ),
            (
                "EDUCATION",
                "MBA in Product & Strategy — IIM Indore (2018 - 2020)\nB.Tech in Electronics — DTU Delhi (2014 - 2018)",
            ),
            (
                "CERTIFICATIONS",
                "Certified ScrumMaster (CSM) | PSPO I",
            ),
        ],
    },
    {
        "filename": "Kabir_Patel_Junior_Frontend.docx",
        "format": "docx",
        "category": "Potential Junior Fit",
        "name": "Kabir Patel",
        "header": "kabir.patel@example.com | +91 97123 66011 | Pune, India | github.com/kabirpatel-ui | linkedin.com/in/kabirpatel-fe",
        "sections": [
            (
                "Summary",
                "Energetic frontend developer with 1.8 years of experience crafting responsive UIs with React, JavaScript, TypeScript, HTML, CSS, and Tailwind CSS. Eager to grow into full-stack engineering.",
            ),
            (
                "Skills",
                "JavaScript, TypeScript, React, Next.js, HTML, CSS, Tailwind CSS, Vite, Git, Jest, Responsive Design, Figma, REST APIs, Firebase",
            ),
            (
                "Experience",
                "Frontend Developer — PixelMint Studio (Apr 2024 - Present)\n"
                "• Built reusable React and Tailwind CSS component library reducing UI dev turnaround by 30%.\n"
                "• Integrated REST APIs with TypeScript clients and wrote Jest unit tests for critical checkout forms.\n"
                "• Collaborated with designers in Figma to ensure mobile-first responsive layouts.",
            ),
            (
                "Projects",
                "TaskPulse Kanban Board\n"
                "• Built a Next.js, TypeScript, and Supabase task app with real-time updates and 95 Lighthouse performance score.",
            ),
            (
                "Education",
                "B.E. in Computer Science — Savitribai Phule Pune University (2020 - 2024)",
            ),
        ],
    },
    {
        "filename": "Vikram_Desai_Sales_Ops_Mismatch.txt",
        "format": "txt",
        "category": "Low Match Control Resume",
        "raw_text": """Vikram Desai
vikram.desai@example.com | +91 98111 00452 | Mumbai, India

SUMMARY
Results-oriented Regional Sales Operations Lead with 7 years of experience driving B2B distribution, vendor negotiations, Excel forecasting, and retail territory expansion.

SKILLS
Excel, Pivot Tables, Salesforce CRM, Power BI, Territory Planning, Negotiation, Stakeholder Management, Presentations, Project Management, SAP ERP

EXPERIENCE
Regional Sales Manager — ApexConsumer Pvt Ltd (2020 - Present)
- Grew West India distributor network by 38% across 140+ retail partners.
- Managed $8.5M annual quota and automated monthly pipeline dashboards in Excel and Power BI.

Area Sales Executive — Horizon Foods (2017 - 2020)
- Increased repeat order rates by 22% through structured account reviews and training.

EDUCATION
B.Com in Commerce — University of Mumbai (2014 - 2017)
""",
    },
]


def _render_pdf(sample: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
    )
    styles = getSampleStyleSheet()
    name_style = ParagraphStyle(
        "CandName", parent=styles["Title"], fontSize=18, spaceAfter=4, alignment=0
    )
    header_style = ParagraphStyle(
        "CandHeader", parent=styles["Normal"], fontSize=8.5, spaceAfter=10, textColor="#334155"
    )
    sec_style = ParagraphStyle(
        "SecHeading",
        parent=styles["Heading2"],
        fontSize=10.5,
        spaceBefore=8,
        spaceAfter=3,
        textColor="#0F766E",
    )
    body_style = ParagraphStyle(
        "Body", parent=styles["Normal"], fontSize=9.2, leading=13, spaceAfter=3
    )

    story: list[Any] = [
        Paragraph(sample["name"], name_style),
        Paragraph(sample["header"].replace("&", "&amp;"), header_style),
    ]
    for heading, content in sample["sections"]:
        story.append(Paragraph(heading, sec_style))
        for line in content.splitlines():
            escaped = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            story.append(Paragraph(escaped, body_style))
        story.append(Spacer(1, 2))
    doc.build(story)
    return buf.getvalue()


def _render_docx_plain(sample: dict[str, Any]) -> bytes:
    d = docx.Document()
    d.add_heading(sample["name"], level=0)
    d.add_paragraph(sample["header"])
    for heading, content in sample["sections"]:
        d.add_heading(heading, level=1)
        for line in content.splitlines():
            d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _render_docx_table(sample: dict[str, Any]) -> bytes:
    """Create a table-based DOCX layout to verify table extraction."""
    d = docx.Document()
    d.add_heading(sample["name"], level=0)
    d.add_paragraph(sample["header"])
    d.add_heading("SUMMARY", level=1)
    d.add_paragraph(sample["summary"])

    d.add_heading("TECHNICAL SKILLS", level=1)
    tbl = d.add_table(rows=0, cols=2)
    tbl.style = "Table Grid"
    for cat, val in sample["skill_rows"]:
        row_cells = tbl.add_row().cells
        row_cells[0].text = cat
        row_cells[1].text = val

    d.add_heading("EXPERIENCE", level=1)
    for line in sample["experience"]:
        d.add_paragraph(line)

    d.add_heading("EDUCATION", level=1)
    d.add_paragraph(sample["education"])

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def generate_sample_resumes() -> list[tuple[str, bytes]]:
    """Return list of (filename, bytes) for all built-in sample resumes."""
    items: list[tuple[str, bytes]] = []
    for sample in SAMPLE_RESUMES_DATA:
        fmt = sample["format"]
        if fmt == "pdf":
            data = _render_pdf(sample)
        elif fmt == "docx_table":
            data = _render_docx_table(sample)
        elif fmt == "docx":
            data = _render_docx_plain(sample)
        else:
            data = sample["raw_text"].encode("utf-8")
        items.append((sample["filename"], data))
    return items


def list_sample_metadata() -> dict[str, Any]:
    return {
        "resumes": [
            {
                "filename": s["filename"],
                "format": s["format"].replace("_table", " (table layout)"),
                "category": s["category"],
            }
            for s in SAMPLE_RESUMES_DATA
        ],
        "job_templates": [
            {
                "id": t["id"],
                "title": t["title"],
                "department": t["department"],
                "level": t["level"],
            }
            for t in DEFAULT_JOB_TEMPLATES
        ],
    }
