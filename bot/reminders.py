"""Vote-deadline reminders, opt-in per chat and per campaign (never per donor code).

A chat that pressed "Remind me" on a campaign's proposals gets, for every proposal of that
campaign:

  ``24h``     once about a day is left (at most DAY_BLOCKS blocks before the deadline);
  ``1h``      once about an hour is left (at most HOUR_BLOCKS blocks);
  ``closed``  once voting is over, with the result (only within a day after the deadline).

Heights become hours at ~75 s per block, and the text says it is an estimate. A reminder
whose window has passed is not sent late (after downtime we do not catch up: the 24-hour
note is skipped once only the last hour is left). Sent reminders are marked
``<proposal>:<kind>:<deadline>`` in the bot's store, so a moved deadline reminds again.

What is stored: chat id, campaign slug, the marks. No donor code, no vote, nothing about
whether this chat donated. ``/forget`` deletes it all; blocking the bot does too.
Adapted from the owner's earlier event-radar reminders (kinds, no catch-up, marks in store).
"""

from __future__ import annotations

import html
import logging

from aiogram.exceptions import TelegramForbiddenError

from bot.backend import BackendError, FundBackend
from bot.common import zat_to_zec_str
from bot.storage import BotStore
from bot.texts import T, t

log = logging.getLogger(__name__)

BLOCK_SECONDS = 75  # Zcash target block spacing
HOUR_BLOCKS = 3600 // BLOCK_SECONDS  # 48
DAY_BLOCKS = 24 * HOUR_BLOCKS  # 1152


def kind_due(p: dict) -> str | None:
    """Which reminder this tally is in the window for (None: none right now)."""
    status, left = p["status"], int(p["blocks_left"])
    if status == "open":
        if left <= HOUR_BLOCKS:
            return "1h"
        if left <= DAY_BLOCKS:
            return "24h"
        return None
    since = int(p["tip_height"]) - int(p["proposal"]["deadline_height"])
    return "closed" if 0 <= since <= DAY_BLOCKS else None


def mark(p: dict, kind: str) -> str:
    return f"P{int(p['proposal']['id'])}:{kind}:{int(p['proposal']['deadline_height'])}"


def text(p: dict, kind: str, lang: str) -> str:
    prop = p["proposal"]
    title = html.escape(prop.get(f"title_{lang}") or prop.get("title_en") or "")
    pid, h = int(prop["id"]), int(prop["deadline_height"])
    if kind == "closed":
        st_key = f"st_{p['status']}"
        st = t(st_key, lang) if st_key in T else html.escape(str(p["status"]))
        return t("rem_closed", lang, pid=pid, title=title, status=st, yes=zat_to_zec_str(p["yes_zat"]),
                 no=zat_to_zec_str(p["no_zat"]))
    hours = max(1, round(int(p["blocks_left"]) * BLOCK_SECONDS / 3600))
    return t("rem_open", lang, pid=pid, title=title, hours=hours, h=h, n=int(p["blocks_left"]))


async def send_due(bot, store: BotStore, backend: FundBackend) -> int:
    """One round: every subscribed chat gets what is due for its campaigns. Returns messages sent."""
    sent = 0
    cache: dict[str, list[dict]] = {}
    for chat_id, slug in store.reminders():
        if slug not in cache:
            try:
                cache[slug] = await backend.proposals(slug)
            except BackendError:
                log.warning("reminders: proposals unavailable, next round")
                return sent
        lang = store.get_lang(chat_id) or "en"
        for p in cache[slug]:
            kind = kind_due(p)
            if kind is None or store.reminder_sent(chat_id, mark(p, kind)):
                continue
            try:
                await bot.send_message(chat_id, text(p, kind, lang))
            except TelegramForbiddenError:
                store.forget_chat(chat_id)  # the user blocked the bot: keep nothing
                break
            except Exception:  # a flood wait or a network error: not marked, retried next round
                log.warning("reminder not sent to one chat, next round", exc_info=True)
                break
            store.mark_reminder(chat_id, mark(p, kind))
            sent += 1
    return sent
