"""Curated skill taxonomy, safe alias matching, and Job Description analyzer."""

from __future__ import annotations

import re
from collections import Counter

from app.core.schemas import EDUCATION_RANK, EducationLevel, JDAnalysis
from app.services.parser import (
    CERT_PATTERNS,
    EDUCATION_FIELDS,
    EDUCATION_PATTERNS,
)

# Canonical skill -> (category, list_of_aliases)
# Aliases are matched with symbol-safe boundaries; ambiguous single/short words get custom patterns below.
SKILL_TAXONOMY: dict[str, tuple[str, tuple[str, ...]]] = {
    # --- Programming Languages ---
    "Python": ("Languages", ("python", "python3", "py")),
    "JavaScript": ("Languages", ("javascript", "ecmascript", "es6", "es2020")),
    "TypeScript": ("Languages", ("typescript",)),
    "Java": ("Languages", ("java", "core java", "java 17", "java 21")),
    "C++": ("Languages", ("c++", "cpp")),
    "C#": ("Languages", ("c#", "csharp")),
    "Go": ("Languages", ("golang",)),
    "Rust": ("Languages", ("rust", "rustlang")),
    "SQL": ("Languages", ("sql", "t-sql", "pl/sql", "plsql")),
    "R": ("Languages", ("rstudio", "r programming", "r language")),
    "C": ("Languages", ("c programming", "c language", "embedded c")),
    "Kotlin": ("Languages", ("kotlin",)),
    "Swift": ("Languages", ("swift", "swiftui")),
    "PHP": ("Languages", ("php", "laravel")),
    "Ruby": ("Languages", ("ruby", "ruby on rails", "rails")),
    "Scala": ("Languages", ("scala",)),
    "Bash / Shell": ("Languages", ("bash", "shell scripting", "zsh", "powershell")),
    "HTML": ("Languages", ("html", "html5")),
    "CSS": ("Languages", ("css", "css3", "scss", "sass")),
    "Objective-C": ("Languages", ("objective-c", "obj-c")),
    "Dart": ("Languages", ("dart",)),
    "MATLAB": ("Languages", ("matlab",)),
    "Julia": ("Languages", ("julia",)),
    # --- Frontend ---
    "React": ("Frontend", ("react", "reactjs", "react.js")),
    "Next.js": ("Frontend", ("next.js", "nextjs")),
    "Vue.js": ("Frontend", ("vue", "vue.js", "vuejs")),
    "Nuxt.js": ("Frontend", ("nuxt", "nuxt.js", "nuxtjs")),
    "Angular": ("Frontend", ("angular", "angularjs")),
    "Svelte": ("Frontend", ("svelte", "sveltekit")),
    "Redux": ("Frontend", ("redux", "redux toolkit")),
    "Zustand": ("Frontend", ("zustand",)),
    "Tailwind CSS": ("Frontend", ("tailwind", "tailwindcss", "tailwind css")),
    "Bootstrap": ("Frontend", ("bootstrap",)),
    "Material UI": ("Frontend", ("material ui", "mui")),
    "Webpack": ("Frontend", ("webpack",)),
    "Vite": ("Frontend", ("vite", "vitejs")),
    "WebSockets": ("Frontend", ("websocket", "websockets", "socket.io")),
    "Accessibility (a11y)": ("Frontend", ("accessibility", "a11y", "wcag", "aria")),
    "Responsive Design": ("Frontend", ("responsive design", "mobile-first")),
    "Storybook": ("Frontend", ("storybook",)),
    "Three.js": ("Frontend", ("three.js", "threejs", "webgl")),
    # --- Backend & APIs ---
    "Node.js": ("Backend & APIs", ("node.js", "nodejs", "node js")),
    "Express.js": ("Backend & APIs", ("express.js", "expressjs")),
    "NestJS": ("Backend & APIs", ("nestjs", "nest.js")),
    "FastAPI": ("Backend & APIs", ("fastapi", "fast api")),
    "Django": ("Backend & APIs", ("django", "django rest framework", "drf")),
    "Flask": ("Backend & APIs", ("flask",)),
    "Spring Boot": ("Backend & APIs", ("spring boot", "springboot", "spring framework")),
    ".NET": ("Backend & APIs", (".net", "asp.net", "dotnet", ".net core")),
    "REST APIs": ("Backend & APIs", ("rest api", "rest apis", "restful", "restful api", "restful apis")),
    "GraphQL": ("Backend & APIs", ("graphql", "apollo graphql")),
    "gRPC": ("Backend & APIs", ("grpc", "protobuf", "protocol buffers")),
    "Microservices": ("Backend & APIs", ("microservices", "microservice architecture")),
    "Event-Driven Architecture": (
        "Backend & APIs",
        ("event-driven", "event driven architecture", "pub/sub", "pubsub"),
    ),
    "Apache Kafka": ("Backend & APIs", ("kafka", "apache kafka")),
    "RabbitMQ": ("Backend & APIs", ("rabbitmq", "rabbit mq")),
    "Celery": ("Backend & APIs", ("celery",)),
    "Nginx": ("Backend & APIs", ("nginx",)),
    "System Design": ("Backend & APIs", ("system design", "distributed systems", "high availability")),
    "OAuth / JWT": ("Backend & APIs", ("oauth", "oauth2", "oidc", "jwt", "sso", "saml")),
    "Streamlit": ("Backend & APIs", ("streamlit",)),
    "Gradio": ("Backend & APIs", ("gradio",)),
    # --- Databases & Caching ---
    "PostgreSQL": ("Databases", ("postgresql", "postgres", "psql")),
    "MySQL": ("Databases", ("mysql", "mariadb")),
    "MongoDB": ("Databases", ("mongodb", "mongo db")),
    "Redis": ("Databases", ("redis",)),
    "SQLite": ("Databases", ("sqlite", "sqlite3")),
    "Oracle DB": ("Databases", ("oracle db", "oracle database", "oracle sql")),
    "SQL Server": ("Databases", ("sql server", "mssql", "ms sql")),
    "DynamoDB": ("Databases", ("dynamodb", "dynamo db")),
    "Cassandra": ("Databases", ("cassandra",)),
    "Elasticsearch": ("Databases", ("elasticsearch", "elastic search", "opensearch")),
    "Supabase": ("Databases", ("supabase",)),
    "Firebase": ("Databases", ("firebase", "firestore")),
    "Prisma": ("Databases", ("prisma",)),
    "SQLAlchemy": ("Databases", ("sqlalchemy",)),
    "Vector Databases": (
        "Databases",
        ("pinecone", "weaviate", "qdrant", "chroma", "chromadb", "milvus", "faiss", "pgvector", "vector database", "vector db"),
    ),
    "Snowflake": ("Databases", ("snowflake",)),
    "BigQuery": ("Databases", ("bigquery", "big query")),
    "Redshift": ("Databases", ("redshift",)),
    # --- Data, Analytics & AI/ML ---
    "Machine Learning": ("Data & AI/ML", ("machine learning", "ml engineering", "ml models")),
    "Deep Learning": ("Data & AI/ML", ("deep learning", "neural networks", "cnn", "rnn", "transformers")),
    "NLP": ("Data & AI/ML", ("nlp", "natural language processing", "text mining", "spacy", "nltk")),
    "Computer Vision": ("Data & AI/ML", ("computer vision", "opencv", "object detection", "yolo")),
    "LLMs": ("Data & AI/ML", ("llm", "llms", "large language model", "large language models", "gpt", "claude", "gemini")),
    "Generative AI": ("Data & AI/ML", ("generative ai", "genai", "gen ai")),
    "RAG": ("Data & AI/ML", ("rag", "retrieval-augmented generation", "retrieval augmented generation")),
    "LangChain": ("Data & AI/ML", ("langchain", "langgraph", "llamaindex")),
    "PyTorch": ("Data & AI/ML", ("pytorch",)),
    "TensorFlow": ("Data & AI/ML", ("tensorflow", "keras")),
    "scikit-learn": ("Data & AI/ML", ("scikit-learn", "sklearn", "scikit learn")),
    "XGBoost / LightGBM": ("Data & AI/ML", ("xgboost", "lightgbm", "catboost")),
    "Hugging Face": ("Data & AI/ML", ("hugging face", "huggingface")),
    "Pandas": ("Data & AI/ML", ("pandas",)),
    "NumPy": ("Data & AI/ML", ("numpy",)),
    "SciPy": ("Data & AI/ML", ("scipy",)),
    "Apache Spark": ("Data & AI/ML", ("spark", "apache spark", "pyspark")),
    "Apache Airflow": ("Data & AI/ML", ("airflow", "apache airflow")),
    "dbt": ("Data & AI/ML", ("dbt", "data build tool")),
    "ETL / Data Pipelines": ("Data & AI/ML", ("etl", "elt", "data pipeline", "data pipelines", "data engineering")),
    "MLOps": ("Data & AI/ML", ("mlops", "mlflow", "kubeflow", "sagemaker", "vertex ai", "model deployment")),
    "Feature Engineering": ("Data & AI/ML", ("feature engineering", "model evaluation")),
    "A/B Testing": ("Data & AI/ML", ("a/b testing", "ab testing", "experimentation", "hypothesis testing")),
    "Statistics": ("Data & AI/ML", ("statistics", "statistical modeling", "bayesian", "regression")),
    "Data Visualization": ("Data & AI/ML", ("data visualization", "matplotlib", "seaborn", "plotly", "d3.js", "recharts")),
    "Tableau": ("Data & AI/ML", ("tableau",)),
    "Power BI": ("Data & AI/ML", ("power bi", "powerbi")),
    "Looker": ("Data & AI/ML", ("looker", "looker studio")),
    "Excel": ("Data & AI/ML", ("excel", "microsoft excel", "pivot tables", "vlookup")),
    "Prompt Engineering": ("Data & AI/ML", ("prompt engineering", "fine-tuning", "lora", "peft")),
    "Embeddings": ("Data & AI/ML", ("embeddings", "semantic search", "vector embeddings")),
    "Data Warehousing": ("Data & AI/ML", ("data warehouse", "data warehousing", "lakehouse", "databricks", "delta lake")),
    "SQL Analytics": ("Data & AI/ML", ("business intelligence", "bi dashboards", "cohort analysis", "funnel analysis")),
    # --- Cloud & DevOps ---
    "AWS": ("Cloud & DevOps", ("aws", "amazon web services", "ec2", "s3", "lambda", "ecs", "eks", "cloudformation")),
    "Google Cloud": ("Cloud & DevOps", ("gcp", "google cloud", "google cloud platform", "cloud run", "gke")),
    "Azure": ("Cloud & DevOps", ("azure", "microsoft azure", "aks")),
    "Docker": ("Cloud & DevOps", ("docker", "dockerfile", "containerization", "containers")),
    "Kubernetes": ("Cloud & DevOps", ("kubernetes", "k8s", "helm")),
    "Terraform": ("Cloud & DevOps", ("terraform", "iac", "infrastructure as code", "pulumi")),
    "Ansible": ("Cloud & DevOps", ("ansible",)),
    "CI/CD": ("Cloud & DevOps", ("ci/cd", "cicd", "continuous integration", "continuous deployment", "continuous delivery")),
    "GitHub Actions": ("Cloud & DevOps", ("github actions", "gh actions")),
    "GitLab CI": ("Cloud & DevOps", ("gitlab ci", "gitlab ci/cd")),
    "Jenkins": ("Cloud & DevOps", ("jenkins",)),
    "Git": ("Cloud & DevOps", ("git", "github", "gitlab", "bitbucket")),
    "Linux": ("Cloud & DevOps", ("linux", "ubuntu", "unix", "debian")),
    "Observability": ("Cloud & DevOps", ("prometheus", "grafana", "datadog", "opentelemetry", "observability", "elk stack", "splunk", "sentry")),
    "Serverless": ("Cloud & DevOps", ("serverless", "aws lambda", "cloudflare workers")),
    "Vercel / Netlify": ("Cloud & DevOps", ("vercel", "netlify", "render", "railway", "fly.io")),
    "SRE": ("Cloud & DevOps", ("sre", "site reliability", "incident response", "slo", "sli", "sla")),
    "Cloudflare": ("Cloud & DevOps", ("cloudflare", "cdn")),
    # --- Mobile ---
    "React Native": ("Mobile", ("react native", "expo")),
    "Flutter": ("Mobile", ("flutter",)),
    "Android": ("Mobile", ("android", "jetpack compose", "android sdk")),
    "iOS": ("Mobile", ("ios", "uikit", "xcode")),
    # --- Security & Testing / QA ---
    "Automated Testing": ("Testing & Security", ("pytest", "jest", "vitest", "mocha", "junit", "unit testing", "integration testing", "tdd")),
    "End-to-End Testing": ("Testing & Security", ("playwright", "cypress", "selenium", "e2e testing")),
    "API Testing": ("Testing & Security", ("postman", "api testing", "swagger", "openapi")),
    "Load Testing": ("Testing & Security", ("k6", "jmeter", "locust", "load testing", "performance testing")),
    "AppSec / OWASP": ("Testing & Security", ("owasp", "appsec", "security testing", "penetration testing", "vulnerability assessment", "sast", "dast")),
    "Cybersecurity": ("Testing & Security", ("cybersecurity", "infosec", "siem", "soc", "zero trust", "iam", "encryption")),
    "Compliance": ("Testing & Security", ("gdpr", "hipaa", "soc 2", "soc2", "iso 27001", "pci-dss")),
    "Code Review": ("Testing & Security", ("code review", "pair programming", "static analysis", "sonarqube")),
    # --- Product, Design & Delivery ---
    "Product Management": ("Product & Design", ("product management", "product manager", "product strategy", "product vision")),
    "Product Roadmapping": ("Product & Design", ("roadmap", "roadmapping", "product roadmap")),
    "User Research": ("Product & Design", ("user research", "usability testing", "customer interviews", "user interviews")),
    "PRDs & Specs": ("Product & Design", ("prd", "product requirements", "functional specs", "user stories")),
    "KPIs & OKRs": ("Product & Design", ("okrs", "okr", "kpis", "kpi", "north star metric", "product metrics")),
    "Go-to-Market": ("Product & Design", ("go-to-market", "gtm", "product launch")),
    "UI/UX Design": ("Product & Design", ("ui/ux", "ux design", "ui design", "wireframing", "prototyping", "design systems")),
    "Figma": ("Product & Design", ("figma", "sketch", "adobe xd")),
    "Jira / Linear": ("Product & Design", ("jira", "linear", "confluence", "asana", "trello", "notion")),
    "Agile / Scrum": ("Product & Design", ("agile", "scrum", "kanban", "sprint planning", "backlog prioritization")),
    "Pricing & Monetization": ("Product & Design", ("pricing strategy", "monetization", "saas metrics", "arr", "mrr", "churn")),
    "SQL / Analytics Tools": ("Product & Design", ("amplitude", "mixpanel", "google analytics", "ga4", "segment", "posthog")),
    "SEO / Growth": ("Product & Design", ("seo", "conversion rate optimization", "cro", "growth hacking", "retention")),
    # --- Leadership & Soft Skills ---
    "Cross-Functional Collaboration": (
        "Leadership & Soft Skills",
        ("cross-functional", "cross functional", "stakeholder management", "stakeholder alignment"),
    ),
    "Technical Leadership": (
        "Leadership & Soft Skills",
        ("tech lead", "technical leadership", "engineering leadership", "architecture review"),
    ),
    "Mentoring & Coaching": ("Leadership & Soft Skills", ("mentoring", "mentorship", "coaching", "onboarding")),
    "Communication": ("Leadership & Soft Skills", ("communication skills", "executive communication", "presentations", "written communication")),
    "Project Management": ("Leadership & Soft Skills", ("project management", "program management", "delivery management")),
    "Problem Solving": ("Leadership & Soft Skills", ("problem solving", "problem-solving", "root cause analysis", "analytical skills")),
    "Ownership": ("Leadership & Soft Skills", ("end-to-end ownership", "ownership", "self-starter", "ambiguity")),
}

