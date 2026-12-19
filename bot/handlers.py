"""Telegram handlers. Dependencies (store, backend, public_url) come from Dispatcher data."""

from __future__ import annotations

import html
import logging
import time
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

from bot import guard
from bot.backend import BackendError, FundBackend, VoteRejected
from bot.common import format_seed, norm_code, qr_png_bytes, zat_to_zec_str, zec_to_zat
from core import ask as ask_mod
from core.models import Campaign, LedgerTx
from bot.storage import MAX_CODES, MAX_FOLLOWS, BotStore
from bot.texts import CHOOSE_LANG, LANG_BUTTONS, LANGS, T, pick_lang, t
from core.memo import SLUG_RE

log = logging.getLogger(__name__)
router = Router(name="ashyq")

PRESET_AMOUNTS_ZAT = (1_000_000, 5_000_000, 10_000_000, 50_000_000)  # 0.01 / 0.05 / 0.1 / 0.5 ZEC
MAX_AMOUNT_ZAT = 21_000_000 * 100_000_000


class Flow(StatesGroup):
    amount = State()
    code = State()
    vote_key = State()


class Throttle:
    """At most ``limit`` updates per chat in ``window`` seconds; the rest are dropped.

    One chat cannot make the bot (and the fund API behind it) do unbounded work.
    Only timestamps per chat_id, in memory, for ``window`` seconds; /forget drops them.
    """

    def __init__(self, limit: int = 8, window: float = 10.0) -> None:
        self.limit, self.window = limit, window
        self._hits: dict[int, list[float]] = {}
        self._warned: set[int] = set()

    def __contains__(self, chat_id: int) -> bool:
        return chat_id in self._hits

    def hit(self, chat_id: int, now: float | None = None) -> str:
        """"ok" (go on), "warn" (first refusal: say so once) or "drop"."""
        now = time.monotonic() if now is None else now
        recent = [x for x in self._hits.get(chat_id, ()) if now - x < self.window]
        if len(recent) >= self.limit:
            self._hits[chat_id] = recent
            if chat_id in self._warned:
                return "drop"
            self._warned.add(chat_id)
            return "warn"
        recent.append(now)
        self._hits[chat_id] = recent
        self._warned.discard(chat_id)
        if len(self._hits) > 10_000:
            for cid in [c for c, xs in self._hits.items() if not xs or now - xs[-1] >= self.window]:
                self.forget(cid)
        return "ok"

    def forget(self, chat_id: int) -> None:
        self._hits.pop(chat_id, None)
        self._warned.discard(chat_id)


def _chat_id(event) -> int | None:
    if isinstance(event, CallbackQuery):
        return event.message.chat.id if event.message is not None else event.from_user.id
    return event.chat.id if getattr(event, "chat", None) is not None else None


async def throttle_updates(handler, event, data: dict):
    throttle: Throttle | None = data.get("throttle")
    chat_id = _chat_id(event)
    if throttle is None or chat_id is None:
        return await handler(event, data)
    verdict = throttle.hit(chat_id)
    if verdict == "ok":
        return await handler(event, data)
    if isinstance(event, CallbackQuery):
        try:
            await event.answer()
        except Exception:
            pass
    if verdict == "warn":
        store: BotStore | None = data.get("store")
        lang = (store.get_lang(chat_id) if store else None) or "en"
        bot = data.get("bot") or event.bot
        await bot.send_message(chat_id, t("slow_down", lang))
    return None


PUBLIC_KEYS_TTL = 600.0


async def public_viewing_keys(backend: FundBackend | None) -> frozenset[str]:
    """The fund's own published viewing keys: pasting one of those is not a leak."""
    if backend is None:
        return frozenset()
    cached = getattr(backend, "_guard_public_keys", None)
    if cached is not None and time.monotonic() - cached[0] < PUBLIC_KEYS_TTL:
        return cached[1]
    keys: set[str] = set()
    try:
        for c in await backend.campaigns():
            s = await backend.summary(c.slug)
            if s is not None and s.viewing_key:
                keys.add(s.viewing_key)
    except BackendError:
        return frozenset()
    out = frozenset(keys)
    try:
        backend._guard_public_keys = (time.monotonic(), out)  # type: ignore[attr-defined]
    except AttributeError:
        pass
    return out


