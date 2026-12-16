"""Telegram handlers. Dependencies (store, backend, public_url) come from Dispatcher data."""

from __future__ import annotations

import html
import logging
from decimal import InvalidOperation

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot._compat import (
    Campaign,
    LedgerTx,
    normalize_donor_code,
    qr_png_bytes,
    zat_to_zec_str,
    zec_str_to_zat,
)
from bot.backend import BackendError, FundBackend
from bot.storage import BotStore
from bot.texts import CHOOSE_LANG, LANG_BUTTONS, LANGS, pick_lang, t

log = logging.getLogger(__name__)
router = Router(name="ashyq")

PRESET_AMOUNTS_ZAT = (1_000_000, 5_000_000, 10_000_000, 50_000_000)  # 0.01 / 0.05 / 0.1 / 0.5 ZEC
MAX_AMOUNT_ZAT = 21_000_000 * 100_000_000


class Flow(StatesGroup):
    amount = State()
    code = State()


@router.message.outer_middleware()
async def commands_reset_state(handler, event: Message, data: dict):
    """Any /command abandons a half-finished input (amount or code)."""
    state: FSMContext | None = data.get("state")
    if state is not None and event.text and event.text.startswith("/"):
        await state.clear()
    return await handler(event, data)


# helpers -------------------------------------------------------------------

def btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def lang_of(store: BotStore, chat_id: int, user_lang: str | None = None) -> str:
    return store.get_lang(chat_id) or pick_lang(user_lang)


def title_of(c: Campaign, lang: str) -> str:
    return getattr(c, f"title_{lang}", None) or c.title_en or c.slug


def lang_kb() -> InlineKeyboardMarkup:
    return kb([btn(LANG_BUTTONS[code], f"lang:{code}") for code in LANGS])


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    return kb(
        [btn(t("btn_campaigns", lang), "camps")],
        [btn(t("btn_check", lang), "check")],
        [btn(t("btn_verify", lang), "verify"), btn(t("btn_about", lang), "about")],
        [btn(t("btn_lang", lang), "langs")],
    )


def back_kb(lang: str, data: str = "menu") -> InlineKeyboardMarkup:
    return kb([btn(t("btn_back", lang), data)])