# Custom context-aware regexes for ambiguous short/case-sensitive tokens
_CUSTOM_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "Go": [
        # Case-sensitive standalone "Go" in technical lists or role phrasing
        re.compile(r"(?:[,/|(\s]|^)Go(?=[,/|)\s]|$)(?!\s+(?:to|through|beyond|ahead|live|back|up|down|with\s+the))"),
    ],
    "R": [
        re.compile(r"(?:[,/|(\s]|^)R(?=\s*[,/|)\]])"),
        re.compile(r"\bR\s+and\s+Python\b|\bPython\s*(?:,|/|&|and)\s*R\b"),
    ],
    "C": [
        re.compile(r"\bC\s*/\s*C\+\+\b"),
        re.compile(r"(?:[,/|(\s]|^)C(?=\s*[,/|)])(?!\s*-?\s*(?:level|suite|section))"),
    ],
    "Java": [
        # Ensure "JavaScript" doesn't trigger Java
        re.compile(r"(?<![A-Za-z0-9])java(?![A-Za-z0-9])", re.I),
    ],
}

# Compile symbol-safe patterns for all taxonomy entries
def _compile_alias(alias: str) -> re.Pattern[str]:
    escaped = re.escape(alias)
    # Use custom negative lookbehind/ahead against identifier characters only
    # (so C++, C#, .NET, CI/CD, Node.js match cleanly!)
    return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)


