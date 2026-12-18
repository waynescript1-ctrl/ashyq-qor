"""PRIVACY.md describes what the code keeps: a new table or browser key must be documented."""

import re
from pathlib import Path

from bot.storage import WATCH_TTL, BotStore
from core.requests import REQUEST_RETENTION_DAYS
from core.store import Store

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")


def tables(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_three_languages_with_the_same_sections():
    for head in ("## Қазақша", "## Русский", "## English"):
        assert head in DOC
    assert DOC.count("/forget") >= 6 and DOC.count("`data/`") >= 6


def test_server_tables_are_the_documented_ones():
    # campaigns/proposals: published by the fund; ledger: chain rows; requests: payment requests;
    # meta: sync cursor and health. A new table means PRIVACY.md needs a new row.
    assert tables(Store(":memory:").conn) == {"campaigns", "ledger", "requests", "proposals", "meta"}


def test_bot_tables_and_retention_are_the_documented_ones():
    assert tables(BotStore(":memory:").db) == {"chat_lang", "watches", "reminders", "reminders_sent", "follows", "my_codes", "notif_sent",
                                          "notif_log", "bot_meta"}
    days = WATCH_TTL // 86400
    for s in (f"ең көбі {days} күн", f"не дольше {days} дней", f"at most {days} days"):
        assert s in DOC


def test_unpaid_request_retention_is_the_documented_one():
    d = REQUEST_RETENTION_DAYS
    for s in (f"Төленбеген төлем сұрауы {d} күннен кейін", f"Неоплаченный запрос на оплату удаляется сам через {d} дней",
              f"An unpaid payment request is deleted by itself after {d} days"):
        assert s in DOC
    for doc in ("docs/SECURITY_REVIEW.md", "docs/DATA.md"):
        assert f"{d} days" in (ROOT / doc).read_text(encoding="utf-8"), doc


def test_browser_keeps_only_language_and_theme():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    keys = set(re.findall(r"localStorage\.setItem\(\"([^\"]+)\"", js))
    assert keys == {"aq-lang", "aq-theme"} and "sessionStorage" not in js and "document.cookie" not in js
    assert DOC.count("`localStorage`") == 3


def test_access_log_is_off_as_the_doc_says():
    assert "access_log=False" in (ROOT / "api" / "__main__.py").read_text(encoding="utf-8")
