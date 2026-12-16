"""Run the real handlers without Telegram.

DryRunSession replaces aiogram's HTTP session: every Bot API call is recorded
(and optionally printed) instead of being sent. Updates are built locally and
fed to the Dispatcher, so the same code paths run as in production.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.methods import TelegramMethod
from aiogram.types import CallbackQuery, Chat, InputFile, Message, Update, User

DRY_TOKEN = "123456:DRY-RUN-NOT-A-REAL-TOKEN"
_ids = itertools.count(1)


@dataclass
class Sent:
    method: str
    chat_id: int | None
    text: str | None
    photo: bytes | None
    buttons: list[list[tuple[str, str]]]


def _buttons(markup: Any) -> list[list[tuple[str, str]]]:
    if markup is None or not hasattr(markup, "inline_keyboard"):
        return []
    return [[(b.text, b.callback_data or b.url or "") for b in row] for row in markup.inline_keyboard]


def _read_input_file(f: Any) -> bytes | None:
    if isinstance(f, InputFile) and hasattr(f, "data"):
        return f.data
    return None


class DryRunSession(BaseSession):
    def __init__(self, echo: bool = False, save_dir: str | Path | None = None) -> None:
        super().__init__()
        self.sent: list[Sent] = []
        self.echo = echo
        self.save_dir = Path(save_dir) if save_dir else None

    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any):  # pragma: no cover
        if False:
            yield b""

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
        name = type(method).__name__
        chat_id = getattr(method, "chat_id", None)
        text = getattr(method, "text", None) or getattr(method, "caption", None)
        photo = _read_input_file(getattr(method, "photo", None))
        rec = Sent(name, chat_id, text, photo, _buttons(getattr(method, "reply_markup", None)))
        self.sent.append(rec)
        if self.echo:
            self._print(rec)
        if name in ("SendMessage", "SendPhoto", "EditMessageText"):
            return Message(
                message_id=next(_ids),
                date=datetime.now(timezone.utc),
                chat=Chat(id=chat_id or 0, type="private"),
                text=text if name != "SendPhoto" else None,
                caption=text if name == "SendPhoto" else None,
            )
        if name == "GetMe":
            return User(id=123456, is_bot=True, first_name="Ashyq Qor (dry run)", username="ashyq_dry_bot")
        return True

    def _print(self, rec: Sent) -> None:
        if rec.method == "AnswerCallbackQuery":
            return
        tag = {"SendMessage": "bot", "EditMessageText": "bot (edit)", "SendPhoto": "bot (photo)"}.get(
            rec.method, rec.method
        )
        print(f"\n[{tag}]")
        if rec.photo is not None:
            where = ""
            if self.save_dir:
                self.save_dir.mkdir(parents=True, exist_ok=True)
                path = self.save_dir / f"qr-{int(time.time() * 1000)}.png"
                path.write_bytes(rec.photo)
                where = f" -> {path}"
            print(f"<QR image, {len(rec.photo)} bytes{where}>")
        if rec.text:
            print(rec.text)
        n = 0
        for row in rec.buttons:
            cells = []
            for label, data in row:
                n += 1
                cells.append(f"[{n}] {label} ({data})")
            print("   " + "   ".join(cells))

    def last_buttons(self) -> list[tuple[str, str]]:
        for rec in reversed(self.sent):
            if rec.buttons:
                return [b for row in rec.buttons for b in row]
        return []


def make_bot(session: BaseSession) -> Bot:
    return Bot(DRY_TOKEN, session=session, default=DefaultBotProperties(parse_mode="HTML"))


class FakeChat:
    """One simulated Telegram user talking to the bot."""

    def __init__(self, dp: Dispatcher, bot: Bot, chat_id: int = 1001, language_code: str | None = "ru") -> None:
        self.dp = dp
        self.bot = bot
        self.chat = Chat(id=chat_id, type="private")
        self.user = User(id=chat_id, is_bot=False, first_name="Donor", language_code=language_code)
        self.last_message_id = 0

    async def say(self, text: str) -> None:
        msg = Message(
            message_id=next(_ids), date=datetime.now(timezone.utc), chat=self.chat,
            from_user=self.user, text=text,
        )
        await self.dp.feed_update(self.bot, Update(update_id=next(_ids), message=msg))

    async def press(self, data: str, on_text: str = "menu") -> None:
        origin = Message(
            message_id=next(_ids), date=datetime.now(timezone.utc), chat=self.chat,
            from_user=self.user, text=on_text,
        )
        cb = CallbackQuery(
            id=str(next(_ids)), from_user=self.user, chat_instance="dry", data=data, message=origin
        )
        await self.dp.feed_update(self.bot, Update(update_id=next(_ids), callback_query=cb))
