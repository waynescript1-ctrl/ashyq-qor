"""Tells a chat that the donation for its code arrived.

Two ways in:
- poll_once()/run(): ask the backend about every watched code (works with the API).
- on_tx(tx): the sync loop can push a fresh LedgerTx directly.

Stages per watch: waiting -> seen (pending message) -> deleted (confirmed message).
Each round also sends the vote-deadline reminders chats asked for (bot/reminders.py).
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from bot.common import chat_is_gone, zat_to_zec_str
from core.models import LedgerTx
from bot import follow, reminders
from bot.backend import BackendError, FundBackend
from bot.storage import WATCH_TTL, BotStore
from bot.texts import t

log = logging.getLogger(__name__)


class Notifier:
    def __init__(
        self, bot: Bot, store: BotStore, backend: FundBackend,
        min_conf: int = 1, ttl: int = WATCH_TTL,
    ) -> None:
        self.bot = bot
        self.store = store
        self.backend = backend
        self.min_conf = min_conf
        self.ttl = ttl

    async def on_tx(self, tx: LedgerTx) -> bool:
        """Handle one ledger row. Returns True if a message was sent."""
        if tx.direction != "in" or not tx.donor_code or tx.kind in ("vote", "deleg"):  # not donations
            return False
        watch = self.store.get_watch(tx.donor_code)
        if watch is None:
            return False
        chat_id, stage = watch
        lang = self.store.get_lang(chat_id) or "en"
        amount = zat_to_zec_str(tx.amount_zat)
        code = tx.donor_code
        try:
            if tx.confirmations >= self.min_conf:
                await self.bot.send_message(chat_id, t("notify_confirmed", lang, code=code, amount=amount))
                self.store.drop_watch(code)
                return True
            if stage == "waiting":
                await self.bot.send_message(chat_id, t("notify_seen", lang, code=code, amount=amount))
                self.store.set_stage(code, "seen")
                return True
        except Exception as e:
            if chat_is_gone(e):
                # Blocked the bot or the chat is gone: nobody to tell, keep nothing about this chat.
                self.store.forget_chat(chat_id)
            else:  # a flood wait, a network error: keep the stage, retry next round
                log.warning("notify failed for one chat, will retry next round", exc_info=True)
        return False

    async def poll_once(self) -> int:
        self.store.purge_expired(ttl=self.ttl)
        sent = 0
        # Each part runs even when another one fails, so one broken chat or call never starves the rest.
        for part in (self._watches_once,
                     lambda: reminders.send_due(self.bot, self.store, self.backend),
                     lambda: follow.send_due(self.bot, self.store, self.backend)):
            try:
                sent += await part()
            except Exception:
                log.exception("notifier part failed, the others still run")
        return sent

    async def _watches_once(self) -> int:
        sent = 0
        for code, _chat_id, _stage in self.store.watches():
            try:
                tx = await self.backend.lookup(code)
            except BackendError:
                log.warning("lookup failed, will retry next round")
                return sent
            if tx is not None and await self.on_tx(tx):
                sent += 1
        return sent

    async def run(self, interval: float = 20.0) -> None:
        while True:
            try:
                await self.poll_once()
            except Exception:  # keep the loop alive no matter what
                log.exception("notifier round failed")
            await asyncio.sleep(interval)
