"""A campaign's audit in 4-6 plain sentences (kk / ru / en), offline.

The model never computes or decides anything. Every number and every verdict
comes from the verified audit (:func:`core.audit.audit` plus the
:func:`core.audit.compare_with_api` lines); :func:`explain` only fills fixed
sentence templates with them. That template text is always available and is
the default.

Optionally (:func:`rephrase`) a small local model may reword the template
text. Its output is used only if it passes :func:`number_guard`: every number
of the template text appears in it verbatim and it has no number of its own.
Otherwise the template text is kept and the reason is returned with it.

    python -m tools explain auyl-mektep --lang ru          # template, demo chain
    python -m tools explain auyl-mektep --lang kk --llm    # reworded by a local model, if one is set up
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable

from .audit import Audit
from .governance import FINALITY_DEPTH
from .models import ZAT_PER_ZEC

LANGS = ("kk", "ru", "en")
VERIFY_CMD = "python -m core.audit verify --ufvk KEY --birthday H --api URL"
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
MAX_ITEMS = 3  # spends / proposals named in one sentence; the rest are counted

T: dict[str, dict[str, str]] = {
    "raised": {
        "en": "{title}: {raised} ZEC raised, donations: {n}, counted up to block {height}{votes}.",
        "ru": "«{title}»: собрано {raised} ZEC, пожертвований: {n}, учтены блоки до {height}{votes}.",
        "kk": "«{title}»: {raised} ZEC жиналды, қайырмалдық саны: {n}, {height} блокқа дейін есептелді{votes}.",
    },
    "votes_in": {
        "en": " ({v} ZEC of it came with votes)",
        "ru": " (из них {v} ZEC пришли вместе с голосами)",
        "kk": " (оның {v} ZEC дауыстармен келді)",
    },
    "spent": {"en": "Spent {spent} ZEC: {items}.", "ru": "Потрачено {spent} ZEC: {items}.",
              "kk": "{spent} ZEC жұмсалды: {items}."},
    "spend": {
        "en": "{amt} ZEC for P{pid} «{ptitle}», receipt: {note}",
        "ru": "{amt} ZEC по P{pid} «{ptitle}», чек: {note}",
        "kk": "P{pid} «{ptitle}» бойынша {amt} ZEC, түбіртек: {note}",
    },
    "spend_flagged": {
        "en": "{amt} ZEC for P{pid} is flagged ({flag}) and not counted",
        "ru": "{amt} ZEC по P{pid} помечены ({flag}) и не засчитаны",
        "kk": "P{pid} бойынша {amt} ZEC белгіленді ({flag}), есептелмеді",
    },
    "spend_plain": {
        "en": "{amt} ZEC, receipt: {note}",
        "ru": "{amt} ZEC, чек: {note}",
        "kk": "{amt} ZEC, түбіртек: {note}",
    },
    "spend_fees": {
        "en": "{amt} ZEC network fees for pinning proposal texts on chain",
        "ru": "{amt} ZEC — комиссия сети за закрепление текстов предложений",
        "kk": "{amt} ZEC — ұсыныс мәтіндерін желіде бекіту комиссиясы",
    },
    "more": {"en": "and more: {k}", "ru": "и ещё: {k}", "kk": "тағы: {k}"},
    "no_spend": {"en": "Nothing has been spent yet.", "ru": "Пока ничего не потрачено.",
                 "kk": "Әзірге ештеңе жұмсалған жоқ."},
    "votes": {"en": "Votes: {items}.", "ru": "Голосования: {items}.", "kk": "Дауыс беру: {items}."},
    "vote": {
        "en": "P{pid} {status} (yes {y} ZEC, voters: {yv}; no {no} ZEC, voters: {nv}), {final}",
        "ru": "P{pid} — {status} (за {y} ZEC, голосов: {yv}; против {no} ZEC, голосов: {nv}), {final}",
        "kk": "P{pid} — {status} (иә {y} ZEC, дауыс: {yv}; жоқ {no} ZEC, дауыс: {nv}), {final}",
    },
    "final": {"en": "the result is final", "ru": "итог окончательный", "kk": "нәтиже түпкілікті"},
    "final_in": {"en": "final after {k} more blocks", "ru": "итог станет окончательным через блоков: {k}",
                 "kk": "нәтиже {k} блоктан кейін түпкілікті болады"},
    "open_left": {"en": "voting is open, blocks left: {k}", "ru": "голосование идёт, осталось блоков: {k}",
                  "kk": "дауыс беру жүріп жатыр, {k} блок қалды"},
    "no_votes": {"en": "There are no spend proposals yet.", "ru": "Предложений на трату пока нет.",
                 "kk": "Жұмсау ұсыныстары әзірге жоқ."},
    "ok": {
        "en": "The balance of {bal} ZEC is recounted from the rows the watch-only wallet sees: {p} of {t} checks pass.",
        "ru": "Остаток {bal} ZEC пересчитан по строкам, которые видит кошелёк только для просмотра: пройдено проверок {p} из {t}.",
        "kk": "{bal} ZEC қалдық тек қарауға арналған әмиян көретін жолдардан қайта есептелді: {t} тексерудің {p} өтті.",
    },
    "fail": {
        "en": "Warning: {f} of {t} checks failed ({names}); do not rely on the balance of {bal} ZEC until this is fixed.",
        "ru": "Внимание: не пройдено проверок {f} из {t} ({names}); остатку {bal} ZEC пока верить нельзя.",
        "kk": "Назар аударыңыз: {t} тексерудің {f} өтпеді ({names}); {bal} ZEC қалдығына әзірге сенуге болмайды.",
    },
    "how": {
        "en": "Check it yourself: import the published viewing key into a watch-only wallet and run {cmd}.",
        "ru": "Проверьте сами: добавьте опубликованный ключ просмотра в кошелёк только для просмотра и запустите {cmd}.",
        "kk": "Өзіңіз тексеріңіз: жарияланған қарау кілтін тек қарауға арналған әмиянға қосып, {cmd} іске қосыңыз.",
    },
}
STATUS = {
    "approved": {"en": "approved", "ru": "одобрено", "kk": "мақұлданды"},
    "rejected": {"en": "rejected", "ru": "отклонено", "kk": "қабылданбады"},
    "no_quorum": {"en": "no quorum", "ru": "нет кворума", "kk": "кворум жоқ"},
    "not_anchored": {"en": "text not pinned on chain", "ru": "текст не закреплён в сети",
                     "kk": "мәтін желіде бекітілмеген"},
    "open": {"en": "open", "ru": "открыто", "kk": "ашық"},
}


def zec(zat: int, lang: str = "en") -> str:
    """1.30000000 -> "1.3" (en) / "1,3" (kk, ru); no thousands separators."""
    whole, frac = divmod(int(zat), ZAT_PER_ZEC)
    s = str(whole) + (("." + f"{frac:08d}".rstrip("0")) if frac else "")
    return s.replace(".", ",") if lang in ("kk", "ru") else s


def _t(key: str, lang: str, **kw: Any) -> str:
    return T[key][lang].format(**kw)


def _short(s: str, n: int = 80) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _list(items: list[str], lang: str) -> str:
    shown = items[:MAX_ITEMS]
    if len(items) > MAX_ITEMS:
        shown.append(_t("more", lang, k=len(items) - MAX_ITEMS))
    return "; ".join(shown)


def relevant_checks(a: Audit, slug: str, extra: Iterable[tuple[str, bool, str]] = ()) -> list[tuple[str, bool, str]]:
    """Fund-wide invariants, this campaign's lines and its proposals' lines (audit + app comparison)."""
    pids = {f"P{pid}" for pid, t in a.tallies.items() if t["proposal"]["campaign_slug"] == slug}
    out = []
    for name, ok, detail in list(a.checks) + list(extra):
        head = re.split(r"[: ]", name, maxsplit=1)[0]
        if re.fullmatch(r"P\d+", head):
            keep = head in pids
        else:
            keep = head == slug or head not in a.slugs  # other campaigns' lines are not about this one
        if keep:
            out.append((name, ok, detail))
    return out


def facts(a: Audit, slug: str, extra: Iterable[tuple[str, bool, str]] = ()) -> dict[str, Any]:
    """Everything the sentences say, read from the audit's rows, totals, tallies and checks."""
    c = a.campaigns[slug]
    props = [t for _, t in sorted(a.tallies.items()) if t["proposal"]["campaign_slug"] == slug]
    by_txid = {s["txid"]: (t["proposal"], s) for t in props for s in t["spends"]}
    spends, fees = [], 0
    for r in a.rows:  # mined outgoing rows of this campaign, in chain order
        if r.campaign_slug != slug or r.direction != "out" or r.block_height is None or r.confirmations <= 0:
            continue
        if r.kind == "anchor":
            fees += r.amount_zat  # pinning a proposal's text on chain
            continue
        p, s = by_txid.get(r.txid, (None, {}))
        spends.append({"amount_zat": r.amount_zat, "note": r.note, "proposal": p, "flag": s.get("flag")})
    checks = relevant_checks(a, slug, extra)
    return {"slug": slug, "as_of": a.as_of, "raised_zat": c.raised_zat, "donations": c.donations,
            "votes_zat": c.votes_zat, "spent_zat": c.spent_zat, "balance_zat": c.balance_zat,
            "proposals": props, "spends": spends, "fees_zat": fees,
            "checks_total": len(checks), "checks_failed": [n for n, ok, _ in checks if not ok]}


