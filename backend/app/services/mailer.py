"""Sends email through a small Google Apps Script web app (mail/mail-sender.gs), which mails from the owner's Gmail.

It is plain HTTPS because Render's free plan blocks the SMTP ports. Apps Script can't read request
headers, so the shared secret travels in the JSON body.
"""

import logging
import threading
from html import escape
from typing import Any

import httpx

from app.core.auth import CurrentUser
from app.core.logging import log_event, request_id_var
from app.schemas.reminders import Reminder

logger = logging.getLogger("scriptai.mailer")

Email = dict[str, str]  # to, subject, html, text


class MailError(Exception):
	"""The email was not accepted. The message is short and safe to store."""


class Mailer:
	def __init__(self, url: str, secret: str, timeout: float = 30.0, client: httpx.Client | None = None):
		self.url = url
		self.secret = secret
		self.timeout = timeout
		self.client = client or httpx.Client()

	def send(self, email: Email) -> None:
		try:
			# Apps Script answers with a redirect to the page that holds the result.
			response = self.client.post(
				self.url, json={"secret": self.secret, **email}, timeout=self.timeout, follow_redirects=True
			)
			result = response.json()
		except httpx.HTTPError as exc:
			raise MailError(type(exc).__name__) from exc
		except ValueError as exc:  # script errors come back as an HTML page
			raise MailError(f"unexpected reply (HTTP {response.status_code})") from exc
		if not isinstance(result, dict) or result.get("ok") is not True:
			raise MailError("rejected by the mail script")


class MailPublisher:
	"""EventPublisher that emails the user directly; events that need no email are ignored."""

	enabled = True

	def __init__(self, mailer: Mailer):
		self.mailer = mailer

	def publish(self, event: str, user: CurrentUser, data: dict[str, Any]) -> None:
		if not user.email:
			return
		if event == "script.email_requested":
			email = script_email(user.email, data)
		elif event == "generation.failed" and data.get("background"):
			email = failure_email(user.email, data, request_id_var.get())
		else:
			return
		threading.Thread(target=self._send, args=(event, email), daemon=True).start()

	def _send(self, event: str, email: Email) -> None:
		try:
			self.mailer.send(email)
			log_event(logger, "email_sent", event=event)
		except MailError as exc:
			log_event(logger, "email_failed", logging.WARNING, event=event, error=str(exc))


def _paragraph(text: str | None) -> str:
	return f"<p>{escape(text or '')}</p>".replace("\n", "<br>")


def _email(to: str, subject: str, html: str, text: str) -> Email:
	html = (
		f'<div style="font-family:Arial,sans-serif;max-width:640px;color:#111827">{html}'
		'<p style="color:#6b7280;font-size:12px;margin-top:24px">Sent by Script-AI</p></div>'
	)
	return {"to": to, "subject": " ".join(subject.split()), "html": html, "text": text}


def script_email(to: str, data: dict[str, Any]) -> Email:
	parts = [("Introduction", data["introduction"]), ("Main content", data["mainContent"]), ("Conclusion", data["conclusion"])]
	html = f"<h2>{escape(data['title'])}</h2>"
	if data.get("platform"):
		html += f'<p style="color:#6b7280">{escape(data["platform"])} script</p>'
	html += "".join(f"<h3>{name}</h3>{_paragraph(body)}" for name, body in parts)
	text = data["title"] + "".join(f"\n\n{name.upper()}\n{body}" for name, body in parts)
	if data.get("sources"):
		labels = [f"[{s['id']}] {s['filename']}" for s in data["sources"]]
		html += "<h4>Sources</h4><ul>" + "".join(f"<li>{escape(label)}</li>" for label in labels) + "</ul>"
		text += "\n\nSOURCES\n" + "\n".join(labels)
	prefix = "Your script is ready" if data.get("background") else "Your script"
	return _email(to, f"{prefix}: {data['title']}", html, text)


def failure_email(to: str, data: dict[str, Any], request_id: str) -> Email:
	heading = f"We couldn't finish your {data['platform']} script"
	reference = f"Error code: {data['error_code']}, request {request_id}"
	html = (
		f'<h2>{escape(heading)}</h2>{_paragraph(data["message"])}<p style="color:#6b7280">{escape(reference)}</p>'
		"<p>Please try again from the dashboard.</p>"
	)
	return _email(to, "Script-AI: your script could not be generated", html, f"{heading}.\n{data['message']}\n{reference}")


def reminder_email(reminder: Reminder) -> Email:
	when = f"Scheduled for {reminder.remind_at:%a, %d %b %Y %H:%M} UTC"
	html = f"<h2>⏰ Reminder: {escape(reminder.title)}</h2>"
	if reminder.note:
		html += _paragraph(reminder.note)
	html += f'<p style="color:#6b7280">{when}</p>'
	text = "\n\n".join(filter(None, [f"Reminder: {reminder.title}", reminder.note, when]))
	return _email(reminder.email, f"Reminder: {reminder.title}", html, text)
