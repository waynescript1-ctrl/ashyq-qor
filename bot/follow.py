"""Notifications for followers and donors: /follow <fund>, /mycode <code>.

Each round the bot reads the books of the funds somebody follows (``backend.snapshot``, the auditor
pack), lists what happened (core/events.py) and sends every chat what it has not been sent yet:

  fund events   a confirmed donation (amount, block, the 8-character donor code), a recorded spend
                (amount, receipt, a flag when it was paid before the deadline or before finality),
                a proposal published, a proposal closed with its tally, an audit verdict that changed;
  own events    for a code the chat sent with /mycode: its donation confirmed, its vote on chain,
                and a decision (approved, rejected, no quorum) its donation gave weight to.

Delivered keys (``type:txid`` or ``type:proposal``) are kept in the bot's store, so a restart or a
second round never repeats a message, and a failed send is retried next round (at least once, no
repeat). A chat gets at most MAX_PER_HOUR messages an hour: more events than the allowance go out as
one digest. Following starts from now: what is already on the books is marked as delivered, not sent.
A blocked bot drops everything about the chat. No address or name is ever in a message.
"""

from __future__ import annotations

import html
import logging
import time

from bot.backend import BackendError, FundBackend
from bot.common import chat_is_gone, zat_to_zec_str
from bot.storage import BotStore
from bot.texts import T, t
from core.events import Event, Feed, code_events, public_events

log = logging.getLogger(__name__)

MAX_PER_HOUR = 20
DIGEST_LINES = 15


def _status(status: str, lang: str) -> str:
    return t(f"st_{status}", lang) if f"st_{status}" in T else html.escape(status)


def render(ev: Event, lang: str, title: str) -> str:
    d, ti = ev.data, html.escape(title)
    amount = zat_to_zec_str(d["amount_zat"]) if "amount_zat" in d else ""
    if ev.kind == "donation":
        return t("fol_donation", lang, title=ti, amount=amount, height=d["height"], code=html.escape(d["code"]))
    if ev.kind == "spend":
        flag = d.get("flag") or ""
        note = ""
        if flag:
            key = f"fol_flag_{flag}"
            note = " " + (t(key, lang) if key in T else t("fol_flag_other", lang, flag=html.escape(flag)))
        return t("fol_spend", lang, title=ti, amount=amount, receipt=html.escape(d["receipt"] or "-"), note=note)
    if ev.kind == "prop_open":
        return t("fol_prop_open", lang, title=ti, pid=d["id"], amount=zat_to_zec_str(d["requested_zat"]),
                 h=d["deadline_height"])
    if ev.kind == "prop_close":
        return t("fol_prop_close", lang, title=ti, pid=d["id"], status=_status(d["status"], lang),
                 yes=zat_to_zec_str(d["yes_zat"]), no=zat_to_zec_str(d["no_zat"]))
    if ev.kind == "audit":
        return t("fol_audit_pass" if d["ok"] else "fol_audit_fail", lang, title=ti)
    if ev.kind == "mine_don":
        return t("fol_mine_don", lang, code=html.escape(d["code"]), amount=amount, height=d["height"], title=ti)
    if ev.kind == "mine_vote":
        return t("fol_mine_vote", lang, code=html.escape(d["code"]), pid=d["id"], title=ti)
    if ev.kind == "mine_dec":
        return t("fol_mine_dec", lang, code=html.escape(d["code"]), pid=d["id"], title=ti,
                 status=_status(d["status"], lang))
    return ""


def _audit_event(store: BotStore, feed: Feed) -> Event | None:
    """The latest change of this fund's verdict (PASS to FAIL or back); None before the first change.

    The event stays the same until the verdict changes again, so a chat that could not be told this
    round (hourly cap, network) is told next round. The first look at a fund is silent."""
    k = f"audit:{feed.slug}"
    now = "pass" if feed.audit_ok else "fail"
    before = store.get_meta(k)
    store.set_meta(k, now)
    seq = int(store.get_meta(k + ":n") or "0")
    if before is not None and before != now:
        seq += 1
        store.set_meta(k + ":n", str(seq))
    return Event(f"audit:{feed.slug}:{seq}", "audit", feed.slug, {"ok": feed.audit_ok}) if seq else None


async def baseline(store: BotStore, backend: FundBackend, chat_id: int, slug: str) -> bool:
    """Mark everything on the books now as already delivered. False: the books could not be read."""
    try:
        feed = await backend.snapshot(slug)
    except BackendError:
        return False
    if feed is None:
        return False
    _audit_event(store, feed)
    store.mark_notif(chat_id, [e.key for e in public_events(feed)], delivered=False)
    return True


async def send_due(bot, store: BotStore, backend: FundBackend, now: float | None = None) -> int:
    """One round. Returns the number of messages sent."""
    now = now if now is not None else time.time()
    follows = store.follows()
    codes = store.my_codes()
    if not follows and not codes:
        return 0
    wanted = {s for _, s in follows}
    feeds: dict[str, Feed] = {}
    if codes:
        try:
            wanted |= {c.slug for c in await backend.campaigns()}
        except BackendError:
            log.warning("follow: campaigns unavailable, next round")
            return 0
    for slug in sorted(wanted):
        try:
            feed = await backend.snapshot(slug)
        except BackendError:
            log.warning("follow: books of a fund unavailable, next round")
            continue
        if feed is not None:
            feeds[slug] = feed
    audit_events = {s: e for s, f in feeds.items() if (e := _audit_event(store, f))}
    titles: dict[str, str] = {}
    try:
        titles = {c.slug: c.title_en for c in await backend.campaigns()}
    except BackendError:
        pass
    chats = sorted({c for c, _ in follows} | {c for c, _ in codes})
    sent = 0
    for chat in chats:
        lang = store.get_lang(chat) or "en"
        done = store.notif_done(chat)
        mine = set(store.my_codes(chat))
        slugs = [s for c, s in follows if c == chat]
        todo: list[tuple[Event, str]] = []
        for slug, feed in feeds.items():
            evs: list[Event] = []
            if slug in slugs:
                evs += public_events(feed)
                if slug in audit_events:
                    evs.append(audit_events[slug])
            if mine:
                evs += code_events(feed, mine)
            for e in evs:
                if e.key not in done and all(e.key != x.key for x, _ in todo):
                    todo.append((e, slug))
        if not todo:
            continue
        allowance = MAX_PER_HOUR - store.sent_last_hour(chat, now)
        if allowance <= 0:
            continue  # nothing is marked: it goes out when the hour has room
        try:
            if len(todo) <= allowance:
                for e, slug in todo:
                    await bot.send_message(chat, render(e, lang, titles.get(slug, slug)))
                    store.mark_notif(chat, [e.key], now)
                    sent += 1
            else:
                lines = [render(e, lang, titles.get(s, s)) for e, s in todo[:DIGEST_LINES]]
                more = len(todo) - len(lines)
                body = t("fol_digest", lang, n=len(todo)) + "\n\n" + "\n".join("• " + x for x in lines)
                if more:
                    body += "\n" + t("fol_digest_more", lang, n=more)
                await bot.send_message(chat, body)
                store.mark_notif(chat, [e.key for e, _ in todo], now)
                sent += 1
        except Exception as e:
            if chat_is_gone(e):
                store.forget_chat(chat)  # blocked the bot or the chat is gone: keep nothing
            else:  # a flood wait or a network error: nothing marked, retried next round
                log.warning("follow: send failed, will retry", exc_info=False)
    return sent