def explain(a: Audit, slug: str, lang: str = "kk", *, title: str | None = None,
            extra_checks: Iterable[tuple[str, bool, str]] = (), verify_cmd: str = VERIFY_CMD) -> list[str]:
    """4-6 short sentences about one campaign, built only from the audit's numbers and verdicts."""
    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    if slug not in a.campaigns:
        raise KeyError(slug)
    f = facts(a, slug, extra_checks)
    z = lambda v: zec(v, lang)  # noqa: E731
    votes = _t("votes_in", lang, v=z(f["votes_zat"])) if f["votes_zat"] else ""
    out = [_t("raised", lang, title=title or slug, raised=z(f["raised_zat"]), n=f["donations"],
              height=f["as_of"], votes=votes)]

    items = []
    for s in f["spends"]:
        p = s.get("proposal")
        if p is None:
            items.append(_t("spend_plain", lang, amt=z(s["amount_zat"]), note=_short(s["note"] or "—")))
        elif s.get("flag"):
            items.append(_t("spend_flagged", lang, amt=z(s["amount_zat"]), pid=p["id"], flag=s["flag"]))
        else:
            ptitle = _short(p.get(f"title_{lang}") or p.get("title_en") or "", 60)
            items.append(_t("spend", lang, amt=z(s["amount_zat"]), pid=p["id"], ptitle=ptitle,
                            note=_short(s["note"] or "—")))
    if f["fees_zat"] > 0:
        items.append(_t("spend_fees", lang, amt=z(f["fees_zat"])))
    out.append(_t("spent", lang, spent=z(f["spent_zat"]), items=_list(items, lang)) if f["spent_zat"] or items
               else _t("no_spend", lang))

    votes_items = []
    for t in f["proposals"]:
        p = t["proposal"]
        if t["status"] == "open":
            final = _t("open_left", lang, k=t["blocks_left"])
        elif t["finalized"]:
            final = _t("final", lang)
        else:
            final = _t("final_in", lang, k=max(1, p["deadline_height"] + FINALITY_DEPTH - a.as_of))
        votes_items.append(_t("vote", lang, pid=p["id"], status=STATUS.get(t["status"], {}).get(lang, t["status"]),
                              y=z(t["yes_zat"]), yv=t["yes_voters"], no=z(t["no_zat"]), nv=t["no_voters"],
                              final=final))
    out.append(_t("votes", lang, items=_list(votes_items, lang)) if votes_items else _t("no_votes", lang))

    total, failed = f["checks_total"], f["checks_failed"]
    if failed:
        names = ", ".join(failed[:MAX_ITEMS]) + (", …" if len(failed) > MAX_ITEMS else "")
        out.append(_t("fail", lang, f=len(failed), t=total, names=names, bal=z(f["balance_zat"])))
    else:
        out.append(_t("ok", lang, p=total, t=total, bal=z(f["balance_zat"])))
    out.append(_t("how", lang, cmd=verify_cmd))
    return out


