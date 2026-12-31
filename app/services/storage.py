"""Multi-tenant SQLAlchemy 2.0 repository supporting SQLite (local) and PostgreSQL (production)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    select,
    text,
    update,
)
from sqlalchemy.engine import Engine

from app.core.config import normalize_database_url, settings
from app.core.schemas import (
    AuthContext,
    CandidateStatus,
    JDAnalysis,
    JobTemplate,
    JobTemplateCreate,
    ParseFailure,
    RankedCandidate,
    ScoringWeights,
    ScreeningRun,
    ScreeningRunSummary,
    VerdictTier,
)
from app.core.security import (
    generate_api_key,
    generate_invite_token,
    hash_password,
    hash_token,
    slugify_org,
)
from app.services.ranker import compute_analytics
from app.services.samples import DEFAULT_JOB_TEMPLATES

metadata = MetaData()

organizations = Table(
    "organizations",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("slug", String(80), nullable=False, unique=True),
    Column("plan_id", String(24), nullable=False, default="free"),
    Column("razorpay_customer_id", String(80), nullable=True),
    Column("razorpay_subscription_id", String(80), nullable=True),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)

users = Table(
    "users",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("email", String(160), nullable=False, unique=True),
    Column("full_name", String(100), nullable=False),
    Column("password_hash", String(120), nullable=False),
    Column("role", String(20), nullable=False, default="owner"),
    Column("created_at", String(40), nullable=False),
    Column("last_login_at", String(40), nullable=True),
)
Index("idx_users_org", users.c.org_id)

screening_runs = Table(
    "screening_runs",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("created_by", String(40), nullable=True),
    Column("title", String(160), nullable=False),
    Column("job_title", String(160), nullable=False),
    Column("job_description", Text, nullable=False),
    Column("jd_analysis_json", Text, nullable=False),
    Column("weights_json", Text, nullable=False),
    Column("blind_mode", Integer, nullable=False, default=0),
    Column("failed_files_json", Text, nullable=False, default="[]"),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)
Index("idx_runs_org_created", screening_runs.c.org_id, screening_runs.c.created_at)

candidates = Table(
    "candidates",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("run_id", String(40), ForeignKey("screening_runs.id", ondelete="CASCADE"), nullable=False),
    Column("rank", Integer, nullable=False),
    Column("score", Float, nullable=False),
    Column("verdict", String(32), nullable=False),
    Column("status", String(24), nullable=False, default="new"),
    Column("notes", Text, nullable=False, default=""),
    Column("ai_brief", Text, nullable=True),
    Column("payload_json", Text, nullable=False),
)
Index("idx_candidates_run_rank", candidates.c.run_id, candidates.c.rank)

job_templates = Table(
    "job_templates",
    metadata,
    Column("id", String(48), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("title", String(140), nullable=False),
    Column("department", String(80), nullable=False),
    Column("level", String(60), nullable=False),
    Column("description", Text, nullable=False),
    Column("default_weights_json", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)
Index("idx_templates_org", job_templates.c.org_id)

invites = Table(
    "invites",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("email", String(160), nullable=False),
    Column("role", String(20), nullable=False),
    Column("token_hash", String(80), nullable=False, unique=True),
    Column("invited_by", String(40), nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("accepted_at", String(40), nullable=True),
    Column("created_at", String(40), nullable=False),
)

api_keys = Table(
    "api_keys",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("created_by", String(40), nullable=False),
    Column("name", String(80), nullable=False),
    Column("key_prefix", String(32), nullable=False),
    Column("key_hash", String(80), nullable=False, unique=True),
    Column("last_used_at", String(40), nullable=True),
    Column("created_at", String(40), nullable=False),
)
Index("idx_apikeys_org", api_keys.c.org_id)

usage_events = Table(
    "usage_events",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("event_type", String(40), nullable=False),
    Column("quantity", Integer, nullable=False, default=1),
    Column("month_key", String(7), nullable=False),
    Column("created_at", String(40), nullable=False),
)
Index("idx_usage_org_month", usage_events.c.org_id, usage_events.c.month_key, usage_events.c.event_type)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("id", String(40), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("actor_id", String(40), nullable=True),
    Column("actor_email", String(160), nullable=True),
    Column("action", String(64), nullable=False),
    Column("detail", Text, nullable=False, default=""),
    Column("created_at", String(40), nullable=False),
)
Index("idx_audit_org_created", audit_logs.c.org_id, audit_logs.c.created_at)

billing_orders = Table(
    "billing_orders",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("org_id", String(40), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
    Column("plan_id", String(24), nullable=False),
    Column("amount_paise", Integer, nullable=False),
    Column("currency", String(8), nullable=False, default="INR"),
    Column("status", String(24), nullable=False, default="created"),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _month_key() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


class StorageRepository:
    """Thread-safe multi-tenant repository powered by SQLAlchemy 2.0 Core."""

    def __init__(self, db_path: str | None = None, db_url: str | None = None) -> None:
        if db_url:
            resolved_url = normalize_database_url(db_url, settings.database_path)
        elif db_path:
            p = Path(db_path).resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            resolved_url = f"sqlite:///{p.as_posix()}"
        else:
            resolved_url = settings.effective_database_url

        self.database_url = resolved_url
        self.is_sqlite = resolved_url.startswith("sqlite:")

        connect_args = {"check_same_thread": False, "timeout": 15} if self.is_sqlite else {}
        self.engine: Engine = create_engine(
            resolved_url,
            connect_args=connect_args,
            pool_pre_ping=True,
            future=True,
        )
        if self.is_sqlite:
            from sqlalchemy import event

            @event.listens_for(self.engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _conn_record):
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys = ON;")
                cur.execute("PRAGMA journal_mode = WAL;")
                cur.close()

        metadata.create_all(self.engine)

    def ping(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def get_global_stats(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            orgs = conn.execute(select(func.count()).select_from(organizations)).scalar_one()
            runs = conn.execute(select(func.count()).select_from(screening_runs)).scalar_one()
            cands = conn.execute(select(func.count()).select_from(candidates)).scalar_one()
            return {"organizations": orgs, "runs": runs, "candidates": cands}

    # ------------------------------------------------------------------
    # Organizations, Users & Auth
    # ------------------------------------------------------------------

    def _seed_org_templates(self, conn, org_id: str) -> None:
        now = _now_iso()
        rows = [
            {
                "id": f"tpl-{org_id[-6:]}-{tpl['id'].replace('tpl-', '')}",
                "org_id": org_id,
                "title": tpl["title"],
                "department": tpl["department"],
                "level": tpl["level"],
                "description": tpl["description"],
                "default_weights_json": json.dumps(tpl["default_weights"]),
                "created_at": now,
                "updated_at": now,
            }
            for tpl in DEFAULT_JOB_TEMPLATES
        ]
        conn.execute(job_templates.insert(), rows)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        norm = email.strip().lower()
        with self.engine.connect() as conn:
            row = conn.execute(
                select(users).where(users.c.email == norm)
            ).mappings().first()
            return dict(row) if row else None

    def get_auth_context_for_user(self, user_id: str, auth_via: str = "session") -> AuthContext | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(
                    users.c.id.label("user_id"),
                    users.c.org_id,
                    users.c.email,
                    users.c.full_name,
                    users.c.role,
                    organizations.c.name.label("org_name"),
                    organizations.c.slug.label("org_slug"),
                    organizations.c.plan_id,
                )
                .select_from(users.join(organizations, users.c.org_id == organizations.c.id))
                .where(users.c.id == user_id)
            ).mappings().first()
            if not row:
                return None
            return AuthContext(**dict(row), auth_via=auth_via)

    def register_user(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        workspace_name: str | None = None,
        invite_token: str | None = None,
    ) -> AuthContext:
        norm_email = email.strip().lower()
        if self.get_user_by_email(norm_email):
            raise ValueError("An account with this email already exists.")

        now = _now_iso()
        user_id = f"usr-{uuid.uuid4().hex[:12]}"
        pw_hash = hash_password(password)

        with self.engine.begin() as conn:
            if invite_token and invite_token.strip():
                th = hash_token(invite_token.strip())
                inv = conn.execute(
                    select(invites).where(invites.c.token_hash == th)
                ).mappings().first()
                if not inv:
                    raise ValueError("Invalid workspace invite token.")
                if inv["accepted_at"]:
                    raise ValueError("This invite link has already been used.")
                if inv["expires_at"] < now:
                    raise ValueError("This invite link has expired.")
                if inv["email"].lower() != norm_email:
                    raise ValueError("Invite email does not match your registration email.")
                org_id = inv["org_id"]
                role = inv["role"]
                conn.execute(
                    update(invites).where(invites.c.id == inv["id"]).values(accepted_at=now)
                )
            else:
                org_id = f"org-{uuid.uuid4().hex[:12]}"
                org_display = (workspace_name or f"{full_name.strip().split()[0]}'s Workspace").strip()
                conn.execute(
                    organizations.insert().values(
                        id=org_id,
                        name=org_display,
                        slug=slugify_org(org_display),
                        plan_id="free",
                        created_at=now,
                        updated_at=now,
                    )
                )
                self._seed_org_templates(conn, org_id)
                role = "owner"

            conn.execute(
                users.insert().values(
                    id=user_id,
                    org_id=org_id,
                    email=norm_email,
                    full_name=full_name.strip(),
                    password_hash=pw_hash,
                    role=role,
                    created_at=now,
                    last_login_at=now,
                )
            )
            conn.execute(
                audit_logs.insert().values(
                    id=f"aud-{uuid.uuid4().hex[:12]}",
                    org_id=org_id,
                    actor_id=user_id,
                    actor_email=norm_email,
                    action="auth.register",
                    detail=f"Joined workspace as {role}",
                    created_at=now,
                )
            )

        ctx = self.get_auth_context_for_user(user_id)
        assert ctx is not None
        return ctx

    def record_login(self, user_id: str, org_id: str, email: str) -> None:
        now = _now_iso()
        with self.engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == user_id).values(last_login_at=now))
            conn.execute(
                audit_logs.insert().values(
                    id=f"aud-{uuid.uuid4().hex[:12]}",
                    org_id=org_id,
                    actor_id=user_id,
                    actor_email=email,
                    action="auth.login",
                    detail="Signed in via password",
                    created_at=now,
                )
            )

    def update_profile(
        self,
        ctx: AuthContext,
        *,
        full_name: str | None = None,
        workspace_name: str | None = None,
    ) -> AuthContext:
        now = _now_iso()
        with self.engine.begin() as conn:
            if full_name:
                conn.execute(
                    update(users).where(users.c.id == ctx.user_id).values(full_name=full_name.strip())
                )
            if workspace_name and ctx.role in ("owner", "admin"):
                conn.execute(
                    update(organizations)
                    .where(organizations.c.id == ctx.org_id)
                    .values(name=workspace_name.strip(), updated_at=now)
                )
        updated = self.get_auth_context_for_user(ctx.user_id, ctx.auth_via)
        assert updated is not None
        return updated

    def update_password(self, user_id: str, new_password: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                update(users)
                .where(users.c.id == user_id)
                .values(password_hash=hash_password(new_password))
            )

    # ------------------------------------------------------------------
    # Team Members & Invites
    # ------------------------------------------------------------------

    def list_members(self, org_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(
                    users.c.id,
                    users.c.email,
                    users.c.full_name,
                    users.c.role,
                    users.c.created_at,
                    users.c.last_login_at,
                )
                .where(users.c.org_id == org_id)
                .order_by(users.c.created_at.asc())
            ).mappings().all()
            return [dict(r) for r in rows]

    def count_members(self, org_id: str) -> int:
        with self.engine.connect() as conn:
            return int(
                conn.execute(
                    select(func.count()).select_from(users).where(users.c.org_id == org_id)
                ).scalar_one()
            )

    def create_invite(self, org_id: str, invited_by: str, email: str, role: str) -> dict[str, Any]:
        norm_email = email.strip().lower()
        if self.get_user_by_email(norm_email):
            raise ValueError("A user with this email already exists in TalentRank.")
        raw_token, token_digest = generate_invite_token()
        now = _now_iso()
        expires = (datetime.now(UTC) + timedelta(days=7)).isoformat()
        inv_id = f"inv-{uuid.uuid4().hex[:10]}"
        with self.engine.begin() as conn:
            conn.execute(
                invites.insert().values(
                    id=inv_id,
                    org_id=org_id,
                    email=norm_email,
                    role=role,
                    token_hash=token_digest,
                    invited_by=invited_by,
                    expires_at=expires,
                    created_at=now,
                )
            )
        return {
            "id": inv_id,
            "email": norm_email,
            "role": role,
            "invite_token": raw_token,
            "expires_at": expires,
        }

    def list_pending_invites(self, org_id: str) -> list[dict[str, Any]]:
        now = _now_iso()
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(invites.c.id, invites.c.email, invites.c.role, invites.c.expires_at, invites.c.created_at)
                .where(
                    invites.c.org_id == org_id,
                    invites.c.accepted_at.is_(None),
                    invites.c.expires_at > now,
                )
                .order_by(invites.c.created_at.desc())
            ).mappings().all()
            return [dict(r) for r in rows]

    def remove_member(self, org_id: str, member_id: str) -> bool:
        with self.engine.begin() as conn:
            target = conn.execute(
                select(users.c.role).where(users.c.id == member_id, users.c.org_id == org_id)
            ).first()
            if not target:
                return False
            if target[0] == "owner":
                raise ValueError("Cannot remove the workspace owner.")
            res = conn.execute(
                delete(users).where(users.c.id == member_id, users.c.org_id == org_id)
            )
            return res.rowcount > 0

    def revoke_invite(self, org_id: str, invite_id: str) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(invites).where(invites.c.id == invite_id, invites.c.org_id == org_id)
            )
            return res.rowcount > 0

    # ------------------------------------------------------------------
    # API Keys
    # ------------------------------------------------------------------

    def create_api_key(self, org_id: str, user_id: str, name: str) -> dict[str, Any]:
        raw_key, prefix, digest = generate_api_key()
        now = _now_iso()
        key_id = f"key-{uuid.uuid4().hex[:10]}"
        with self.engine.begin() as conn:
            conn.execute(
                api_keys.insert().values(
                    id=key_id,
                    org_id=org_id,
                    created_by=user_id,
                    name=name.strip(),
                    key_prefix=prefix,
                    key_hash=digest,
                    created_at=now,
                )
            )
        return {
            "id": key_id,
            "name": name.strip(),
            "key_prefix": prefix,
            "secret_key": raw_key,
            "created_at": now,
        }

    def list_api_keys(self, org_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(
                    api_keys.c.id,
                    api_keys.c.name,
                    api_keys.c.key_prefix,
                    api_keys.c.last_used_at,
                    api_keys.c.created_at,
                )
                .where(api_keys.c.org_id == org_id)
                .order_by(api_keys.c.created_at.desc())
            ).mappings().all()
            return [dict(r) for r in rows]

    def count_api_keys(self, org_id: str) -> int:
        with self.engine.connect() as conn:
            return int(
                conn.execute(
                    select(func.count()).select_from(api_keys).where(api_keys.c.org_id == org_id)
                ).scalar_one()
            )

    def revoke_api_key(self, org_id: str, key_id: str) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(api_keys).where(api_keys.c.id == key_id, api_keys.c.org_id == org_id)
            )
            return res.rowcount > 0

    def authenticate_api_key(self, raw_key: str) -> AuthContext | None:
        digest = hash_token(raw_key.strip())
        now = _now_iso()
        with self.engine.begin() as conn:
            key_row = conn.execute(
                select(api_keys.c.id, api_keys.c.org_id, api_keys.c.created_by)
                .where(api_keys.c.key_hash == digest)
            ).mappings().first()
            if not key_row:
                return None
            conn.execute(
                update(api_keys).where(api_keys.c.id == key_row["id"]).values(last_used_at=now)
            )
            row = conn.execute(
                select(
                    organizations.c.id.label("org_id"),
                    organizations.c.name.label("org_name"),
                    organizations.c.slug.label("org_slug"),
                    organizations.c.plan_id,
                ).where(organizations.c.id == key_row["org_id"])
            ).mappings().first()
            if not row:
                return None
            creator = conn.execute(
                select(users.c.id, users.c.email, users.c.full_name, users.c.role).where(
                    users.c.id == key_row["created_by"]
                )
            ).mappings().first()
            return AuthContext(
                user_id=creator["id"] if creator else key_row["created_by"],
                email=creator["email"] if creator else "api-key@workspace",
                full_name=creator["full_name"] if creator else "API Key",
                role=creator["role"] if creator else "recruiter",
                org_id=row["org_id"],
                org_name=row["org_name"],
                org_slug=row["org_slug"],
                plan_id=row["plan_id"],
                auth_via="api_key",
            )

    # ------------------------------------------------------------------
    # Usage Metering, Billing & Audit Logs
    # ------------------------------------------------------------------

    def record_usage(self, org_id: str, event_type: str, quantity: int = 1) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                usage_events.insert().values(
                    id=f"usg-{uuid.uuid4().hex[:12]}",
                    org_id=org_id,
                    event_type=event_type,
                    quantity=quantity,
                    month_key=_month_key(),
                    created_at=_now_iso(),
                )
            )

    def get_monthly_usage(self, org_id: str) -> dict[str, int]:
        mk = _month_key()
        with self.engine.connect() as conn:
            runs_used = conn.execute(
                select(func.coalesce(func.sum(usage_events.c.quantity), 0)).where(
                    usage_events.c.org_id == org_id,
                    usage_events.c.month_key == mk,
                    usage_events.c.event_type == "screening_run",
                )
            ).scalar_one()
            resumes_used = conn.execute(
                select(func.coalesce(func.sum(usage_events.c.quantity), 0)).where(
                    usage_events.c.org_id == org_id,
                    usage_events.c.month_key == mk,
                    usage_events.c.event_type == "resumes_parsed",
                )
            ).scalar_one()
            templates_cnt = conn.execute(
                select(func.count()).select_from(job_templates).where(job_templates.c.org_id == org_id)
            ).scalar_one()
            members_cnt = conn.execute(
                select(func.count()).select_from(users).where(users.c.org_id == org_id)
            ).scalar_one()
            keys_cnt = conn.execute(
                select(func.count()).select_from(api_keys).where(api_keys.c.org_id == org_id)
            ).scalar_one()
            return {
                "month": mk,
                "runs_used": int(runs_used or 0),
                "resumes_parsed": int(resumes_used or 0),
                "templates_count": int(templates_cnt or 0),
                "members_count": int(members_cnt or 0),
                "api_keys_count": int(keys_cnt or 0),
            }

    def set_org_plan(self, org_id: str, plan_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                update(organizations)
                .where(organizations.c.id == org_id)
                .values(plan_id=plan_id, updated_at=_now_iso())
            )

    def create_billing_order(self, order_id: str, org_id: str, plan_id: str, amount_paise: int) -> None:
        now = _now_iso()
        with self.engine.begin() as conn:
            conn.execute(
                billing_orders.insert().values(
                    id=order_id,
                    org_id=org_id,
                    plan_id=plan_id,
                    amount_paise=amount_paise,
                    currency="INR",
                    status="created",
                    created_at=now,
                    updated_at=now,
                )
            )

    def mark_billing_order_paid(self, order_id: str) -> str | None:
        with self.engine.begin() as conn:
            row = conn.execute(
                select(billing_orders).where(billing_orders.c.id == order_id)
            ).mappings().first()
            if not row:
                return None
            if row["status"] == "paid":
                return row["org_id"]
            now = _now_iso()
            conn.execute(
                update(billing_orders)
                .where(billing_orders.c.id == order_id)
                .values(status="paid", updated_at=now)
            )
            conn.execute(
                update(organizations)
                .where(organizations.c.id == row["org_id"])
                .values(plan_id=row["plan_id"], updated_at=now)
            )
            conn.execute(
                audit_logs.insert().values(
                    id=f"aud-{uuid.uuid4().hex[:12]}",
                    org_id=row["org_id"],
                    actor_email="razorpay-webhook",
                    action="billing.upgraded",
                    detail=f"Plan upgraded to {row['plan_id']} via order {order_id}",
                    created_at=now,
                )
            )
            return row["org_id"]

    def log_audit(
        self,
        org_id: str,
        action: str,
        detail: str = "",
        actor: AuthContext | None = None,
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                audit_logs.insert().values(
                    id=f"aud-{uuid.uuid4().hex[:12]}",
                    org_id=org_id,
                    actor_id=actor.user_id if actor else None,
                    actor_email=actor.email if actor else None,
                    action=action,
                    detail=detail[:500],
                    created_at=_now_iso(),
                )
            )

    def list_audit_logs(self, org_id: str, limit: int = 60) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(
                    audit_logs.c.id,
                    audit_logs.c.actor_email,
                    audit_logs.c.action,
                    audit_logs.c.detail,
                    audit_logs.c.created_at,
                )
                .where(audit_logs.c.org_id == org_id)
                .order_by(audit_logs.c.created_at.desc())
                .limit(limit)
            ).mappings().all()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Tenant-Scoped Screening Runs
    # ------------------------------------------------------------------

    def save_run(self, org_id: str, run: ScreeningRun, created_by: str | None = None) -> ScreeningRun:
        now = _now_iso()
        run.updated_at = now
        if run.analytics is None:
            run.analytics = compute_analytics(run.candidates, run.jd_analysis)

        with self.engine.begin() as conn:
            existing = conn.execute(
                select(screening_runs.c.id, screening_runs.c.org_id).where(
                    screening_runs.c.id == run.id
                )
            ).first()
            if existing and existing[1] != org_id:
                raise PermissionError("Cannot overwrite a run belonging to another workspace.")

            values = {
                "title": run.title,
                "job_title": run.job_title,
                "job_description": run.job_description,
                "jd_analysis_json": run.jd_analysis.model_dump_json(),
                "weights_json": run.weights.model_dump_json(),
                "blind_mode": 1 if run.blind_mode else 0,
                "failed_files_json": json.dumps([f.model_dump() for f in run.failed_files]),
                "updated_at": now,
            }
            if existing:
                conn.execute(
                    update(screening_runs)
                    .where(screening_runs.c.id == run.id, screening_runs.c.org_id == org_id)
                    .values(**values)
                )
            else:
                conn.execute(
                    screening_runs.insert().values(
                        id=run.id,
                        org_id=org_id,
                        created_by=created_by,
                        created_at=run.created_at,
                        **values,
                    )
                )

            conn.execute(
                delete(candidates).where(candidates.c.run_id == run.id, candidates.c.org_id == org_id)
            )
            if run.candidates:
                conn.execute(
                    candidates.insert(),
                    [
                        {
                            "id": c.id,
                            "org_id": org_id,
                            "run_id": run.id,
                            "rank": c.rank,
                            "score": c.score,
                            "verdict": c.verdict.value,
                            "status": c.status.value,
                            "notes": c.notes,
                            "ai_brief": c.ai_brief,
                            "payload_json": c.model_dump_json(),
                        }
                        for c in run.candidates
                    ],
                )
        return run

    def list_runs(self, org_id: str, search: str = "") -> list[ScreeningRunSummary]:
        with self.engine.connect() as conn:
            stmt = select(screening_runs).where(screening_runs.c.org_id == org_id)
            if search.strip():
                like = f"%{search.strip()}%"
                stmt = stmt.where(
                    (screening_runs.c.title.ilike(like)) | (screening_runs.c.job_title.ilike(like))
                )
            stmt = stmt.order_by(screening_runs.c.created_at.desc())
            rows = conn.execute(stmt).mappings().all()

            summaries: list[ScreeningRunSummary] = []
            for row in rows:
                cand_rows = conn.execute(
                    select(
                        candidates.c.rank,
                        candidates.c.score,
                        candidates.c.verdict,
                        candidates.c.status,
                        candidates.c.payload_json,
                    )
                    .where(candidates.c.run_id == row["id"], candidates.c.org_id == org_id)
                    .order_by(candidates.c.rank.asc())
                ).mappings().all()
                count = len(cand_rows)
                strong = sum(1 for r in cand_rows if r["verdict"] == VerdictTier.STRONG.value)
                shortlisted = sum(
                    1
                    for r in cand_rows
                    if r["status"] in (CandidateStatus.SHORTLISTED.value, CandidateStatus.INTERVIEW.value)
                )
                scores = [float(r["score"]) for r in cand_rows]
                avg_score = round(sum(scores) / count, 1) if count else 0.0
                top_score = round(max(scores), 1) if count else 0.0
                top_cand = "—"
                if cand_rows:
                    top_payload = json.loads(cand_rows[0]["payload_json"])
                    top_cand = (
                        top_payload.get("blind_label", "Candidate #01")
                        if row["blind_mode"]
                        else top_payload.get("candidate_name", "Unknown")
                    )
                summaries.append(
                    ScreeningRunSummary(
                        id=row["id"],
                        title=row["title"],
                        job_title=row["job_title"],
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        candidate_count=count,
                        strong_count=strong,
                        shortlisted_count=shortlisted,
                        avg_score=avg_score,
                        top_score=top_score,
                        top_candidate=top_cand,
                        blind_mode=bool(row["blind_mode"]),
                        weights=ScoringWeights.model_validate_json(row["weights_json"]),
                    )
                )
            return summaries

    def get_run(self, org_id: str, run_id: str) -> ScreeningRun | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(screening_runs).where(
                    screening_runs.c.id == run_id,
                    screening_runs.c.org_id == org_id,
                )
            ).mappings().first()
            if not row:
                return None

            cand_rows = conn.execute(
                select(candidates)
                .where(candidates.c.run_id == run_id, candidates.c.org_id == org_id)
                .order_by(candidates.c.rank.asc())
            ).mappings().all()

            cand_list = []
            for cr in cand_rows:
                cand = RankedCandidate.model_validate_json(cr["payload_json"])
                cand.status = CandidateStatus(cr["status"])
                cand.notes = cr["notes"]
                cand.ai_brief = cr["ai_brief"]
                cand_list.append(cand)

            jd_analysis = JDAnalysis.model_validate_json(row["jd_analysis_json"])
            weights = ScoringWeights.model_validate_json(row["weights_json"])
            failed = [
                ParseFailure.model_validate(item)
                for item in json.loads(row["failed_files_json"] or "[]")
            ]
            return ScreeningRun(
                id=row["id"],
                title=row["title"],
                job_title=row["job_title"],
                job_description=row["job_description"],
                jd_analysis=jd_analysis,
                weights=weights,
                blind_mode=bool(row["blind_mode"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                candidates=cand_list,
                failed_files=failed,
                analytics=compute_analytics(cand_list, jd_analysis),
            )

    def update_run_meta(
        self,
        org_id: str,
        run_id: str,
        *,
        title: str | None = None,
        blind_mode: bool | None = None,
    ) -> ScreeningRun | None:
        with self.engine.begin() as conn:
            existing = conn.execute(
                select(screening_runs.c.title, screening_runs.c.blind_mode).where(
                    screening_runs.c.id == run_id,
                    screening_runs.c.org_id == org_id,
                )
            ).first()
            if not existing:
                return None
            new_title = title if title is not None else existing[0]
            new_blind = (1 if blind_mode else 0) if blind_mode is not None else existing[1]
            conn.execute(
                update(screening_runs)
                .where(screening_runs.c.id == run_id, screening_runs.c.org_id == org_id)
                .values(title=new_title, blind_mode=new_blind, updated_at=_now_iso())
            )
        return self.get_run(org_id, run_id)

    def delete_run(self, org_id: str, run_id: str) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(screening_runs).where(
                    screening_runs.c.id == run_id,
                    screening_runs.c.org_id == org_id,
                )
            )
            return res.rowcount > 0

    def update_candidate(
        self,
        org_id: str,
        run_id: str,
        candidate_id: str,
        *,
        status: CandidateStatus | None = None,
        notes: str | None = None,
        ai_brief: str | None = None,
    ) -> RankedCandidate | None:
        with self.engine.begin() as conn:
            row = conn.execute(
                select(candidates).where(
                    candidates.c.org_id == org_id,
                    candidates.c.run_id == run_id,
                    candidates.c.id == candidate_id,
                )
            ).mappings().first()
            if not row:
                return None
            cand = RankedCandidate.model_validate_json(row["payload_json"])
            new_status = status if status is not None else CandidateStatus(row["status"])
            new_notes = notes if notes is not None else row["notes"]
            new_brief = ai_brief if ai_brief is not None else row["ai_brief"]
            cand.status = new_status
            cand.notes = new_notes
            cand.ai_brief = new_brief
            conn.execute(
                update(candidates)
                .where(
                    candidates.c.org_id == org_id,
                    candidates.c.run_id == run_id,
                    candidates.c.id == candidate_id,
                )
                .values(
                    status=new_status.value,
                    notes=new_notes,
                    ai_brief=new_brief,
                    payload_json=cand.model_dump_json(),
                )
            )
            conn.execute(
                update(screening_runs)
                .where(screening_runs.c.id == run_id, screening_runs.c.org_id == org_id)
                .values(updated_at=_now_iso())
            )
            return cand

    # ------------------------------------------------------------------
    # Tenant-Scoped Job Templates
    # ------------------------------------------------------------------

    def list_templates(self, org_id: str) -> list[JobTemplate]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(job_templates)
                .where(job_templates.c.org_id == org_id)
                .order_by(job_templates.c.created_at.desc())
            ).mappings().all()
            return [
                JobTemplate(
                    id=r["id"],
                    title=r["title"],
                    department=r["department"],
                    level=r["level"],
                    description=r["description"],
                    default_weights=ScoringWeights.model_validate_json(r["default_weights_json"]),
                    created_at=r["created_at"],
                    updated_at=r["updated_at"],
                )
                for r in rows
            ]

    def count_templates(self, org_id: str) -> int:
        with self.engine.connect() as conn:
            return int(
                conn.execute(
                    select(func.count()).select_from(job_templates).where(job_templates.c.org_id == org_id)
                ).scalar_one()
            )

    def create_template(self, org_id: str, data: JobTemplateCreate) -> JobTemplate:
        now = _now_iso()
        tpl = JobTemplate(
            id=f"tpl-{uuid.uuid4().hex[:10]}",
            title=data.title.strip(),
            department=data.department.strip(),
            level=data.level.strip(),
            description=data.description.strip(),
            default_weights=data.default_weights,
            created_at=now,
            updated_at=now,
        )
        with self.engine.begin() as conn:
            conn.execute(
                job_templates.insert().values(
                    id=tpl.id,
                    org_id=org_id,
                    title=tpl.title,
                    department=tpl.department,
                    level=tpl.level,
                    description=tpl.description,
                    default_weights_json=tpl.default_weights.model_dump_json(),
                    created_at=tpl.created_at,
                    updated_at=tpl.updated_at,
                )
            )
        return tpl

    def update_template(self, org_id: str, tpl_id: str, data: JobTemplateCreate) -> JobTemplate | None:
        now = _now_iso()
        with self.engine.begin() as conn:
            row = conn.execute(
                select(job_templates.c.created_at).where(
                    job_templates.c.id == tpl_id,
                    job_templates.c.org_id == org_id,
                )
            ).first()
            if not row:
                return None
            tpl = JobTemplate(
                id=tpl_id,
                title=data.title.strip(),
                department=data.department.strip(),
                level=data.level.strip(),
                description=data.description.strip(),
                default_weights=data.default_weights,
                created_at=row[0],
                updated_at=now,
            )
            conn.execute(
                update(job_templates)
                .where(job_templates.c.id == tpl_id, job_templates.c.org_id == org_id)
                .values(
                    title=tpl.title,
                    department=tpl.department,
                    level=tpl.level,
                    description=tpl.description,
                    default_weights_json=tpl.default_weights.model_dump_json(),
                    updated_at=tpl.updated_at,
                )
            )
            return tpl

    def delete_template(self, org_id: str, tpl_id: str) -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(job_templates).where(
                    job_templates.c.id == tpl_id,
                    job_templates.c.org_id == org_id,
                )
            )
            return res.rowcount > 0
