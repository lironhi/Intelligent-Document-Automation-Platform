"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import analytics, documents, emails, health, playground, prompts, regression
from app.context import AppContext
from app.core.config import Settings
from app.core.errors import install_error_handlers
from app.services.extraction.providers.base import ExtractionProvider

API_DESCRIPTION = """
Intelligent document automation for Hebrew supplier invoices and delivery notes.

Flow: **email (.eml) → attachment detection → preprocessing → AI extraction (strict schema) →
deterministic validation → duplicate detection → Excel ledger → analytics**.

The Excel workbook is the source of truth for committed financial data. SQLite stores technical
metadata only (processing history, prompt versions, regression runs).
"""


def create_app(settings: Settings | None = None, provider: ExtractionProvider | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.ctx = AppContext(settings, provider=provider)
        logging.getLogger(__name__).info(
            "Started in %s mode (provider=%s, model=%s)",
            settings.app_mode.upper(),
            app.state.ctx.provider.name,
            app.state.ctx.provider.model,
        )
        try:
            yield
        finally:
            app.state.ctx.shutdown()

    app = FastAPI(
        title="Yarzin Sella - Document Automation API",
        version="1.0.0",
        description=API_DESCRIPTION,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        allow_credentials=False,
    )
    install_error_handlers(app)
    for module in (health, emails, documents, prompts, playground, regression):
        app.include_router(module.router)
    app.include_router(analytics.router)
    app.include_router(analytics.excel_router)
    return app


app = create_app()