# --- optional rewording by a small local model ----------------------------------


def numbers(text: str) -> set[str]:
    return set(NUMBER.findall(text))


def number_guard(template: str, rewritten: str) -> tuple[bool, list[str], list[str]]:
    """(ok, missing, invented): every template number kept verbatim, no new number added."""
    a, b = numbers(template), numbers(rewritten)
    missing, invented = sorted(a - b), sorted(b - a)
    return (not missing and not invented and bool(rewritten.strip())), missing, invented


PROMPT = {
    "en": "Rewrite this text in simpler English for a non-technical donor. Keep every number exactly as written "
          "(same digits, same decimal comma or point). Do not add any number, fact or opinion. Text:\n\n{text}",
    "ru": "Перескажи этот текст проще, для донора без технических знаний, на русском. Каждое число оставь точно "
          "как написано (те же цифры, та же запятая). Не добавляй чисел, фактов и оценок. Текст:\n\n{text}",
    "kk": "Осы мәтінді техникадан алыс донорға түсінікті етіп, қазақ тілінде қарапайым айтып бер. Әр санды дәл "
          "солай қалдыр (сол цифрлар, сол үтір). Жаңа сан, дерек немесе баға қоспа. Мәтін:\n\n{text}",
}

Runtime = Callable[[str], str]


