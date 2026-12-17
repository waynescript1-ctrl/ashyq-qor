"""Kazakh / Russian / English completeness: python -m tools i18n

For the page (web/i18n.js) and the Telegram bot (bot/texts.py): every key exists in all three
languages, no value is empty, the {placeholders} and HTML tags match across languages, English
has no Cyrillic, and Kazakh is not a copy of the Russian text (except where it should be).
"""

from __future__ import annotations

import re
from pathlib import Path

from .report import Check, emit

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("kk", "ru", "en")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
TAG = re.compile(r"</?([a-z]+)\b")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
KK_LETTERS = re.compile(r"[әғқңөұүһіӘҒҚҢӨҰҮҺІ]")
# identical kk/ru values that are fine: names, units, codes, language names
# (Kazakh uses the same loan words: код, блок, транзакция, мин)
SAME_OK = {"locale", "lang_name", "net", "memo", "col_note", "kzt", "brand", "block", "col_code", "tx", "dur_m", "rep_file"}
REQUIRED_PAGE = ("quote_tr", "quote_src")  # the closing line from Abai in the page footer
_STR = r'"((?:[^"\\]|\\.)*)"'


def parse_web_i18n(text: str) -> dict[str, dict[str, str]]:
    """Read window.I18N = { kk: {...}, ru: {...}, en: {...} } without running JavaScript."""
    out: dict[str, dict[str, str]] = {}
    blocks = list(re.finditer(r"^\s{2}(kk|ru|en):\s*\{", text, re.M))
    for i, m in enumerate(blocks):
        body = text[m.end(): blocks[i + 1].start() if i + 1 < len(blocks) else len(text)]
        d = {}
        for km in re.finditer(rf"^\s{{4}}([A-Za-z_0-9]+):\s*{_STR}\s*,?\s*$", body, re.M):
            d[km.group(1)] = bytes(km.group(2), "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8") \
                if "\\u" in km.group(2) else km.group(2).replace('\\"', '"')
        out[m.group(1)] = d
    return out


def bot_texts() -> dict[str, dict[str, str]]:
    from bot import texts

    out: dict[str, dict[str, str]] = {lang: {} for lang in LANGS}
    for key, per_lang in texts.T.items():
        for lang, value in per_lang.items():
            out.setdefault(lang, {})[key] = value
    return out


def check_table(name: str, table: dict[str, dict[str, str]]) -> list[Check]:
    checks: list[Check] = []
    keys = set().union(*(table.get(lang, {}).keys() for lang in LANGS))
    # "<key>_1" is an optional singular form, used only by languages that have one (English)
    missing = [f"{lang}:{k}" for lang in LANGS for k in sorted(keys) if k not in table.get(lang, {})
               and not (k.endswith("_1") and k[:-2] in table.get(lang, {}))]
    checks.append(Check("FAIL" if missing else "PASS", f"{name}: every key in kk, ru, en",
                        ", ".join(missing[:10]) if missing else f"{len(keys)} keys x 3 languages"))
    empty = [f"{lang}:{k}" for lang in LANGS for k, v in table.get(lang, {}).items() if not str(v).strip()]
    checks.append(Check("FAIL" if empty else "PASS", f"{name}: no empty strings", ", ".join(empty[:10]) or "none"))
    ph, tags = [], []
    for k in sorted(keys):
        vals = {lang: table[lang][k] for lang in LANGS if k in table.get(lang, {})}
        if len({frozenset(PLACEHOLDER.findall(v)) for v in vals.values()}) > 1:
            ph.append(k)
        if len({tuple(sorted(TAG.findall(v))) for v in vals.values()}) > 1:
            tags.append(k)
    checks.append(Check("FAIL" if ph else "PASS", f"{name}: same {{placeholders}}", ", ".join(ph[:10]) or "all match"))
    checks.append(Check("FAIL" if tags else "PASS", f"{name}: same HTML tags", ", ".join(tags[:10]) or "all match"))
    cyr = [k for k, v in table.get("en", {}).items() if CYRILLIC.search(v) and k not in SAME_OK]
    checks.append(Check("WARN" if cyr else "PASS", f"{name}: English has no Cyrillic", ", ".join(cyr[:10]) or "none"))
    same = [k for k in keys if k not in SAME_OK and table.get("kk", {}).get(k) == table.get("ru", {}).get(k)
            and CYRILLIC.search(table.get("ru", {}).get(k, ""))]
    checks.append(Check("WARN" if same else "PASS", f"{name}: Kazakh is not the Russian text",
                        ", ".join(sorted(same)[:10]) or "none copied"))
    kk_vals = [v for v in table.get("kk", {}).values() if CYRILLIC.search(v)]
    share = sum(1 for v in kk_vals if KK_LETTERS.search(v)) / max(1, len(kk_vals))
    checks.append(Check("PASS" if share >= 0.5 else "WARN", f"{name}: Kazakh letters present",
                        f"{share:.0%} of Kazakh strings use ә ғ қ ң ө ұ ү һ і"))
    return checks


def run_checks() -> list[Check]:
    web = parse_web_i18n((ROOT / "web" / "i18n.js").read_text(encoding="utf-8"))
    quote = [f"{lang}:{k}" for lang in LANGS for k in REQUIRED_PAGE if not web.get(lang, {}).get(k, "").strip()]
    quote_check = Check("FAIL" if quote else "PASS", "page: closing quote translated in kk, ru, en",
                        ", ".join(quote) or "quote_tr, quote_src x 3 languages")
    return check_table("page", web) + [quote_check] + check_table("bot", bot_texts())


def main(argv: list[str] | None = None) -> int:
    return emit(run_checks(), title="kk / ru / en completeness")
