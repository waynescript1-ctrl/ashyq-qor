"""Shared setup for bot tests (not collected by pytest)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.app import build_dispatcher  # noqa: E402
from bot.backend import DemoBackend  # noqa: E402
from bot.dryrun import DryRunSession, FakeChat, make_bot  # noqa: E402
from bot.storage import BotStore  # noqa: E402


class Harness:
    def __init__(self, language_code: str | None = "ru", public_url: str | None = None,
                 keys_mode: str | None = None) -> None:
        self.session = DryRunSession()
        self.bot = make_bot(self.session)
        self.store = BotStore(":memory:")
        self.backend = DemoBackend()
        self.dp = build_dispatcher(self.store, self.backend, public_url, keys_mode=keys_mode)
        self.chat = FakeChat(self.dp, self.bot, chat_id=1001, language_code=language_code)

    @property
    def sent(self):
        return self.session.sent

    def texts(self) -> list[str]:
        return [s.text or "" for s in self.sent if s.method != "AnswerCallbackQuery"]

    def last_text(self) -> str:
        return self.texts()[-1]

    def clear(self) -> None:
        self.session.sent.clear()
