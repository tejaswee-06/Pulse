"""PULSE backend (FastAPI).  Run:  uvicorn app.main:app --reload   (from the backend/ directory)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import admin, customers, payments, connectors, sales, assurance, demo, pages, copilot
from .api import growth, internal, voice
from .api.deps import get_ctx
from .config import Settings, load_settings
from .context import AppContext, ClientFactory, default_client_factory
from .database import Base, make_engine, make_session_factory
from .p1_bridge import ensure_p1_importable
from .services.reconcile import reconcile_unresolved
from .webhooks import paytm as paytm_webhooks
from .webhooks import providers as provider_webhooks

log = logging.getLogger("pulse")

FEED_SCOPE = ("Unified, merchant-authorised payment and sales feeds. Paytm PG checkout is already integrated; "
              "other QR/UPI/POS feeds require the relevant merchant/acquirer/provider authorisation and active connector. "
              "CSV statement imports are batch data, not live feeds.")


def create_app(settings: Settings | None = None, client_factory: ClientFactory | None = None,
               create_tables: bool = False) -> FastAPI:
    settings = settings or load_settings()
    ensure_p1_importable(settings.p1_project_dir)
    engine = make_engine(settings.database_url)
    if create_tables:        # dev / tests only; real deployments use Alembic migrations
        Base.metadata.create_all(engine)
    ctx = AppContext(settings=settings, session_factory=make_session_factory(engine),
                     client_factory=client_factory or default_client_factory(settings))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = None
        if settings.reconcile_interval_seconds > 0:
            async def loop():
                while True:
                    await asyncio.sleep(settings.reconcile_interval_seconds)
                    try:
                        await asyncio.to_thread(reconcile_unresolved, ctx)
                    except Exception:
                        log.exception("reconcile loop error")
            task = asyncio.create_task(loop())
        yield
        if task:
            task.cancel()

    docs = settings.api_docs
    app = FastAPI(title="PULSE backend", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url="/redoc" if docs else None,
                  openapi_url="/openapi.json" if docs else None)
    app.state.ctx = ctx
    origins = sorted({settings.frontend_url, *settings.cors_origins})
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "PATCH"],
                       allow_headers=["Content-Type", "Authorization", "X-Pulse-Api-Key", "X-Pulse-Signature",
                                      "X-Admin-Token", "X-Pulse-Internal-Token"])

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response
    app.include_router(payments.router)
    app.include_router(customers.router)
    app.include_router(admin.router)
    app.include_router(connectors.router)
    app.include_router(sales.router)
    app.include_router(pages.router)          # before assurance: /customers/movement must win over path params
    app.include_router(copilot.router)
    app.include_router(growth.router)
    app.include_router(voice.router)
    app.include_router(internal.router)
    app.include_router(assurance.router)
    app.include_router(demo.router)
    app.include_router(paytm_webhooks.router)
    app.include_router(provider_webhooks.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/v1/config/public")
    def public_config(c: AppContext = Depends(get_ctx)):
        """Non-secret facts the UI needs to label TEST vs LIVE and to state what the feed covers."""
        return {"environment_label": c.settings.environment_label, "paytm_env": c.settings.paytm_env,
                "demo_enabled": c.settings.demo_enabled,
                "assistant": {"gemini": bool(c.settings.gemini_api_key), "voice_tts": "ELEVENLABS" if c.settings.elevenlabs_api_key else "BROWSER"},
                "feed_scope": FEED_SCOPE, "channels_supported_by_core": ["PAYTM_PG_CHECKOUT", "PAYTM_DYNAMIC_QR_API",
                    "AUTHORISED_UPI_ACQUIRER_FEED", "AUTHORISED_POS_CARD_FEED", "MERCHANT_POS_SALES_API",
                    "AUTHORITATIVE_STATEMENT_IMPORT", "SIGNED_PARTNER_WEBHOOK"]}

    return app


def app_factory() -> FastAPI:   # uvicorn --factory app.main:app_factory
    return create_app()


def __getattr__(name: str):
    """Lazy default app so `import app.main` has no side effects (no .env read, no engine) in tools and tests.
    `uvicorn app.main:app` still works: uvicorn resolves the attribute on demand."""
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(name)


_default_app: FastAPI | None = None