async def show(cb: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Edit the message the button was on; fall back to a new message."""
    await cb.answer()
    msg = cb.message
    if isinstance(msg, Message) and msg.text is not None:
        try:
            await msg.edit_text(text, reply_markup=markup)
            return
        except TelegramBadRequest:
            pass
    if msg is not None:
        await cb.bot.send_message(msg.chat.id, text, reply_markup=markup)


def status_text(code: str, tx: LedgerTx | None, lang: str, min_conf: int = 1) -> str:
    if tx is None:
        return t("status_none", lang, code=code)
    amount = zat_to_zec_str(tx.amount_zat)
    if tx.confirmations >= min_conf:
        block = t("block", lang, h=tx.block_height) if tx.block_height else ""
        return t("status_confirmed", lang, code=code, amount=amount, block=block)
    return t("status_pending", lang, code=code, amount=amount)


def parse_amount(text: str) -> int | None:
    try:
        zat = zec_str_to_zat(text)
    except (InvalidOperation, ValueError):
        return None
    if zat <= 0 or zat > MAX_AMOUNT_ZAT:
        return None
    return zat


# start / language / menu ---------------------------------------------------

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, store: BotStore) -> None:
    await state.clear()
    if store.get_lang(message.chat.id) is None:
        await message.answer(CHOOSE_LANG, reply_markup=lang_kb())
        return
    lang = lang_of(store, message.chat.id)
    await message.answer(t("menu", lang), reply_markup=menu_kb(lang))


@router.message(Command("lang", "language"))
async def cmd_lang(message: Message) -> None:
    await message.answer(CHOOSE_LANG, reply_markup=lang_kb())


@router.callback_query(F.data == "langs")
async def cb_langs(cb: CallbackQuery) -> None:
    await show(cb, CHOOSE_LANG, lang_kb())


@router.callback_query(F.data.startswith("lang:"))
async def cb_lang(cb: CallbackQuery, store: BotStore) -> None:
    lang = cb.data.split(":", 1)[1]
    if lang not in LANGS:
        await cb.answer()
        return
    store.set_lang(cb.message.chat.id, lang)
    await show(cb, t("menu", lang), menu_kb(lang))


@router.message(Command("help", "menu"))
async def cmd_menu(message: Message, state: FSMContext, store: BotStore) -> None:
    await state.clear()
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await message.answer(t("menu", lang), reply_markup=menu_kb(lang))


@router.callback_query(F.data == "menu")
async def cb_menu(cb: CallbackQuery, state: FSMContext, store: BotStore) -> None:
    await state.clear()
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await show(cb, t("menu", lang), menu_kb(lang))


# campaigns -----------------------------------------------------------------

async def campaigns_view(lang: str, backend: FundBackend) -> tuple[str, InlineKeyboardMarkup]:
    items = await backend.campaigns()
    if not items:
        return t("no_campaigns", lang), back_kb(lang)
    rows = [[btn(title_of(c, lang), f"camp:{c.slug}")] for c in items]
    rows.append([btn(t("btn_back", lang), "menu")])
    return t("campaigns_title", lang), kb(*rows)


async def card_view(
    slug: str, lang: str, backend: FundBackend, public_url: str | None
) -> tuple[str, InlineKeyboardMarkup]:
    s = await backend.summary(slug)
    if s is None:
        return t("not_found", lang), back_kb(lang, "camps")
    goal = s.campaign.goal_zat
    pct = min(100, round(s.raised_zat * 100 / goal)) if goal else 0
    text = t(
        "card",
        lang,
        title=html.escape(title_of(s.campaign, lang)),
        raised=zat_to_zec_str(s.raised_zat),
        spent=zat_to_zec_str(s.spent_zat),
        balance=zat_to_zec_str(s.balance_zat),
        goal=zat_to_zec_str(goal),
        pct=pct,
    )
    if public_url:
        url = f"{public_url.rstrip('/')}/?c={slug}"
        text += "\n\n" + t("page_link", lang, url=html.escape(url))
    markup = kb(
        [btn(t("btn_donate", lang), f"don:{slug}")],
        [btn(t("btn_verify", lang), f"ver:{slug}"), btn(t("btn_back", lang), "camps")],
    )
    return text, markup


@router.message(Command("campaigns"))
async def cmd_campaigns(message: Message, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    try:
        text, markup = await campaigns_view(lang, backend)
    except BackendError:
        log.exception("campaigns failed")
        await message.answer(t("error", lang))
        return
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data == "camps")
async def cb_campaigns(cb: CallbackQuery, state: FSMContext, store: BotStore, backend: FundBackend) -> None:
    await state.clear()
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    try:
        text, markup = await campaigns_view(lang, backend)
    except BackendError:
        log.exception("campaigns failed")
        text, markup = t("error", lang), back_kb(lang)
    await show(cb, text, markup)


@router.callback_query(F.data.startswith("camp:"))
async def cb_card(
    cb: CallbackQuery, store: BotStore, backend: FundBackend, public_url: str | None = None
) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    try:
        text, markup = await card_view(cb.data.split(":", 1)[1], lang, backend, public_url)
    except BackendError:
        log.exception("card failed")
        text, markup = t("error", lang), back_kb(lang, "camps")
    await show(cb, text, markup)


# donate --------------------------------------------------------------------

@router.callback_query(F.data.startswith("don:"))
async def cb_donate(cb: CallbackQuery, store: BotStore, backend: FundBackend) -> None:
    slug = cb.data.split(":", 1)[1]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    try:
        s = await backend.summary(slug)
    except BackendError:
        s = None
    if s is None:
        await show(cb, t("not_found", lang), back_kb(lang, "camps"))
        return
    presets = [btn(f"{zat_to_zec_str(z)} ZEC", f"amt:{slug}:{z}") for z in PRESET_AMOUNTS_ZAT]
    markup = kb(
        presets[:2],
        presets[2:],
        [btn(t("btn_custom", lang), f"amtc:{slug}")],
        [btn(t("btn_back", lang), f"camp:{slug}")],
    )
    await show(cb, t("choose_amount", lang, title=html.escape(title_of(s.campaign, lang))), markup)


@router.callback_query(F.data.startswith("amtc:"))
async def cb_custom_amount(cb: CallbackQuery, state: FSMContext, store: BotStore) -> None:
    slug = cb.data.split(":", 1)[1]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await state.set_state(Flow.amount)
    await state.update_data(slug=slug)
    await show(cb, t("ask_amount", lang), back_kb(lang, f"don:{slug}"))


PLAIN_TEXT = F.text & ~F.text.startswith("/")


@router.message(Flow.amount, PLAIN_TEXT)
async def msg_amount(message: Message, state: FSMContext, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, message.chat.id)
    zat = parse_amount(message.text)
    if zat is None:
        await message.answer(t("bad_amount", lang))
        return
    slug = (await state.get_data()).get("slug")
    await state.clear()
    await send_request(message.chat.id, message.bot, slug, zat, lang, store, backend)


@router.callback_query(F.data.startswith("amt:"))
async def cb_amount(cb: CallbackQuery, store: BotStore, backend: FundBackend) -> None:
    _, slug, zat = cb.data.split(":", 2)
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await cb.answer()
    await send_request(cb.message.chat.id, cb.bot, slug, int(zat), lang, store, backend)


async def send_request(chat_id, bot, slug, amount_zat, lang, store: BotStore, backend: FundBackend) -> None:
    try:
        req = await backend.create_request(slug, amount_zat)
    except BackendError:
        log.exception("create_request failed")
        await bot.send_message(chat_id, t("error", lang))
        return
    store.add_watch(req.donor_code, chat_id)
    png = None
    if req.qr_png_path:
        try:
            with open(req.qr_png_path, "rb") as fh:
                png = fh.read()
        except OSError:
            png = None
    if png is None:
        png = qr_png_bytes(req.uri)
    await bot.send_photo(
        chat_id,
        BufferedInputFile(png, filename=f"ashyq-{req.donor_code}.png"),
        caption=t("qr_caption", lang),
    )
    await bot.send_message(
        chat_id,
        t(
            "request",
            lang,
            uri=html.escape(req.uri),
            address=html.escape(req.address),
            amount=zat_to_zec_str(req.amount_zat),
            memo=html.escape(req.memo),
            code=req.donor_code,
        ),
        reply_markup=kb([btn(t("btn_check", lang), f"chk:{req.donor_code}"), btn(t("btn_menu", lang), "menu")]),
    )


# check my donation ---------------------------------------------------------

async def reply_status(message_or_chat, bot, code: str, lang: str, backend: FundBackend, min_conf: int) -> None:
    try:
        tx = await backend.lookup(code)
        text = status_text(code, tx, lang, min_conf)
    except BackendError:
        text = t("error", lang)
    await bot.send_message(message_or_chat, text, reply_markup=kb([btn(t("btn_menu", lang), "menu")]))


@router.message(Command("check"))
async def cmd_check(
    message: Message, command: CommandObject, state: FSMContext, store: BotStore,
    backend: FundBackend, min_conf: int = 1,
) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    if not command.args:
        await state.set_state(Flow.code)
        await message.answer(t("check_ask", lang))
        return
    code = normalize_donor_code(command.args)
    if code is None:
        await message.answer(t("check_bad", lang))
        return
    await reply_status(message.chat.id, message.bot, code, lang, backend, min_conf)


@router.callback_query(F.data == "check")
async def cb_check(cb: CallbackQuery, state: FSMContext, store: BotStore) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await state.set_state(Flow.code)
    await show(cb, t("check_ask", lang), back_kb(lang))


@router.callback_query(F.data.startswith("chk:"))
async def cb_check_code(cb: CallbackQuery, store: BotStore, backend: FundBackend, min_conf: int = 1) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await cb.answer()
    code = normalize_donor_code(cb.data.split(":", 1)[1]) or ""
    await reply_status(cb.message.chat.id, cb.bot, code, lang, backend, min_conf)


@router.message(Flow.code, PLAIN_TEXT)
async def msg_code(message: Message, state: FSMContext, store: BotStore, backend: FundBackend, min_conf: int = 1) -> None:
    lang = lang_of(store, message.chat.id)
    code = normalize_donor_code(message.text)
    if code is None:
        await message.answer(t("check_bad", lang))
        return
    await state.clear()
    await reply_status(message.chat.id, message.bot, code, lang, backend, min_conf)


# verify / about / forget ---------------------------------------------------

async def verify_view(slug: str, lang: str, backend: FundBackend) -> tuple[str, InlineKeyboardMarkup]:
    s = await backend.summary(slug)
    if s is None:
        return t("not_found", lang), back_kb(lang)
    title = html.escape(title_of(s.campaign, lang))
    if not s.viewing_key:
        return t("no_key", lang, title=title), back_kb(lang, f"camp:{slug}")
    return t("verify", lang, title=title, key=html.escape(s.viewing_key)), back_kb(lang, f"camp:{slug}")


async def verify_entry(lang: str, backend: FundBackend) -> tuple[str, InlineKeyboardMarkup]:
    items = await backend.campaigns()
    if not items:
        return t("no_campaigns", lang), back_kb(lang)
    if len(items) == 1:
        return await verify_view(items[0].slug, lang, backend)
    rows = [[btn(title_of(c, lang), f"ver:{c.slug}")] for c in items]
    rows.append([btn(t("btn_back", lang), "menu")])
    return t("verify_pick", lang), kb(*rows)


@router.message(Command("verify"))
async def cmd_verify(message: Message, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    try:
        text, markup = await verify_entry(lang, backend)
    except BackendError:
        text, markup = t("error", lang), None
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data == "verify")
async def cb_verify(cb: CallbackQuery, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    try:
        text, markup = await verify_entry(lang, backend)
    except BackendError:
        text, markup = t("error", lang), back_kb(lang)
    await show(cb, text, markup)


@router.callback_query(F.data.startswith("ver:"))
async def cb_verify_one(cb: CallbackQuery, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    try:
        text, markup = await verify_view(cb.data.split(":", 1)[1], lang, backend)
    except BackendError:
        text, markup = t("error", lang), back_kb(lang)
    await show(cb, text, markup)


@router.message(Command("about"))
async def cmd_about(message: Message, store: BotStore) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await message.answer(t("about", lang), reply_markup=back_kb(lang))


@router.callback_query(F.data == "about")
async def cb_about(cb: CallbackQuery, store: BotStore) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await show(cb, t("about", lang), back_kb(lang))


@router.message(Command("forget"))
async def cmd_forget(message: Message, state: FSMContext, store: BotStore) -> None:
    # Language is read before it is deleted so the reply is still in it.
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    had_lang = store.get_lang(message.chat.id) is not None
    await state.clear()
    n = store.forget_chat(message.chat.id)
    if n == 0 and not had_lang:
        await message.answer(t("forget_none", lang))
    else:
        await message.answer(t("forget_done", lang, n=n))


# a bare code typed anywhere is treated as a lookup
@router.message(F.text.func(lambda s: normalize_donor_code(s) is not None))
async def msg_bare_code(message: Message, store: BotStore, backend: FundBackend, min_conf: int = 1) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await reply_status(message.chat.id, message.bot, normalize_donor_code(message.text), lang, backend, min_conf)


@router.message()
async def msg_fallback(message: Message, store: BotStore) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await message.answer(t("menu", lang), reply_markup=menu_kb(lang))
