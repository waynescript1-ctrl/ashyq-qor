"""Offline evaluation of the retry (docs/AI_HELPER.md, "Retry after a refusal"): a fake model that rewords the
template but drops each number with probability ``drop`` and swaps it with another number of the text with
probability ``swap``, each call independently, from a fixed seed. Before: one call, the template if the guard
refuses it. After: one retry. The table in docs/AI_HELPER.md is this file's output and is checked against it.

Run ``python tests/test_guard_retry_eval.py`` to print the table. No network, nothing paid."""

import functools
import random
from unittest import mock
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from api.backend import Backend as AppBackend  # noqa: E402
from api.backend import Settings  # noqa: E402
from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402

RATES = ((0.01, 0.0), (0.02, 0.01), (0.05, 0.02))  # (drop, swap) per number, per call
TRIALS = 100
SEED = 20261219
NUM = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")


@functools.lru_cache(maxsize=1)
def templates() -> tuple[tuple[str, str], ...]:
    """(lang, text): every demo campaign report and the live brief's shape, kk / ru / en."""
    from test_guard_retry import TALLY

    be = AppBackend(Settings(db_path=":memory:"))
    be.sync()
    out = []
    for lang in ("kk", "ru", "en"):
        out += [(lang, " ".join(be.explain(s, lang)["sentences"])) for s in sorted(be.store.campaign_slugs())]
        out.append((lang, " ".join(pr.brief_parts(TALLY, 5_000_000, lang)["sentences"])))
    return tuple(out)


def fake_answer(text: str, rng: random.Random, drop: float, swap: float) -> str:
    """The text with some numbers dropped or swapped; the rest kept as is (a faithful rewording otherwise)."""
    spans = [(m.start(), m.end(), m.group(0)) for m in NUM.finditer(text)]
    vals = [s[2] for s in spans]
    for i in range(len(vals)):
        u = rng.random()
        if u < drop:
            vals[i] = ""
        elif u < drop + swap and len(vals) > 1:
            j = rng.choice([k for k in range(len(vals)) if k != i])
            vals[i], vals[j] = vals[j], vals[i]
    out, at = [], 0
    for (a, b, _), v in zip(spans, vals):
        out += [text[at:a], v]
        at = b
    return "In short: " + "".join(out) + text[at:]


def trials(drop: float, swap: float, n: int = TRIALS):
    """(lang, template, first answer, second answer) for every template and trial, from a fixed seed."""
    rng = random.Random(f"{SEED}:{drop}:{swap}")
    for lang, text in templates():
        for _ in range(n):
            yield lang, text, fake_answer(text, rng, drop, swap), fake_answer(text, rng, drop, swap)


def run(drop: float, swap: float, n: int = TRIALS) -> dict[str, dict[str, float]]:
    """Before and after on the same answers: before keeps the first answer if the guard passes it; after also
    asks once more when it does not (as core/inference.py rephrase_result does) and keeps the second if it passes."""
    k = {"before": [0, 0, 0], "after": [0, 0, 0]}  # model text, wrong text let through, calls
    total = 0
    for lang, text, a1, a2 in trials(drop, swap, n):
        total += 1
        clean = "In short: " + text
        ok1 = inf.guard(text, a1, lang)[0]
        k["before"][0] += ok1
        k["before"][1] += ok1 and a1 != clean
        k["before"][2] += 1
        got = a1 if ok1 else (a2 if inf.guard(text, a2, lang)[0] else None)
        k["after"][0] += got is not None
        k["after"][1] += got is not None and got != clean
        k["after"][2] += 1 if ok1 else 2
    return {w: {"model": v[0] / total, "wrong": v[1] / total, "calls": v[2] / total, "n": total} for w, v in k.items()}


def table() -> list[str]:
    rows = ["| Drop / swap per number, per call | Model text: before (1 call) | after (1 retry) "
            "| Calls per report: before | after | Changed fact let through: before | after |",
            "|---|---|---|---|---|---|---|"]
    for drop, swap in RATES:
        r = run(drop, swap)
        b, a = r["before"], r["after"]
        rows.append(f"| {drop:.0%} / {swap:.0%} | {b['model']:.1%} | {a['model']:.1%} | {b['calls']:.2f} "
                    f"| {a['calls']:.2f} | {b['wrong']:.1%} | {a['wrong']:.1%} |")
    return rows


def test_rephrase_result_does_what_the_evaluation_assumes():
    """The shortcut above (guard on two answers) is what rephrase_result does with the same two answers."""
    for lang, text, a1, a2 in list(trials(0.05, 0.02, 3)):
        ok1, ok2 = inf.guard(text, a1, lang)[0], inf.guard(text, a2, lang)[0]
        it = iter((a1, a2))
        b = inf.Backend("fake", lambda p: (next(it), None), "fake", remote=True)
        with mock.patch.object(inf, "record"):
            r = inf.rephrase_result(text, lang, b, usage_file=Path("unused.json"))
        want = ("model", a1) if ok1 else ("model_retry", a2) if ok2 else ("template", text)
        assert (r["source"], r["text"]) == want and len(r["attempts"]) == (1 if ok1 else 2)


def test_the_doc_table_is_this_evaluation():
    doc = (ROOT / "docs" / "AI_HELPER.md").read_text(encoding="utf-8")
    rows = table()
    for row in rows:
        assert row in doc, row


def test_fake_model_without_errors_always_passes_in_one_call():
    r = run(0.0, 0.0, 2)["after"]
    assert (r["model"], r["wrong"], r["calls"]) == (1.0, 0.0, 1.0)


if __name__ == "__main__":
    print(f"{len(templates())} templates x {TRIALS} trials, seed {SEED}")
    print("\n".join(table()))
