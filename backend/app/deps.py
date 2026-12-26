"""Dependency wiring. Tests override these with FastAPI's dependency_overrides."""

import logging
from functools import lru_cache

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError
from app.repositories.base import Repository
from app.repositories.memory import InMemoryRepository
from app.services.email_limit import EmailRateLimiter
from app.services.embeddings import Embedder, build_embedder
from app.services.events import EventPublisher, N8nWebhookPublisher, NullPublisher
from app.services.generation import GenerationService
from app.services.knowledge import KnowledgeService
from app.services.llm import LLMClient, build_llm
from app.services.mailer import Mailer, MailPublisher
from app.services.reminders import ReminderService

logger = logging.getLogger("scriptai.deps")


@lru_cache
def _repository(database_url: str) -> Repository:
	if database_url:
		from app.repositories.postgres import PostgresRepository

		return PostgresRepository(database_url)
	logger.warning("DATABASE_URL not set: using the in-memory store (data is lost on restart)")
	return InMemoryRepository()


@lru_cache
def _llm() -> LLMClient:
	return build_llm(get_settings())


@lru_cache
def _embedder() -> Embedder:
	return build_embedder(get_settings())


@lru_cache
def _mailer(url: str, secret: str) -> Mailer:
	return Mailer(url, secret)


@lru_cache
def _events() -> EventPublisher:
	settings = get_settings()
	if settings.mail_webhook_url:
		return MailPublisher(_mailer(settings.mail_webhook_url, settings.n8n_shared_secret))
	if settings.n8n_events_url:
		return N8nWebhookPublisher(settings.n8n_events_url, settings.n8n_shared_secret)
	return NullPublisher()


def get_mailer(settings: Settings = Depends(get_settings)) -> Mailer:
	if not settings.mail_webhook_url:
		raise ServiceUnavailableError("MAIL_WEBHOOK_URL is not configured.", "automations_not_configured")
	return _mailer(settings.mail_webhook_url, settings.n8n_shared_secret)


def get_event_publisher() -> EventPublisher:
	return _events()


def get_repository(settings: Settings = Depends(get_settings)) -> Repository:
	return _repository(settings.database_url)


def get_llm() -> LLMClient:
	return _llm()


def get_embedder() -> Embedder:
	return _embedder()


def get_knowledge_service(
	repo: Repository = Depends(get_repository),
	embedder: Embedder = Depends(get_embedder),
	settings: Settings = Depends(get_settings),
) -> KnowledgeService:
	return KnowledgeService(repo, embedder, settings)


def get_generation_service(
	llm: LLMClient = Depends(get_llm),
	knowledge: KnowledgeService = Depends(get_knowledge_service),
	repo: Repository = Depends(get_repository),
	settings: Settings = Depends(get_settings),
) -> GenerationService:
	return GenerationService(llm, knowledge, repo, settings)


def get_email_limiter(request: Request, settings: Settings = Depends(get_settings)) -> EmailRateLimiter:
	"""One limiter per app instance (so each test client starts fresh)."""
	limiter = getattr(request.app.state, "email_limiter", None)
	if limiter is None:
		limiter = request.app.state.email_limiter = EmailRateLimiter(settings.max_emails_per_user_per_hour)
	return limiter


def get_reminder_service(
	repo: Repository = Depends(get_repository),
	settings: Settings = Depends(get_settings),
) -> ReminderService:
	return ReminderService(repo, settings)