async def secret_guard(handler, event: Message, data: dict):
    """Runs before anything else: a pasted seed phrase, spending key, private viewing key or bot
    token is deleted from the chat, never reaches a handler, the dialog state or a log line."""
    text = event.text or event.caption
    found = guard.detect(text)
    if found is not None and found.kind == "viewing":
        found = guard.detect(text, await public_viewing_keys(data.get("backend")))
    if found is None:
        return await handler(event, data)
    try:
        await event.delete()
        deleted = True
    except Exception:
        deleted = False
    state: FSMContext | None = data.get("state")
    if state is not None:
        await state.clear()  # a half-finished input is abandoned; nothing of this message is kept
    log.info("secret guard: removed a %s (deleted from chat: %s)", found.kind, deleted)  # the kind only
    throttle: Throttle | None = data.get("throttle")
    if throttle is not None and throttle.hit(event.chat.id) != "ok":
        return None  # still deleted, but a flood gets no replies
    store: BotStore | None = data.get("store")
    lang = (store.get_lang(event.chat.id) if store else None) or pick_lang(
        event.from_user.language_code if event.from_user else None)
    note = t("secret_deleted" if deleted else "secret_not_deleted", lang)
    await event.bot.send_message(event.chat.id, t(f"secret_{found.kind}", lang) + "\n\n" + note)
    return None


router.message.outer_middleware(secret_guard)
router.edited_message.outer_middleware(secret_guard)
router.message.outer_middleware(throttle_updates)
router.callback_query.outer_middleware(throttle_updates)


def valid_slug(slug: str | None) -> bool:
    """Callback data comes from the client and can be forged: check before using it."""
    return isinstance(slug, str) and bool(SLUG_RE.match(slug))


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


def url_btn(text: str, url: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, url=url)


def page_url(public_url: str, slug: str, *rest: str | int) -> str:
    """Deep link into the public page: #/c/<slug>[/donate | /vote/<pid>]."""
    return "/".join([f"{public_url.rstrip('/')}/#/c/{slug}", *map(str, rest)])