_COMPILED_TAXONOMY: list[tuple[str, str, list[re.Pattern[str]]]] = []
for _canonical, (_cat, _aliases) in SKILL_TAXONOMY.items():
    patterns = [_compile_alias(a) for a in _aliases]
    if _canonical in _CUSTOM_PATTERNS:
        if _canonical == "Java":
            # Replace raw "java" alias with guarded regex
            patterns = list(_CUSTOM_PATTERNS["Java"]) + [
                _compile_alias(a) for a in _aliases if a.lower() != "java"
            ]
        else:
            patterns.extend(_CUSTOM_PATTERNS[_canonical])
    _COMPILED_TAXONOMY.append((_canonical, _cat, patterns))

# Precompute category lookup
SKILL_TO_CATEGORY: dict[str, str] = {
    canonical: cat for canonical, (cat, _) in SKILL_TAXONOMY.items()
}

# ---------------------------------------------------------------------------
# Public Skill Extraction
# ---------------------------------------------------------------------------


def extract_skills(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Return (sorted unique canonical skills, category -> skills dict)."""
    if not text or not text.strip():
        return [], {}

    found: list[str] = []
    by_category: dict[str, list[str]] = {}

    for canonical, category, patterns in _COMPILED_TAXONOMY:
        matched = False
        for pat in patterns:
            if canonical == "Go" and pat.pattern.startswith("(?:[,/|"):
                # Require at least one tech clue in Go match context to prevent "Go Market" etc.
                for m in pat.finditer(text):
                    window = text[max(0, m.start() - 25) : min(len(text), m.end() + 25)].lower()
                    if any(
                        clue in window
                        for clue in (
                            "python",
                            "rust",
                            "java",
                            "node",
                            "docker",
                            "k8s",
                            "kubernetes",
                            "backend",
                            "api",
                            "sql",
                            "c++",
                            "typescript",
                            "services",
                            "golang",
                            "languages",
                            "skills",
                        )
                    ):
                        matched = True
                        break
            elif canonical == "Java":
                # Avoid matching "java" if preceded/followed by script
                if pat.search(text):
                    matched = True
            elif canonical == "R" and pat.pattern.startswith("(?:[,/|"):
                for m in pat.finditer(text):
                    window = text[max(0, m.start() - 30) : min(len(text), m.end() + 30)].lower()
                    if any(
                        clue in window
                        for clue in (
                            "python",
                            "sql",
                            "sas",
                            "stata",
                            "matlab",
                            "statistics",
                            "pandas",
                            "data",
                            "spark",
                            "tableau",
                            "skills",
                            "r,",
                            "r/",
                            "rstudio",
                        )
                    ):
                        matched = True
                        break
            else:
                if pat.search(text):
                    matched = True
            if matched:
                break

        if matched:
            # Extra sanity check: "Git" should not double-fire only from "GitHub Actions" if user only wrote "GitHub Actions"?
            # Wait: someone using GitHub Actions almost always knows Git, so keeping Git is actually accurate.
            found.append(canonical)
            by_category.setdefault(category, []).append(canonical)

    # Disambiguate "React" vs "React Native" only if text says exclusively "React Native"
    if "React Native" in found and "React" in found:
        cleaned = re.sub(r"react\s+native", " ", text, flags=re.I)
        if not re.search(r"(?<![A-Za-z0-9])react(?:js|\.js)?(?![A-Za-z0-9])", cleaned, re.I):
            found.remove("React")
            if "Frontend" in by_category and "React" in by_category["Frontend"]:
                by_category["Frontend"].remove("React")
                if not by_category["Frontend"]:
                    del by_category["Frontend"]

    found_sorted = sorted(set(found))
    cats_sorted = {k: sorted(set(v)) for k, v in sorted(by_category.items())}
    return found_sorted, cats_sorted


def get_skill_aliases(skill: str) -> list[str]:
    """Return lowercase aliases for matching evidence snippets & highlighting."""
    if skill not in SKILL_TAXONOMY:
        return [skill.lower()]
    _, aliases = SKILL_TAXONOMY[skill]
    return list(dict.fromkeys([skill.lower(), *[a.lower() for a in aliases]]))


# ---------------------------------------------------------------------------
# Job Description Analyzer
# ---------------------------------------------------------------------------

_REQUIRED_HEADING_RE = re.compile(
    r"^(?:#*\s*)?(?:required(?:\s+skills|\s+qualifications|\s+experience)?|must[\s\-]haves?|minimum\s+qualifications|core\s+requirements|requirements|what\s+you(?:'ll|\s+will)?\s+bring|who\s+you\s+are|basic\s+qualifications|key\s+skills|technical\s+skills)\s*[:\-]?\s*$",
    re.I,
)
_PREFERRED_HEADING_RE = re.compile(
    r"^(?:#*\s*)?(?:preferred(?:\s+skills|\s+qualifications|\s+experience)?|nice[\s\-]to[\s\-]haves?|bonus(?:\s+points|\s+skills)?|good\s+to\s+have|plus|pluses|optional|desired|additional\s+qualifications|preferred\s+but\s+not\s+required)\s*[:\-]?\s*$",
    re.I,
)
_NEUTRAL_HEADING_RE = re.compile(
    r"^(?:#*\s*)?(?:about(?:\s+the\s+role|\s+us|\s+company)?|overview|role\s+summary|responsibilities|what\s+you(?:'ll|\s+will)\s+do|day\s+to\s+day|benefits|perks|compensation|salary|how\s+to\s+apply|equal\s+opportunity)\s*[:\-]?\s*$",
    re.I,
)
_JD_YEARS_RE = re.compile(
    r"\b(?:at\s+least\s+|minimum\s+(?:of\s+)?|min\.?\s+)?(\d{1,2})\s*(?:\+|-\s*\d{1,2}|to\s*\d{1,2})?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:relevant\s+|hands[\s\-]on\s+|industry\s+|professional\s+|experience|building|working|in\b)",
    re.I,
)
_JD_TITLE_EXPLICIT_RE = re.compile(
    r"^(?:job\s+title|role|position|title)\s*:\s*(.{3,80})$", re.I | re.MULTILINE
)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "for", "from", "has", "have",
    "in", "into", "is", "it", "its", "of", "on", "or", "our", "such", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "to", "was", "we", "were", "will", "with",
    "you", "your", "all", "any", "also", "able", "across", "about", "build", "building", "company",
    "days", "equal", "experience", "fast", "good", "great", "including", "join", "knowledge",
    "looking", "make", "minimum", "must", "need", "new", "nice", "opportunity", "paced", "plus",
    "preferred", "qualifications", "required", "requirements", "responsibilities", "role",
    "seeking", "skills", "strong", "team", "understanding", "using", "work", "working", "year",
    "years", "ability", "benefits", "candidate", "culture", "diverse", "employer", "environment",
    "gender", "help", "high", "ideal", "impact", "inclusive", "job", "level", "like", "more",
    "not", "one", "other", "own", "part", "passion", "people", "position", "proven",
    "race", "religion", "remote", "salary", "status", "success", "support", "through", "time",
    "veteran", "well", "what", "who", "within", "world", "write", "written", "hands",
}


def _split_jd_buckets(jd_text: str) -> tuple[str, str, str]:
    required_lines: list[str] = []
    preferred_lines: list[str] = []
    general_lines: list[str] = []

    bucket = "general"
    for line in jd_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _PREFERRED_HEADING_RE.match(stripped):
            bucket = "preferred"
            continue
        if _REQUIRED_HEADING_RE.match(stripped):
            bucket = "required"
            continue
        if _NEUTRAL_HEADING_RE.match(stripped):
            bucket = "general"
            continue
        # Inline cues like "Bonus: Kubernetes, Terraform"
        low = stripped.lower()
        if re.match(r"^(?:preferred|nice[\s\-]to[\s\-]have|bonus|plus)\s*:", low):
            preferred_lines.append(stripped)
            continue
        if re.match(r"^(?:required|must[\s\-]have)\s*:", low):
            required_lines.append(stripped)
            continue

        if bucket == "required":
            required_lines.append(stripped)
        elif bucket == "preferred":
            preferred_lines.append(stripped)
        else:
            general_lines.append(stripped)

    return "\n".join(required_lines), "\n".join(preferred_lines), "\n".join(general_lines)


def _infer_jd_title(jd_text: str, explicit_title: str | None = None) -> str:
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()
    m = _JD_TITLE_EXPLICIT_RE.search(jd_text)
    if m:
        return m.group(1).strip()
    for line in jd_text.splitlines():
        cleaned = re.sub(r"^#+\s*", "", line).strip()
        if not cleaned:
            continue
        if 3 <= len(cleaned) <= 72 and len(cleaned.split()) <= 9:
            return cleaned.rstrip(":")
        break
    return "Untitled Role"


def _extract_top_keywords(text: str, limit: int = 16) -> list[str]:
    words = re.findall(r"\b[a-zA-Z][a-zA-Z0-9+#.\-]{2,24}\b", text.lower())
    filtered = [w.strip(".-") for w in words if w.strip(".-") not in _STOPWORDS and len(w.strip(".-")) >= 3]
    counts = Counter(filtered)
    return [word for word, _ in counts.most_common(limit)]


def analyze_job_description(jd_text: str, title: str | None = None) -> JDAnalysis:
    """Parse a job description into structured requirements and canonical skills."""
    text = (jd_text or "").strip()
    role_title = _infer_jd_title(text, title)
    if not text:
        return JDAnalysis(title=role_title, raw_text="")

    req_block, pref_block, _gen_block = _split_jd_buckets(text)
    all_skills, all_cats = extract_skills(text)
    req_skills_raw, _ = extract_skills(req_block)
    pref_skills_raw, _ = extract_skills(pref_block)

    # Skills in both required and preferred count as required
    req_set = set(req_skills_raw)
    pref_set = set(pref_skills_raw) - req_set

    # If JD has no explicit section headers, treat all detected skills as required
    if not req_set and not pref_set:
        req_set = set(all_skills)
    else:
        # Skills appearing in general text (e.g., title/overview) not explicitly preferred
        # are promoted to preferred only if not already required
        leftover = set(all_skills) - req_set - pref_set
        if len(req_set) < 2:
            req_set |= leftover
        else:
            pref_set |= leftover

    # Minimum years experience
    years_hits = [float(m.group(1)) for m in _JD_YEARS_RE.finditer(text)]
    years_hits = [y for y in years_hits if 0.5 <= y <= 25.0]
    min_years = min(years_hits) if years_hits else None

    # Required education (take lowest stated degree threshold if "Bachelor's or Master's", else highest in required section)
    edu_pool = req_block if req_block else text
    found_edus: list[EducationLevel] = []
    for level, pat in EDUCATION_PATTERNS:
        if pat.search(edu_pool):
            found_edus.append(level)
    if found_edus:
        # e.g., "Bachelor's required, Master's preferred" -> Bachelor's minimum
        required_edu = min(found_edus, key=lambda lvl: EDUCATION_RANK[lvl])
    else:
        required_edu = EducationLevel.NONE

    edu_fields = [label for label, pat in EDUCATION_FIELDS.items() if pat.search(edu_pool)]
    certs = [label for label, pat in CERT_PATTERNS if pat.search(text)]
    # Remove generic AWS Certified if specific exists
    if any(c.startswith("AWS Certified ") for c in certs) and "AWS Certified" in certs:
        certs.remove("AWS Certified")

    keywords = _extract_top_keywords(text, limit=18)

    return JDAnalysis(
        title=role_title,
        raw_text=text,
        required_skills=sorted(req_set),
        preferred_skills=sorted(pref_set),
        all_skills=all_skills,
        skill_categories=all_cats,
        min_years_experience=min_years,
        required_education=required_edu,
        education_fields=edu_fields,
        certifications=list(dict.fromkeys(certs)),
        keywords=keywords,
        word_count=len(text.split()),
    )


def enrich_parsed_resume_skills(resume) -> None:
    """Populate canonical skills and categories onto a ParsedResume in-place."""
    skills, cats = extract_skills(resume.raw_text)
    resume.skills = skills
    resume.skill_categories = cats
