"""Composition root: builds every service once per application instance (simple dependency injection)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Base, create_db_engine, create_session_factory, session_scope, utcnow
from app.core.errors import AppError, ConfigurationError, ProviderAuthError
from app.models import DocumentRecord, DocumentStatus, ProcessingEvent, RegressionRun
from app.services.analytics.service import AnalyticsService
from app.services.documents.storage import DocumentStorage
from app.services.email.ingestion import EmailIngestionService
from app.services.evaluation.datasets import DatasetRepository
from app.services.evaluation.runner import RegressionRunner
from app.services.excel.workbook import ExcelStore
from app.services.extraction.engine import ExtractionEngine
from app.services.extraction.providers.anthropic_provider import AnthropicProvider
from app.services.extraction.providers.base import ExtractionProvider, ProviderRequest, ProviderResponse
from app.services.extraction.providers.fixture_provider import FixtureProvider
from app.services.extraction.providers.gemini_provider import GeminiProvider
from app.services.pipeline import DocumentAnalyzer
from app.services.processing import ProductionProcessor
from app.services.prompts.service import seed_default_prompts

logger = logging.getLogger(__name__)

IN_FLIGHT = [
    DocumentStatus.RECEIVED.value,
    DocumentStatus.PROCESSING.value,
    DocumentStatus.EXTRACTED.value,
    DocumentStatus.VALIDATED.value,
]


class MisconfiguredProvider:
    """LIVE mode without credentials: every extraction fails loudly. No silent fallback to fixtures."""

    simulated = False

    def __init__(self, provider: str, model: str, error: ConfigurationError):
        self.name = provider
        self.model = model
        self.error = error

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "model": self.model,
            "simulated": False,
            "configuration_error": self.error.message,
        }

    def extract(self, request: ProviderRequest) -> ProviderResponse:
        raise ProviderAuthError(self.error.message, code=self.error.code)


def build_provider(settings: Settings) -> ExtractionProvider:
    if settings.app_mode == "demo":
        return FixtureProvider(settings.fixtures_dir / "demo_responses")
    try:
        if settings.llm_provider == "gemini":
            return GeminiProvider(settings)
        return AnthropicProvider(settings)
    except ConfigurationError as exc:
        logger.error("LIVE mode is not configured: %s", exc.message)
        return MisconfiguredProvider(settings.llm_provider, settings.llm_model, exc)


class AppContext:
    def __init__(self, settings: Settings, provider: ExtractionProvider | None = None):
        self.settings = settings
        settings.ensure_dirs()
        self.startup_issues: list[str] = []

        self.db_engine = create_db_engine(settings.db_path)
        Base.metadata.create_all(self.db_engine)
        self.session_factory = create_session_factory(self.db_engine)

        self.storage = DocumentStorage(settings.uploads_dir)
        self.excel = ExcelStore(settings.workbook_path)
        try:
            self.excel.ensure_workbook()
        except AppError as exc:
            logger.error("Workbook problem: %s", exc.message)
            self.startup_issues.append(exc.message)

        self.provider = provider or build_provider(settings)
        self.analyzer = DocumentAnalyzer(settings, ExtractionEngine(self.provider))
        self.processor = ProductionProcessor(
            self.session_factory, self.analyzer, self.storage, self.excel, mode=settings.app_mode
        )
        self.ingestion = EmailIngestionService(settings, self.session_factory, self.storage, self.processor.process)
        self.datasets = DatasetRepository(settings.fixtures_dir)
        self.regression = RegressionRunner(
            self.session_factory,
            self.analyzer,
            self.datasets,
            provider_name=self.provider.name,
            model=self.provider.model,
            mode=settings.app_mode,
            concurrency=settings.regression_concurrency,
        )
        self.analytics = AnalyticsService(self.excel)

        # One worker serialises production processing (and therefore workbook writes).
        self.document_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="documents")
        self.regression_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="regression")

        with session_scope(self.session_factory) as session:
            seed_default_prompts(session)
        self._recover_interrupted_work()

    def _recover_interrupted_work(self) -> None:
        with session_scope(self.session_factory) as session:
            for doc in session.scalars(select(DocumentRecord).where(DocumentRecord.status.in_(IN_FLIGHT))):
                doc.status = DocumentStatus.FAILED.value
                doc.error_code = "interrupted"
                doc.error_message = "Processing was interrupted by a restart. Use Retry to process it again."
                session.add(
                    ProcessingEvent(document_id=doc.id, step="startup", status="error", message=doc.error_message)
                )
            for run in session.scalars(select(RegressionRun).where(RegressionRun.status == "RUNNING")):
                run.status = "FAILED"
                run.error_message = "Interrupted by a restart."
                run.finished_at = utcnow()

    @staticmethod
    def _log_failure(future: Future[Any]) -> None:
        exc = future.exception()
        if exc is not None:
            logger.error("Background job failed", exc_info=exc)

    def submit_document_job(self, job: Callable[[], Any]) -> Future[Any]:
        future = self.document_executor.submit(job)
        future.add_done_callback(self._log_failure)
        return future

    def submit_regression_job(self, job: Callable[[], Any]) -> Future[Any]:
        future = self.regression_executor.submit(job)
        future.add_done_callback(self._log_failure)
        return future

    def shutdown(self) -> None:
        self.document_executor.shutdown(wait=False, cancel_futures=True)
        self.regression_executor.shutdown(wait=False, cancel_futures=True)
        self.db_engine.dispose()
