"""Wiring: config, dispatcher, real polling and the dry-run console."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import tempfile
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot import handlers
from bot.common import zec_to_zat
from bot.backend import ApiBackend, DemoBackend, FundBackend
from bot.notifier import Notifier
from bot.storage import BotStore

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    """Minimal .env reader; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def build_dispatcher(
    store: BotStore, backend: FundBackend, public_url: str | None = None, min_conf: int = 1,
    keys_mode: str | None = None,
) -> Dispatcher:
    """``keys_mode``: "web" (vote keys only in the donor's browser; default when ``public_url`` is set)
    or "bot" (the bot makes and takes seeds; the default without a page). Env: BOT_VOTE_KEYS."""
    dp = Dispatcher(storage=MemoryStorage())
    dp["store"] = store
    dp["backend"] = backend
    dp["public_url"] = public_url
    keys_mode = (keys_mode or os.environ.get("BOT_VOTE_KEYS", "") or "web").strip().lower()
    if keys_mode not in ("web", "bot"):
        raise ValueError("BOT_VOTE_KEYS must be web or bot")
    dp["keys_mode"] = keys_mode
    dp["min_conf"] = min_conf
    dp["throttle"] = handlers.Throttle()
    # A Router can be attached to one dispatcher only; tests build several.
    old_parent = handlers.router.parent_router
    if old_parent is not None:
        old_parent.sub_routers.remove(handlers.router)
        handlers.router._parent_router = None
    dp.include_router(handlers.router)
    return dp


def make_backend(kind: str) -> FundBackend:
    if kind == "demo":
        return DemoBackend()
    return ApiBackend(os.environ.get("ASHYQ_API_URL", "http://127.0.0.1:8000"))


COMMANDS = {
    "kk": [("start", "Бастау"), ("campaigns", "Жинақтар"), ("check", "Төлемді тексеру"),
           ("verify", "Қорды тексеру"), ("explain", "Есеп қарапайым тілмен"), ("ask", "Zcash туралы сұрақ"), ("remind", "Еске салулар"), ("follow", "Жинақты бақылау"), ("about", "Жоба туралы"), ("forget", "Мені ұмыт")],
    "ru": [("start", "Начать"), ("campaigns", "Сборы"), ("check", "Проверить платёж"),
           ("verify", "Проверить фонд"), ("explain", "Отчёт простыми словами"), ("ask", "Вопрос про Zcash"), ("remind", "Напоминания"), ("follow", "Следить за сбором"), ("about", "О проекте"), ("forget", "Забыть меня")],
    "en": [("start", "Start"), ("campaigns", "Campaigns"), ("check", "Check my donation"),
           ("verify", "Verify the fund"), ("explain", "Audit in plain words"), ("ask", "Ask about Zcash"), ("remind", "Vote reminders"), ("follow", "Follow a campaign"), ("about", "About"), ("forget", "Forget me")],
}


async def run_polling(token: str, backend_kind: str) -> None:
    store = BotStore(os.environ.get("BOT_DB", str(ROOT / "data" / "bot.sqlite")))
    backend = make_backend(backend_kind)
    min_conf = int(os.environ.get("MIN_CONFIRMATIONS", "1"))
    dp = build_dispatcher(store, backend, os.environ.get("PUBLIC_URL"), min_conf)
    bot = Bot(token, default=DefaultBotProperties(parse_mode="HTML"))
    for lang, items in COMMANDS.items():
        cmds = [BotCommand(command=c, description=d) for c, d in items]
        await bot.set_my_commands(cmds, language_code=None if lang == "en" else lang)
    notifier = Notifier(bot, store, backend, min_conf=min_conf)
    task = asyncio.create_task(notifier.run(float(os.environ.get("NOTIFY_INTERVAL", "20"))))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await backend.close()
        await bot.session.close()
        store.close()


DRY_HELP = """Dry run: nothing is sent to Telegram.
  any text        - message from the user (e.g. /start, 0.25, a donor code)
  !N              - press button N from the last keyboard
  !press DATA     - press a button by its callback data
  !pay CODE ZEC [CONF] - demo backend only: pretend the chain saw a payment
  !poll           - run one notifier round
  !quit"""


async def run_dry(backend_kind: str, lang: str | None, script: list[str] | None) -> None:
    from bot.dryrun import DryRunSession, FakeChat, make_bot

    session = DryRunSession(echo=True, save_dir=Path(tempfile.gettempdir()) / "ashyq-dryrun")
    bot = make_bot(session)
    store = BotStore(":memory:")
    backend = make_backend(backend_kind)
    dp = build_dispatcher(store, backend, os.environ.get("PUBLIC_URL"))
    chat = FakeChat(dp, bot, language_code=lang)
    notifier = Notifier(bot, store, backend)
    print(DRY_HELP)
    lines = iter(script) if script is not None else None
    while True:
        if lines is not None:
            line = next(lines, None)
            if line is None:
                break
            print(f"\n> {line}")
        else:
            try:
                line = input("\n> ")
            except EOFError:
                break
        line = line.strip()
        if not line:
            continue
        if line in ("!quit", "!q"):
            break
        if line == "!poll":
            print(f"(notifier sent {await notifier.poll_once()} message(s))")
        elif line.startswith("!pay "):
            if not isinstance(backend, DemoBackend):
                print("(!pay works only with the demo backend)")
                continue
            parts = line.split()
            code = parts[1] if parts[1] != "last" else next(reversed(backend.issued), "")
            conf = int(parts[3]) if len(parts) > 3 else 0
            backend.simulate_payment(code, zec_to_zat(parts[2]), conf)
            print(f"(chain: {parts[2]} ZEC for {code}, {conf} confirmation(s))")
        elif line.startswith("!press "):
            await chat.press(line.split(" ", 1)[1])
        elif line[0] == "!" and line[1:].isdigit():
            buttons = session.last_buttons()
            i = int(line[1:]) - 1
            if 0 <= i < len(buttons):
                await chat.press(buttons[i][1])
            else:
                print("(no such button)")
        else:
            await chat.say(line)
    await backend.close()
    store.close()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser(prog="python -m bot", description="Ashyq Qor Telegram bot")
    p.add_argument("--dry-run", action="store_true", help="console mode, no Telegram")
    p.add_argument("--backend", choices=("api", "demo"), default=os.environ.get("ASHYQ_BACKEND"))
    p.add_argument("--lang", default="ru", help="dry run: Telegram language of the fake user")
    p.add_argument("--script", help="dry run: file with one input per line")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if not args.dry_run else logging.WARNING)

    if args.dry_run:
        script = None
        if args.script:
            script = Path(args.script).read_text(encoding="utf-8-sig").splitlines()
        asyncio.run(run_dry(args.backend or "demo", args.lang, script))
        return 0

    token = os.environ.get("BOT_TOKEN")
    if not token:
        print("BOT_TOKEN is not set. Put it in .env or run with --dry-run.", file=sys.stderr)
        return 2
    asyncio.run(run_polling(token, args.backend or "api"))
    return 0
