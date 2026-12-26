"""Email reminders.

Users create reminders through the API. A Supabase schedule (migrations/002) calls the deliver
endpoint when some are due, and the API emails them. The n8n "Script-AI Reminders" workflow can
do the same through the claim and complete endpoints. Emails always go to the address on the
user's verified login, so this can't be used to send mail to arbitrary people.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from app.core.auth import CurrentUser
from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import log_event
from app.repositories.base import Repository
from app.schemas.reminders import CreateReminderRequest, Reminder
from app.services.mailer import Mailer, MailError, reminder_email

logger = logging.getLogger("scriptai.reminders")

MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=15)  # a claimed reminder not completed by then is retried
MIN_LEAD = timedelta(minutes=1)
MAX_LEAD = timedelta(days=366)


class ReminderService:
	def __init__(self, repo: Repository, settings: Settings):
		self.repo = repo
		self.settings = settings

	def create(self, user: CurrentUser, req: CreateReminderRequest) -> Reminder:
		if not user.email:
			raise BadRequestError("Your account has no email address for reminders.", "no_email")
		now = datetime.now(timezone.utc)
		if req.remind_at < now + MIN_LEAD:
			raise BadRequestError("Pick a reminder time at least 1 minute in the future.", "reminder_in_past")
		if req.remind_at > now + MAX_LEAD:
			raise BadRequestError("Reminders can be at most one year ahead.", "reminder_too_far")
		if self.repo.count_pending_reminders(user.id) >= self.settings.max_pending_reminders_per_user:
			raise BadRequestError(
				f"You can have at most {self.settings.max_pending_reminders_per_user} upcoming reminders.",
				"reminder_limit_reached",
			)
		reminder = self.repo.create_reminder(
			Reminder(
				id=str(uuid.uuid4()),
				owner_id=user.id,
				email=user.email,
				title=req.title,
				note=req.note,
				remind_at=req.remind_at.astimezone(timezone.utc),
				status="pending",
				created_at=now,
				updated_at=now,
			)
		)
		log_event(logger, "reminder_created", reminder_id=reminder.id, remind_at=reminder.remind_at.isoformat())
		return reminder

	def list_for(self, user: CurrentUser) -> list[Reminder]:
		return self.repo.list_reminders(user.id)

	def cancel(self, user: CurrentUser, reminder_id: str) -> None:
		if not self.repo.cancel_reminder(user.id, reminder_id):
			raise NotFoundError("No upcoming reminder with that ID.")

	# --- called by the Supabase schedule or n8n ----------------------------

	def deliver_due(self, mailer: Mailer, limit: int = 20) -> tuple[int, int]:
		"""Email the due reminders. Returns how many were sent and how many failed."""
		sent = failed = 0
		for reminder in self.claim_due(limit):
			try:
				mailer.send(reminder_email(reminder))
			except MailError as exc:
				self.complete(reminder.id, False, str(exc))
				failed += 1
			else:
				self.complete(reminder.id, True, None)
				sent += 1
		return sent, failed

	def claim_due(self, limit: int = 20) -> list[Reminder]:
		now = datetime.now(timezone.utc)
		claimed = self.repo.claim_due_reminders(now, limit, now - STALE_AFTER, MAX_ATTEMPTS)
		if claimed:
			log_event(logger, "reminders_claimed", count=len(claimed))
		return claimed

	def complete(self, reminder_id: str, success: bool, error: str | None) -> Reminder:
		reminder = self.repo.complete_reminder(reminder_id, success, error, MAX_ATTEMPTS)
		if not reminder:
			raise NotFoundError("Reminder is not awaiting delivery.")
		log_event(logger, "reminder_completed", reminder_id=reminder_id, status=reminder.status)
		return reminder
