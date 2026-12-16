"""Delivery: Telegram (default), an email digest to yourself, or the console.

Telegram uses plain Bot API calls: sendMessage with an inline keyboard, and getUpdates to
read button taps. Updates wait on Telegram's side for about a day, so even a once-a-day run
(for example on GitHub Actions) picks up yesterday's taps at the start of the next run.

Every channel has send(card) and flush(); `scout run` calls flush() once at the end, which
is when the email digest actually goes out.
"""

from __future__ import annotations

import os
import smtplib  # only for EmailDigest; CLAUDE.md rule 1 allows it in this file alone
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage

import httpx

from scout.store import Store

API = "https://api.telegram.org/bot{token}/{method}"


@dataclass
class Card:
    pick_id: int
    text: str
    kind: str = "first"  # first | followup


def render(
    pick_id: int,
    company: str,
    title: str,
    url: str,
    fit: int,
    why: str,
    missing: list[str],
    contact: str,
    message: str,
    needs_edit: bool,
) -> str:
    miss = "; ".join(missing) if missing else "nothing major"
    flag = "\n(Check this draft carefully: it failed a quality check.)" if needs_edit else ""
    return (
        f"#{pick_id}  {title} at {company}  (fit {fit})\n{url}\n\n"
        f"Why you: {why}\nMissing: {miss}\nContact: {contact}\n\n"
        f"Draft:\n{message}{flag}"
    )


BUTTONS_FIRST = [("Sent", "sent"), ("Edit", "edit"), ("Skip", "skipped"), ("Redo", "regen")]
BUTTONS_AFTER = [("Replied", "replied"), ("Interview", "interview"), ("Rejected", "rejected")]


class Console:
    def send(self, card: Card, store: Store | None = None) -> None:
        print("=" * 72)
        print(card.text)
        print(
            f"\nMark it: scout mark {card.pick_id} sent|skipped|relevant|replied|interview|rejected"
        )

    def process_updates(self, store: Store, on_action, timeout: int = 0) -> int:
        return 0  # console mode: mark outcomes with `scout mark`

    def flush(self) -> None:
        pass  # each card was already printed


MARK_FIRST = "sent|skipped|relevant|replied|interview|rejected"
MARK_AFTER = "replied|interview|rejected"


