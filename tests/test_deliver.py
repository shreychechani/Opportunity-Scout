"""EmailDigest: one self-addressed email per run. SMTP is stubbed; nothing is sent."""

import inspect
from pathlib import Path

import pytest

from scout import deliver
from scout.deliver import Card, EmailDigest, make_channel

ME = "me@example.com"


class FakeSMTP:
    """Stands in for smtplib.SMTP_SSL and records what would have been sent."""

    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, **kwargs):
        self.host, self.port = host, port
        self.login_args = None
        self.sent = []  # (message, from_addr, to_addrs)
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        self.login_args = (user, password)

    def send_message(self, msg, from_addr=None, to_addrs=None):
        self.sent.append((msg, from_addr, to_addrs))


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(deliver.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setenv("GMAIL_ADDRESS", ME)
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "app-password")
    return FakeSMTP


def test_one_email_to_myself_with_every_card(smtp):
    digest = EmailDigest()
    digest.send(Card(7, "#7  AI Engineer at Acme  (fit 82)\nDraft:\nHi Priya"))
    digest.send(Card(9, "#9  ML Intern at Beta  (fit 74)\nDraft:\nHi Sam"))
    assert smtp.instances == []  # nothing goes out until the end of the run

    digest.flush()

    assert len(smtp.instances) == 1
    server = smtp.instances[0]
    assert (server.host, server.port) == ("smtp.gmail.com", 465)
    assert server.login_args == (ME, "app-password")
    assert len(server.sent) == 1
    msg, from_addr, to_addrs = server.sent[0]
    assert to_addrs == [ME] and from_addr == ME
    assert msg["To"] == ME and msg["From"] == ME
    assert msg["Subject"].startswith("Scout: 2 picks for ")
    body = msg.get_content()
    assert "AI Engineer at Acme" in body and "Hi Priya" in body
    assert "ML Intern at Beta" in body and "Hi Sam" in body
    assert "uv run scout mark 7 sent|" in body and "uv run scout mark 9 sent|" in body


def test_followup_cards_get_the_reply_outcomes(smtp):
    digest = EmailDigest()
    digest.send(Card(3, "Follow-up for #3", kind="followup"))
    digest.flush()
    body = smtp.instances[0].sent[0][0].get_content()
    assert "uv run scout mark 3 replied|" in body


def test_no_cards_means_no_email(smtp):
    EmailDigest().flush()
    assert smtp.instances == []


def test_flush_sends_once(smtp):
    digest = EmailDigest()
    digest.send(Card(1, "x"))
    digest.flush()
    digest.flush()  # a second flush has nothing new to send
    assert len(smtp.instances) == 1


def test_missing_env_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="GMAIL_ADDRESS"):
        EmailDigest()


def test_the_recipient_cannot_be_chosen():
    # Rule 1's exception: the digest goes to GMAIL_ADDRESS and nowhere else.
    assert list(inspect.signature(EmailDigest).parameters) == []


def test_make_channel_email(smtp):
    assert isinstance(make_channel("email"), EmailDigest)


def test_only_deliver_py_may_use_smtplib():
    scout_dir = Path(deliver.__file__).parent
    users = [
        p.relative_to(scout_dir).as_posix()
        for p in scout_dir.rglob("*.py")
        if "smtplib" in p.read_text(encoding="utf-8")
    ]
    assert users == ["deliver.py"]


def test_every_channel_can_flush():
    # scout run calls flush() on whatever channel it has; Console must not break.
    deliver.Console().flush()


def test_send_document_emails_a_digest_file_to_myself(smtp):
    # /scout-daily and /scout-funded write digest files; this mails one to you as-is.
    EmailDigest().send_document("Scout digest, 16 Dec 2026", "## 1. Taskdesk\nHi,\nDraft body")
    assert len(smtp.instances) == 1
    msg, from_addr, to_addrs = smtp.instances[0].sent[0]
    assert to_addrs == [ME] and msg["To"] == ME
    assert msg["Subject"] == "Scout: Scout digest, 16 Dec 2026"
    assert "Taskdesk" in msg.get_content() and "Draft body" in msg.get_content()


def test_subject_cannot_inject_headers(smtp):
    # The title comes from a digest file that quotes job postings: one line only, no Bcc.
    EmailDigest().send_document("Picks\r\nBcc: someone@example.com", "body")
    msg, _, to_addrs = smtp.instances[0].sent[0]
    assert to_addrs == [ME]
    assert msg["Bcc"] is None and "\n" not in msg["Subject"]


def test_cli_email_digest_sends_the_file(smtp, tmp_path):
    from typer.testing import CliRunner

    from scout import cli

    digest = tmp_path / "2026-12-16.md"
    digest.write_text("# Scout digest, 16 Dec 2026\n\n## 1. Taskdesk\nDraft here\n", "utf-8")
    result = CliRunner().invoke(cli.app, ["email-digest", str(digest)])
    assert result.exit_code == 0, result.output
    msg = smtp.instances[0].sent[0][0]
    assert msg["Subject"] == "Scout: Scout digest, 16 Dec 2026"
    assert "Draft here" in msg.get_content()
