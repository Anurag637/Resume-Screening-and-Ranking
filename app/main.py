"""FastAPI application entrypoint for TalentRank Pro SaaS (v3)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.auth_routes import router as auth_router
from app.api.routes import router as api_router
from app.core.config import settings
from app.services.rate_limit import limiter


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if request.method == "POST":
            ip = _client_ip(request)
            if path in ("/api/auth/login", "/api/auth/register"):
                ok, retry = limiter.check(f"auth:{ip}", settings.rate_limit_auth_per_min)
                if not ok:
                    return JSONResponse(
                        {"detail": "Too many authentication attempts. Please slow down."},
                        status_code=429,
                        headers={"Retry-After": str(retry)},
                    )
            elif path in ("/api/screen", "/api/demo/screen"):
                ok, retry = limiter.check(f"screen:{ip}", settings.rate_limit_screen_per_min)
                if not ok:
                    return JSONResponse(
                        {"detail": "Screening rate limit exceeded. Please retry shortly."},
                        status_code=429,
                        headers={"Retry-After": str(retry)},
                    )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


def create_app() -> FastAPI:
    application = FastAPI(
        title=f"{settings.app_name} SaaS API",
        version=settings.app_version,
        description=settings.app_tagline,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(SecurityAndRateLimitMiddleware)
    application.include_router(auth_router)
    application.include_router(api_router)

    static_path = Path(settings.static_dir)
    if static_path.exists():
        application.mount("/static", StaticFiles(directory=str(static_path)), name="static")

    @application.get("/", include_in_schema=False)
    def serve_index():
        index_file = static_path / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"app": settings.app_name, "docs": "/api/docs"})

    @application.get("/favicon.ico", include_in_schema=False)
    def favicon():
        icon = static_path / "favicon.svg"
        if icon.exists():
            return FileResponse(str(icon), media_type="image/svg+xml")
        return JSONResponse({}, status_code=204)

    return application


app = create_app()