def web_keys(keys_mode: str | None, public_url: str | None) -> bool:
    """Vote keys are made and used in the donor's browser, never in the bot (SECURITY_REVIEW R-01).

    ``BOT_VOTE_KEYS=web`` (the default whenever PUBLIC_URL is set): the bot hands out deep links to
    the page. ``BOT_VOTE_KEYS=bot`` (the default without a page, e.g. the console dry run): the
    bot makes the seed and takes it back to vote, as before."""
    return bool(public_url) and (keys_mode or "web") == "web"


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
        zat = zec_to_zat(text)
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
        url = page_url(public_url, slug)
        text += "\n\n" + t("page_link", lang, url=html.escape(url))
    markup = kb(
        [btn(t("btn_donate", lang), f"don:{slug}")],
        [btn(t("btn_proposals", lang), f"props:{slug}")],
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

async def web_donate(cb: CallbackQuery, slug: str, lang: str, public_url: str) -> None:
    if not valid_slug(slug):
        await cb.answer()
        return
    await show(cb, t("web_donate", lang), kb([url_btn(t("btn_open_donate", lang), page_url(public_url, slug, "donate"))],
                                              [btn(t("btn_check", lang), "check")],
                                              [btn(t("btn_back", lang), f"camp:{slug}")]))


@router.callback_query(F.data.startswith("don:"))
async def cb_donate(cb: CallbackQuery, store: BotStore, backend: FundBackend, public_url: str | None = None,
                    keys_mode: str | None = None) -> None:
    slug = cb.data.split(":", 1)[1]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    if web_keys(keys_mode, public_url):
        return await web_donate(cb, slug, lang, public_url)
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
async def cb_custom_amount(cb: CallbackQuery, state: FSMContext, store: BotStore, public_url: str | None = None,
                           keys_mode: str | None = None) -> None:
    slug = cb.data.split(":", 1)[1]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    if web_keys(keys_mode, public_url):
        return await web_donate(cb, slug, lang, public_url)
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
async def cb_amount(cb: CallbackQuery, store: BotStore, backend: FundBackend, public_url: str | None = None,
                    keys_mode: str | None = None) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    if web_keys(keys_mode, public_url):  # an old or forged button: the bot makes no seed in this mode
        return await web_donate(cb, cb.data.split(":")[1] if cb.data.count(":") >= 1 else "", lang, public_url)
    await cb.answer()
    parts = cb.data.split(":")
    zat = int(parts[2]) if len(parts) == 3 and parts[2].isdigit() and len(parts[2]) <= 16 else 0
    if not valid_slug(parts[1] if len(parts) == 3 else None) or not 0 < zat <= MAX_AMOUNT_ZAT:
        await cb.bot.send_message(cb.message.chat.id, t("bad_amount", lang))
        return
    await send_request(cb.message.chat.id, cb.bot, parts[1], zat, lang, store, backend)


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
    text = t(
        "request",
        lang,
        uri=html.escape(req.uri),
        address=html.escape(req.address),
        amount=zat_to_zec_str(req.amount_zat),
        memo=html.escape(req.memo),
        code=html.escape(req.donor_code),
    )
    if getattr(req, "vote_key", None):
        text += "\n\n" + t("vote_key_issued", lang, key=format_seed(req.vote_key))
    await bot.send_message(
        chat_id,
        text,
        reply_markup=kb([btn(t("btn_check", lang), f"chk:{req.donor_code}"), btn(t("btn_menu", lang), "menu")]),
    )


# check my donation ---------------------------------------------------------

async def reply_status(message_or_chat, bot, code: str, lang: str, backend: FundBackend, min_conf: int) -> None:
    done = False
    try:
        tx = await backend.lookup(code)
        text = status_text(code, tx, lang, min_conf)
        done = tx is not None and tx.confirmations >= min_conf
    except BackendError:
        text = t("error", lang)
    # not there yet: one tap to ask again instead of typing the code again
    again = [] if done else [btn(t("btn_again", lang), f"chk:{code}")]
    await bot.send_message(message_or_chat, text, reply_markup=kb([*again, btn(t("btn_menu", lang), "menu")]))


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
    code = norm_code(command.args)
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
    code = norm_code(cb.data.split(":", 1)[1]) or ""
    await reply_status(cb.message.chat.id, cb.bot, code, lang, backend, min_conf)


@router.message(Flow.code, PLAIN_TEXT)
async def msg_code(message: Message, state: FSMContext, store: BotStore, backend: FundBackend, min_conf: int = 1) -> None:
    lang = lang_of(store, message.chat.id)
    code = norm_code(message.text)
    if code is None:
        await message.answer(t("check_bad", lang))
        return
    await state.clear()
    await reply_status(message.chat.id, message.bot, code, lang, backend, min_conf)


# proposals and votes --------------------------------------------------------

BAR_LEN = 10


def tally_bar(yes: int, no: int) -> str:
    total = yes + no
    filled = round(BAR_LEN * yes / total) if total else 0
    return "▓" * filled + "░" * (BAR_LEN - filled)


def proposal_text(p: dict, lang: str) -> str:
    prop = p["proposal"]
    title = prop.get(f"title_{lang}") or prop.get("title_en") or ""
    status = p["status"]
    when = (t("prop_open", lang, h=int(prop["deadline_height"]), n=int(p["blocks_left"])) if status == "open"
            else t("prop_closed", lang, h=int(prop["deadline_height"])))
    st_key = f"st_{status}"
    st = t(st_key, lang) if st_key in T else html.escape(str(status))
    lines = [
        f"<b>P{int(prop['id'])}. {html.escape(title)}</b>",
        t("prop_line", lang, amount=zat_to_zec_str(prop["amount_zat"]), to=html.escape(str(prop["recipient"]))),
        f"{st}. {when}",
        f"{tally_bar(p['yes_zat'], p['no_zat'])} "
        + t("prop_tally", lang, yes=zat_to_zec_str(p["yes_zat"]), yn=p["yes_voters"],
            no=zat_to_zec_str(p["no_zat"]), nn=p["no_voters"]),
    ]
    # the campaign's optional vote rule (core.governance.VoteRule): these keys exist only when it is on
    if "abstain_zat" in p:
        lines.append(t("prop_abstain", lang, v=zat_to_zec_str(p["abstain_zat"]), n=int(p["abstain_voters"])))
    cf = p.get("conflicts")
    if cf:
        lines.append(t("prop_conflicts", lang, c=int(cf["conflicted_codes"]),
                       how=t("prop_conflicts_out" if cf.get("excluded") else "prop_conflicts_in", lang)))
    dg = p.get("delegation")
    if dg and dg.get("delegated_zat"):
        lines.append(t("prop_delegated", lang, v=zat_to_zec_str(dg["delegated_zat"])))
    if p.get("spent_zat"):
        lines.append(t("prop_spent", lang, amount=zat_to_zec_str(p["spent_zat"])))
    return "\n".join(lines)


async def proposals_view(slug: str, lang: str, backend: FundBackend,
                         reminding: bool | None = None, web: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    """``web``: the public page URL when vote keys stay in the browser (votes are deep links)."""
    items = await backend.proposals(slug)
    back = btn(t("btn_back", lang), f"camp:{slug}")
    if not items:
        return t("no_proposals", lang), kb([back])
    text = t("proposals_title", lang) + "\n\n" + "\n\n".join(proposal_text(p, lang) for p in items)
    if web and any(p["status"] == "open" for p in items):
        text += "\n\n" + t("web_vote", lang)
    rows = []
    for p in items:
        if p["status"] == "open":
            pid = p["proposal"]["id"]
            if web:
                rows.append([url_btn(t("btn_vote_page", lang, pid=int(pid)), page_url(web, slug, "vote", int(pid)))])
                continue
            row = [btn(f"P{pid}: {t('btn_yes', lang)}", f"vote:{pid}:yes"),
                   btn(f"P{pid}: {t('btn_no', lang)}", f"vote:{pid}:no")]
            if (p.get("vote_rule") or {}).get("abstain"):  # only where the campaign counts abstain
                row.append(btn(f"P{pid}: {t('btn_abstain', lang)}", f"vote:{pid}:abstain"))
            rows.append(row)
    if reminding is not None:
        rows.append([btn(t("btn_remind_off", lang), f"remoff:{slug}") if reminding
                     else btn(t("btn_remind_on", lang), f"remon:{slug}")])
    rows.append([back])
    return text, kb(*rows)


@router.callback_query(F.data.startswith("props:"))
async def cb_proposals(cb: CallbackQuery, state: FSMContext, store: BotStore, backend: FundBackend,
                       public_url: str | None = None, keys_mode: str | None = None) -> None:
    await state.clear()
    slug = cb.data.split(":", 1)[1]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    web = public_url if web_keys(keys_mode, public_url) and valid_slug(slug) else None
    try:
        text, markup = await proposals_view(slug, lang, backend, store.has_reminder(cb.message.chat.id, slug), web)
    except BackendError:
        log.exception("proposals failed")
        text, markup = t("error", lang), back_kb(lang, f"camp:{slug}")
    await show(cb, text, markup)


@router.callback_query(F.data.startswith("remon:") | F.data.startswith("remoff:"))
async def cb_remind(cb: CallbackQuery, store: BotStore, backend: FundBackend, public_url: str | None = None,
                    keys_mode: str | None = None) -> None:
    """Opt in or out of vote-deadline reminders for one campaign (bot/reminders.py)."""
    action, slug = cb.data.split(":", 1)
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    chat_id = cb.message.chat.id
    if not valid_slug(slug):
        await cb.answer()
        return
    if action == "remon":
        try:
            known = await backend.summary(slug) is not None  # never store a forged slug
        except BackendError:
            known = False
        if not known:
            await show(cb, t("not_found", lang), back_kb(lang, "camps"))
            return
        store.add_reminder(chat_id, slug)
        note = t("remind_on", lang)
    else:
        store.drop_reminder(chat_id, slug)
        note = t("remind_off", lang)
    try:
        text, markup = await proposals_view(slug, lang, backend, store.has_reminder(chat_id, slug),
                                            public_url if web_keys(keys_mode, public_url) else None)
    except BackendError:
        text, markup = "", back_kb(lang, f"camp:{slug}")
    await show(cb, note + ("\n\n" + text if text else ""), markup)


@router.message(Command("remind", "reminders"))
async def cmd_remind(message: Message, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    subs = [slug for _chat, slug in store.reminders(message.chat.id)]
    if not subs:
        await message.answer(t("remind_none", lang), reply_markup=kb([btn(t("btn_campaigns", lang), "camps")]))
        return
    titles = {}
    try:
        titles = {c.slug: title_of(c, lang) for c in await backend.campaigns()}
    except BackendError:
        pass
    lines = [t("remind_list", lang)] + [f"• {html.escape(titles.get(s, s))}" for s in subs]
    rows = [[btn(f"{t('btn_remind_off', lang)}: {titles.get(s, s)}"[:60], f"remoff:{s}")] for s in subs]
    rows.append([btn(t("btn_menu", lang), "menu")])
    await message.answer("\n".join(lines), reply_markup=kb(*rows))


@router.callback_query(F.data.startswith("vote:"))
async def cb_vote(cb: CallbackQuery, state: FSMContext, store: BotStore, backend: FundBackend,
                  public_url: str | None = None, keys_mode: str | None = None) -> None:
    _, pid, choice = (cb.data.split(":", 2) + ["", ""])[:3]
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    if choice not in ("yes", "no", "abstain") or not pid.isdigit() or len(pid) > 9:
        await cb.answer()
        return
    if web_keys(keys_mode, public_url):  # an old button: never ask for the key here, point to the page
        try:
            p = await backend.proposal(int(pid))
        except BackendError:
            p = None
        slug = (p or {}).get("proposal", {}).get("campaign_slug")
        if not valid_slug(slug):
            await show(cb, t("not_found", lang), back_kb(lang))
            return
        await show(cb, t("web_vote", lang), kb([url_btn(t("btn_vote_page", lang, pid=int(pid)),
                                                        page_url(public_url, slug, "vote", int(pid)))],
                                               [btn(t("btn_back", lang), f"props:{slug}")]))
        return
    await state.set_state(Flow.vote_key)
    await state.update_data(pid=int(pid), choice=choice)
    await show(cb, t("vote_ask_key", lang, pid=pid, choice=t("btn_" + choice, lang)), back_kb(lang, "menu"))


VOTE_ERRORS = {"voting_closed", "stale_level", "no_weight", "bad_key", "vote_keys_used_up", "proposal_not_found",
               "abstain_off"}


@router.message(Flow.vote_key, PLAIN_TEXT)
async def msg_vote_key(message: Message, state: FSMContext, store: BotStore, backend: FundBackend) -> None:
    lang = lang_of(store, message.chat.id)
    data = await state.get_data()
    await state.clear()  # the seed is never kept, not even in the dialog state
    seed = message.text.strip()
    try:
        await message.delete()  # do not leave the secret in the chat history
    except Exception:
        pass
    try:
        v = await backend.vote_request(data["pid"], data["choice"], seed, lang)
    except VoteRejected as e:
        key = f"vote_err_{e.reason}" if e.reason in VOTE_ERRORS else "vote_err_other"
        await message.bot.send_message(message.chat.id, t(key, lang), reply_markup=kb([btn(t("btn_menu", lang), "menu")]))
        return
    except BackendError:
        await message.bot.send_message(message.chat.id, t("error", lang))
        return
    await message.bot.send_photo(
        message.chat.id,
        BufferedInputFile(qr_png_bytes(v.uri), filename=f"ashyq-vote-P{v.proposal_id}.png"),
        caption=t("qr_caption", lang),
    )
    await message.bot.send_message(
        message.chat.id,
        t("vote_request", lang, pid=v.proposal_id, choice=t("btn_" + v.choice, lang),
          weight=zat_to_zec_str(v.weight_zat), uri=html.escape(v.uri), address=html.escape(v.address),
          amount=zat_to_zec_str(v.amount_zat), memo=html.escape(v.memo), code=html.escape(v.donor_code)),
        reply_markup=kb([btn(t("btn_menu", lang), "menu")]),
    )


# verify / about / forget ---------------------------------------------------

async def verify_view(slug: str, lang: str, backend: FundBackend) -> tuple[str, InlineKeyboardMarkup]:
    s = await backend.summary(slug)
    if s is None:
        return t("not_found", lang), back_kb(lang)
    title = html.escape(title_of(s.campaign, lang))
    if not s.viewing_key:
        return t("no_key", lang, title=title), back_kb(lang, f"camp:{slug}")
    text = t("verify", lang, title=title, key=html.escape(s.viewing_key))
    if getattr(s, "viewing_key_birthday", None):
        text += "\n\n" + t("birthday", lang, h=s.viewing_key_birthday)
    return text, back_kb(lang, f"camp:{slug}")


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


@router.message(Command("explain"))
async def cmd_explain(message: Message, command: CommandObject, store: BotStore, backend: FundBackend) -> None:
    """/explain <slug>: the campaign's audit in plain sentences; every number comes from core.audit."""
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    slug = (command.args or "").strip().lower()
    try:
        data = await backend.explain(slug, lang) if SLUG_RE.match(slug) else None
        if data is None:
            slugs = ", ".join(c.slug for c in await backend.campaigns())
            text = t("explain_usage", lang, slugs=html.escape(slugs))
        else:
            text = html.escape(data["text"] if data.get("source") == "llm" else "\n".join(data.get("sentences") or [data.get("text", "")]))
    except BackendError:
        text = t("error", lang)
    await message.answer(text, reply_markup=back_kb(lang))


@router.message(Command("follow"))
async def cmd_follow(message: Message, command: CommandObject, store: BotStore, backend: FundBackend) -> None:
    """/follow <campaign>: tell this chat about donations, spends, proposals and audit changes (bot/follow.py)."""
    from bot import follow

    chat = message.chat.id
    lang = lang_of(store, chat, message.from_user and message.from_user.language_code)
    slug = (command.args or "").strip().lower()
    try:
        camps = {c.slug: c for c in await backend.campaigns()}
        if not slug:
            mine = [s for _c, s in store.follows(chat)]
            head = t("fol_list", lang) + " " + html.escape(", ".join(mine)) + "\n" if mine else ""
            await message.answer(head + t("fol_usage", lang, slugs=html.escape(", ".join(camps))), reply_markup=back_kb(lang))
            return
        if slug not in camps:
            await message.answer(t("fol_unknown", lang, slugs=html.escape(", ".join(camps))), reply_markup=back_kb(lang))
            return
        if not store.is_following(chat, slug):
            if len(store.follows(chat)) >= MAX_FOLLOWS:
                await message.answer(t("fol_limit", lang, n=MAX_FOLLOWS))
                return
            if not await follow.baseline(store, backend, chat, slug):
                await message.answer(t("fol_baseline_fail", lang))
                return
            store.add_follow(chat, slug)
        store.set_lang(chat, lang)  # notifications are sent later, with no Telegram language at hand
        await message.answer(t("fol_on", lang, title=html.escape(title_of(camps[slug], lang))), reply_markup=back_kb(lang))
    except BackendError:
        await message.answer(t("error", lang))


@router.message(Command("unfollow"))
async def cmd_unfollow(message: Message, command: CommandObject, store: BotStore, backend: FundBackend) -> None:
    """/unfollow <campaign> stops one; /unfollow alone deletes every follow, code and delivery mark of the chat."""
    chat = message.chat.id
    lang = lang_of(store, chat, message.from_user and message.from_user.language_code)
    slug = (command.args or "").strip().lower()
    if not slug:
        n = store.unfollow_all(chat)
        await message.answer(t("fol_off_all", lang, n=n) if n else t("fol_none", lang))
        return
    if store.drop_follow(chat, slug):
        title = slug
        try:
            title = next((title_of(c, lang) for c in await backend.campaigns() if c.slug == slug), slug)
        except BackendError:
            pass
        await message.answer(t("fol_off", lang, title=html.escape(title)))
    else:
        await message.answer(t("fol_none", lang))


@router.message(Command("following"))
async def cmd_following(message: Message, store: BotStore) -> None:
    chat = message.chat.id
    lang = lang_of(store, chat, message.from_user and message.from_user.language_code)
    subs = [s for _c, s in store.follows(chat)]
    if not subs and not store.my_codes(chat):
        await message.answer(t("fol_none", lang))
        return
    lines = [t("fol_list", lang)] + [f"• {html.escape(s)}" for s in subs]
    lines.append(t("fol_codes", lang, n=len(store.my_codes(chat))))
    await message.answer("\n".join(lines), reply_markup=back_kb(lang))


@router.message(Command("mycode"))
async def cmd_mycode(message: Message, command: CommandObject, store: BotStore) -> None:
    """/mycode <code>: ping this chat when that donation is confirmed and when it counts in a decision or vote."""
    chat = message.chat.id
    lang = lang_of(store, chat, message.from_user and message.from_user.language_code)
    raw = (command.args or "").strip()
    if not raw:
        await message.answer(t("fol_mycode_usage", lang))
        return
    code = norm_code(raw)
    if code is None:
        await message.answer(t("fol_mycode_bad", lang))
        return
    if not store.add_my_code(chat, code):
        await message.answer(t("fol_limit", lang, n=MAX_CODES))
        return
    store.set_lang(chat, lang)
    await message.answer(t("fol_mycode_ok", lang, code=html.escape(code), n=len(store.my_codes(chat))))


@router.message(Command("ask"))
async def cmd_ask(message: Message, command: CommandObject, store: BotStore) -> None:
    """/ask <question>: the offline helper (core/ask.py): a stored, reviewed answer with its sources, or "I do not know"."""
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    q = (command.args or "").strip()
    if not q:
        await message.answer(t("ask_usage", lang), reply_markup=back_kb(lang))
        return
    res = ask_mod.ask(q, lang)  # the chat language wins: the answer is shown in the language the chat uses
    parts = [html.escape(res["answer"])]
    if res["answered"] and res.get("note"):  # the entry's own caution, shown as the web page shows it
        parts += ["", f"<i>{html.escape(res['note'])}</i>"]
    parts += ["", f"<b>{t('ask_sources', lang)}</b>:"] + [html.escape(f"- {x}") for x in res["sources"]]
    if res["answered"]:
        parts += ["", f"<i>{t('ask_note', lang, p=int(res['confidence'] * 100 + 0.5))}</i>"]
    if not res["answered"] and res.get("suggestions"):
        parts += ["", f"<b>{t('ask_similar', lang)}</b>:"] + [html.escape(f"- {x}") for x in res["suggestions"]]
    await message.answer("\n".join(parts), reply_markup=back_kb(lang), disable_web_page_preview=True)


@router.message(Command("about"))
async def cmd_about(message: Message, store: BotStore) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await message.answer(t("about", lang), reply_markup=back_kb(lang))


@router.callback_query(F.data == "about")
async def cb_about(cb: CallbackQuery, store: BotStore) -> None:
    lang = lang_of(store, cb.message.chat.id, cb.from_user.language_code)
    await show(cb, t("about", lang), back_kb(lang))


@router.message(Command("forget"))
async def cmd_forget(message: Message, state: FSMContext, store: BotStore, throttle: Throttle | None = None) -> None:
    # Language is read before it is deleted so the reply is still in it.
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    had_lang = store.get_lang(message.chat.id) is not None
    await state.clear()
    n = store.forget_chat(message.chat.id)
    if throttle is not None:
        throttle.forget(message.chat.id)
    if n == 0 and not had_lang:
        await message.answer(t("forget_none", lang))
    else:
        await message.answer(t("forget_done", lang, n=n))


# a bare code typed anywhere is treated as a lookup
@router.message(F.text.func(lambda s: norm_code(s) is not None))
async def msg_bare_code(message: Message, store: BotStore, backend: FundBackend, min_conf: int = 1) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await reply_status(message.chat.id, message.bot, norm_code(message.text), lang, backend, min_conf)


@router.edited_message()
async def edited_ignored(_message: Message) -> None:
    """Edits change nothing; this handler exists so edited messages reach the secret guard."""
    return None


@router.message()
async def msg_fallback(message: Message, store: BotStore) -> None:
    lang = lang_of(store, message.chat.id, message.from_user and message.from_user.language_code)
    await message.answer(t("fallback", lang) + "\n\n" + t("menu", lang), reply_markup=menu_kb(lang))