def find_runtime(env: dict[str, str] | None = None) -> tuple[Runtime | None, str]:
    """A local model, or (None, why not). Nothing is downloaded.

    * ``EXPLAIN_LLM_URL``: a local llama.cpp ``llama-server`` (OpenAI-style ``/v1/chat/completions``);
    * else ``EXPLAIN_LLM_MODEL`` (default ``models/explain.gguf``) through the ``llama_cpp`` package, CPU only.
    """
    env = dict(os.environ) if env is None else env
    url = env.get("EXPLAIN_LLM_URL", "").strip().rstrip("/")
    if url:
        def call(prompt: str) -> str:
            body = json.dumps({"messages": [{"role": "user", "content": prompt}], "temperature": 0,
                               "max_tokens": 400}).encode()
            req = urllib.request.Request(url + "/v1/chat/completions", data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=float(env.get("EXPLAIN_LLM_TIMEOUT", "60"))) as r:  # noqa: S310
                return json.loads(r.read())["choices"][0]["message"]["content"]
        return call, f"llama-server at {url}"
    model = Path(env.get("EXPLAIN_LLM_MODEL") or Path(__file__).resolve().parent.parent / "models" / "explain.gguf")
    if not model.is_file():
        return None, (f"no local model: set EXPLAIN_LLM_URL to a running llama-server, or put a small GGUF "
                      f"instruct model at {model} (EXPLAIN_LLM_MODEL)")
    try:
        from llama_cpp import Llama  # type: ignore[import-not-found]
    except ImportError:
        return None, f"{model.name} found, but the llama_cpp package is not installed"
    llm: list[Any] = []

    def call_local(prompt: str) -> str:
        if not llm:
            llm.append(Llama(model_path=str(model), n_ctx=2048, n_gpu_layers=0, verbose=False))
        r = llm[0].create_chat_completion(messages=[{"role": "user", "content": prompt}], temperature=0,
                                          max_tokens=400)
        return r["choices"][0]["message"]["content"]
    return call_local, f"llama_cpp with {model.name} (CPU)"


def _strip_think(s: str) -> str:
    return re.sub(r"<think>.*?</think>", "", s, flags=re.S).strip()


def rephrase(template: str, lang: str, runtime: Runtime | None = None, *, why_none: str = "") -> dict[str, Any]:
    """{"text", "source": "llm"|"template", "note"}: the model's wording only if the number guard passes."""
    if runtime is None:
        return {"text": template, "source": "template", "note": why_none or "no local model runtime"}
    try:
        out = _strip_think(runtime(PROMPT[lang].format(text=template)))
    except Exception as e:  # a model failure never breaks the explainer
        return {"text": template, "source": "template", "note": f"model failed ({type(e).__name__}): template text"}
    ok, missing, invented = number_guard(template, out)
    if not ok:
        why = []
        if missing:
            why.append("lost " + ", ".join(missing))
        if invented:
            why.append("invented " + ", ".join(invented))
        return {"text": template, "source": "template",
                "note": "model output rejected by the number guard (" + ("; ".join(why) or "empty") + "): template text"}
    return {"text": out, "source": "llm", "note": "reworded by a local model; every number checked against the audit"}