class EmailDigest:
    """Collect a run's cards and email them as ONE message, to yourself only.

    This is the single exception to CLAUDE.md rule 1. The recipient is always GMAIL_ADDRESS:
    __init__ takes no arguments on purpose, so no caller, config, job posting or model output
    can point it anywhere else. It is a notification, never outreach.
    """

    def __init__(self):
        self.address = os.environ.get("GMAIL_ADDRESS", "")
        self.password = os.environ.get("GMAIL_APP_PASSWORD", "")
        if not self.address or not self.password:
            raise RuntimeError("Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env")
        self.cards: list[Card] = []

    def send(self, card: Card, store: Store | None = None) -> None:
        self.cards.append(card)  # held until flush(), so the run sends one email, not many

    def process_updates(self, store: Store, on_action, timeout: int = 0) -> int:
        return 0  # email has no buttons: mark outcomes with `scout mark`

    def flush(self) -> None:
        if not self.cards:
            return  # nothing today: no empty email
        n = sum(c.kind == "first" for c in self.cards)
        parts = []
        for c in self.cards:
            outcomes = MARK_FIRST if c.kind == "first" else MARK_AFTER
            parts.append(f"{c.text}\n\nMark it: uv run scout mark {c.pick_id} {outcomes}")
        body = ("\n\n" + "=" * 60 + "\n\n").join(parts) + "\n"
        self._send(f"{n} picks for {date.today().isoformat()}", body)
        self.cards = []

    def send_document(self, title: str, body: str) -> None:
        """Email a whole digest file (from /scout-daily or /scout-funded) to yourself, now."""
        self._send(title, body)

    def _send(self, title: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = msg["To"] = self.address
        # The title can come from a file that quotes job postings: keep it to one line, so a
        # stray newline can never smuggle in a header such as Bcc.
        msg["Subject"] = "Scout: " + " ".join(title.split())[:150]
        msg.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(self.address, self.password)
            # to_addrs is spelled out so the envelope can only ever be you, whatever the headers say
            server.send_message(msg, from_addr=self.address, to_addrs=[self.address])


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
        if not self.token or not self.chat_id:
            raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env")
        # longer than the 30 s long-poll used by `scout bot`, so polling doesn't time out
        self.http = httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))

    def _call(self, method: str, **payload) -> dict:
        r = self.http.post(API.format(token=self.token, method=method), json=payload)
        r.raise_for_status()
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data}")
        return data["result"]

    def send(self, card: Card, store: Store | None = None) -> None:
        buttons = BUTTONS_FIRST + BUTTONS_AFTER if card.kind == "first" else BUTTONS_AFTER
        keyboard = [
            [{"text": t, "callback_data": f"{a}:{card.pick_id}"} for t, a in buttons[:4]],
            [{"text": t, "callback_data": f"{a}:{card.pick_id}"} for t, a in buttons[4:]],
        ]
        msg = self._call(
            "sendMessage",
            chat_id=self.chat_id,
            text=card.text[:4000],
            disable_web_page_preview=True,
            reply_markup={"inline_keyboard": [row for row in keyboard if row]},
        )
        if store is not None:
            store.save_delivery(self.chat_id, msg["message_id"], card.pick_id, card.kind)

    def flush(self) -> None:
        pass  # each card was already sent

    def say(self, text: str) -> None:
        self._call("sendMessage", chat_id=self.chat_id, text=text[:4000])

    def process_updates(self, store: Store, on_action, timeout: int = 0) -> int:
        """Handle pending button taps, edited replies and /add commands. Returns count.

        Each update is handled on its own: one bad update is logged and skipped, and the
        offset moves past it either way, so it can never block every later run.
        """
        offset = int(store.get("tg_offset", "0"))
        updates = self._call("getUpdates", offset=offset, timeout=timeout)
        for u in updates:
            try:
                self._handle(u, store, on_action)
            except Exception as e:  # log and move on; never lose the whole batch
                print(f"telegram update {u.get('update_id')} failed: {type(e).__name__}: {e}")
            finally:
                store.set("tg_offset", str(u["update_id"] + 1))
        return len(updates)

    def _handle(self, u: dict, store: Store, on_action) -> None:
        if cb := u.get("callback_query"):
            try:  # best effort: Telegram rejects answers to taps older than a few minutes
                self._call("answerCallbackQuery", callback_query_id=cb["id"], text="Saved")
            except (httpx.HTTPError, RuntimeError):
                pass
            action, _, pid = (cb.get("data") or "").partition(":")
            chat = str(((cb.get("message") or {}).get("chat") or {}).get("id", ""))
            if chat == str(self.chat_id) and pid.isdigit():
                reply = on_action(int(pid), action, None)
                if reply:
                    self.say(reply)
            return
        msg = u.get("message")
        if not msg or str(msg["chat"]["id"]) != str(self.chat_id):
            return  # only you can drive your bot
        text = msg.get("text") or ""
        replied_to = (msg.get("reply_to_message") or {}).get("message_id")
        found = store.pick_for_message(self.chat_id, replied_to) if replied_to else None
        if found:
            pid, kind = found
            reply = on_action(pid, "edited_followup" if kind == "followup" else "edited", text)
        elif text.startswith("/add "):
            reply = on_action(0, "add", text[5:].strip())
        elif text.startswith("/report"):
            reply = on_action(0, "report", None)
        else:
            reply = "Commands: /add <job url>, /report. Reply to a card to save an edit."
        if reply:
            self.say(reply)


def make_channel(name: str):
    if name == "telegram":
        return Telegram()
    if name == "email":
        return EmailDigest()
    return Console()
