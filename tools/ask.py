"""python -m tools ask "question" [--lang kk|ru|en] [--json]    |    python -m tools ask --eval    |    python -m tools ask --export-train

The offline Zcash and fund helper (core/ask.py): retrieval over knowledge/qa.jsonl, no language
model. An answer always comes with its sources; a question with no close match is refused and
the helper says where to look. ``--eval`` measures it on knowledge/eval.jsonl (docs/ASK.md).
"""

from __future__ import annotations

import argparse
import json
import sys

from core import ask as ask_mod

LABELS = {"kk": ("Дереккөз", "Жақын сұрақтар"), "ru": ("Источники", "Похожие вопросы"), "en": ("Sources", "Similar questions")}


def render(res: dict) -> str:
    src, sim = LABELS[res["lang"]]
    lines = [res["answer"], "", f"{src}:"] + [f"  - {s}" for s in res["sources"]]
    if res.get("note"):
        lines += ["", res["note"]]
    if not res["answered"] and res.get("suggestions"):
        lines += ["", f"{sim}:"] + [f"  - {q}" for q in res["suggestions"]]
    return "\n".join(lines)


def print_eval(split_names: list[str]) -> None:
    rows = ask_mod.load_eval()
    print(f"{'split':<8}{'in-scope':>9}{'top-1':>8}{'top-3':>8}{'answered right':>16}{'refused OOS':>13}")
    for name in split_names + ["all"]:
        r = ask_mod.evaluate(rows, split=None if name == "all" else name)
        print(f"{name:<8}{r['in_scope']:>5} + {r['out_of_scope']:<2}{r['top1']:>8.1%}{r['top3']:>8.1%}"
              f"{r['answered_correctly']:>16.1%}{r['refusal']:>13.1%}")
    print(f"\nthreshold {ask_mod.THRESHOLD}; refused out-of-scope = share of the out-of-scope questions the helper declined;"
          " answered right = top-1 is the expected entry AND the helper chose to answer.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools ask", description=__doc__.split("\n\n")[0])
    ap.add_argument("question", nargs="*", help="the question (quote it)")
    ap.add_argument("--lang", choices=ask_mod.LANGS, help="answer language (default: detected from the question)")
    ap.add_argument("--json", action="store_true", help="print the full result (top-3 with scores) as JSON")
    ap.add_argument("--export-train", metavar="FILE", nargs="?", const=str(ask_mod.TRAIN_FILE),
                    help="write knowledge/train_chat.jsonl (system / user / assistant) without the evaluation questions")
    ap.add_argument("--eval", action="store_true", help="measure top-1 / top-3 / refusal accuracy on knowledge/eval.jsonl")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.export_train:
        n = ask_mod.export_train(a.export_train)
        print(f"{n} chat examples -> {a.export_train} (evaluation questions left out)")
        return 0
    if a.eval:
        names = []
        for r in ask_mod.load_eval():
            if r["split"] not in names:
                names.append(r["split"])
        print_eval(names)
        return 0
    q = " ".join(a.question).strip()
    if not q:
        ap.print_usage(sys.stderr)
        return 2
    res = ask_mod.ask(q, a.lang)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(render(res))
        print(f"\n[confidence {res['confidence']:.2f}, threshold {ask_mod.THRESHOLD}; "
              f"{'answered' if res['answered'] else 'not answered'}; no language model]", file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
