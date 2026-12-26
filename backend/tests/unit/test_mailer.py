import json
import threading

import httpx
import pytest

from app.core.auth import CurrentUser
from app.services.mailer import Mailer, MailError, MailPublisher, script_email

USER = CurrentUser(id="u1", email="a@example.com")
EMAIL = {"to": "a@example.com", "subject": "s", "html": "<p>h</p>", "text": "t"}
SCRIPT = {"title": "Cold <b>brew</b>\n101", "introduction": "Hi\nthere", "mainContent": "Steep [S1].", "conclusion": "Bye",
	"platform": "YouTube", "sources": [{"id": "S1", "filename": "<img>.md"}], "background": False}


def mailer(handler) -> Mailer:
	return Mailer("https://script.test/exec", "s3cret", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_send_posts_the_secret_and_follows_the_apps_script_redirect():
	posted = []

	def handler(request: httpx.Request):
		if request.method == "POST":
			posted.append(json.loads(request.content))
			return httpx.Response(302, headers={"location": "https://result.test/echo"})
		return httpx.Response(200, json={"ok": True})

	mailer(handler).send(EMAIL)
	assert posted == [{"secret": "s3cret", **EMAIL}]


@pytest.mark.parametrize("reply", [
	httpx.Response(200, json={"ok": False}),
	httpx.Response(200, json=["ok"]),
	httpx.Response(200, html="<html>Script function not found</html>"),
	httpx.Response(500, text="error"),
])
def test_anything_but_ok_is_a_failure(reply):
	with pytest.raises(MailError):
		mailer(lambda request: reply).send(EMAIL)


def test_network_errors_become_mail_errors_without_the_url():
	def offline(request):
		raise httpx.ConnectError("https://script.test/exec is down", request=request)

	with pytest.raises(MailError) as error:
		mailer(offline).send(EMAIL)
	assert str(error.value) == "ConnectError"


def test_script_email_escapes_html_and_keeps_the_subject_on_one_line():
	email = script_email("a@example.com", SCRIPT)
	assert email["subject"] == "Your script: Cold <b>brew</b> 101"
	assert "Cold &lt;b&gt;brew&lt;/b&gt;" in email["html"] and "&lt;img&gt;.md" in email["html"]
	assert "<b>" not in email["html"] and "<img>" not in email["html"]
	assert "Hi<br>there" in email["html"] and "MAIN CONTENT\nSteep [S1]." in email["text"]


class RecordingMailer:
	def __init__(self):
		self.sent, self.done = [], threading.Event()

	def send(self, email):
		self.sent.append(email)
		self.done.set()


def test_publisher_emails_scripts_and_background_failures_only():
	failure = {"platform": "YouTube", "error_code": "provider_timeout", "message": "It took too long."}
	recorder = RecordingMailer()
	publisher = MailPublisher(recorder)
	publisher.publish("generation.succeeded", USER, {"title": "x"})
	publisher.publish("document.deleted", USER, {"document_id": "d"})
	publisher.publish("generation.failed", USER, {**failure, "background": False})  # already shown on screen
	publisher.publish("script.email_requested", CurrentUser(id="u2", email=None), SCRIPT)
	publisher.publish("generation.failed", USER, {**failure, "background": True})
	assert recorder.done.wait(5)
	recorder.done.clear()
	publisher.publish("script.email_requested", USER, {**SCRIPT, "background": True})
	assert recorder.done.wait(5)
	assert [e["subject"] for e in recorder.sent] == [
		"Script-AI: your script could not be generated", "Your script is ready: Cold <b>brew</b> 101"]
	assert "It took too long." in recorder.sent[0]["text"] and "provider_timeout" in recorder.sent[0]["text"]
