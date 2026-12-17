"""python -m tools explain <slug> [--lang kk|ru|en] [--llm] [--from-export FILE]

A campaign's audit in plain words, offline. The numbers and verdicts come from
core.audit (the same recomputation as ``verify``); the text is a fixed template.
``--llm`` (or EXPLAIN_LLM=1) lets a local model reword it, and the result is used
only if every number survives unchanged (core/explain.py).
"""

from __future__ import annotations

import argparse
import os
import sys

from core import audit as audit_mod
from core import explain as ex


def build(slug: str, lang: str, from_export: str | None = None) -> tuple[list[str], str]:
    """(sentences, source label) for one campaign of the demo chain or an export file."""
    if from_export:
        chain = audit_mod.load_export(from_export)
        slugs = list(chain.doc["slugs"])
        props = [audit_mod.load_proposal(p) for p in chain.doc["proposals"]]
        app = chain.doc.get("app")
        cmd = f"python -m core.audit verify --from-export {from_export}"
    else:
        from core.chain_mock import DEMO_CAMPAIGNS, MockChain

        chain = MockChain()
        slugs, props, app = [c.slug for c in DEMO_CAMPAIGNS], list(chain.proposals), None
        cmd = "python -m core.audit verify --mock"
    if slug not in slugs:
        raise KeyError(slug)
    a = audit_mod.audit(chain.list_transactions(), slugs, props, int(chain.tip_height()))
    if from_export:
        extra = audit_mod.compare_with_api(a, app["campaigns"], app["proposals"]) if app else []
        c = ((app or {}).get("campaigns", {}).get(slug) or {}).get("campaign") or {}
    else:
        summaries, api_props = audit_mod.inprocess_snapshot(slugs)
        extra = audit_mod.compare_with_api(a, summaries, api_props)
        c = summaries[slug]["campaign"]
    title = c.get(f"title_{lang}") or c.get("title_en") or slug
    return ex.explain(a, slug, lang, title=title, extra_checks=extra, verify_cmd=cmd), \
        ("demo (MockChain), DEMO DATA" if not from_export else chain.doc["network"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools explain", description=__doc__.split("\n\n")[0])
    ap.add_argument("slug")
    ap.add_argument("--lang", choices=ex.LANGS, default="kk")
    ap.add_argument("--llm", action="store_true", help="reword with a local model (EXPLAIN_LLM_URL or EXPLAIN_LLM_MODEL)")
    ap.add_argument("--from-export", metavar="FILE", help="an export file (python -m core.audit export) instead of the demo chain")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sentences, source = build(a.slug, a.lang, a.from_export)
    except KeyError:
        print(f"no campaign {a.slug!r}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"FAIL: cannot read the chain: {e}", file=sys.stderr)
        return 2
    text = " ".join(sentences)
    if a.llm or os.environ.get("EXPLAIN_LLM") == "1":
        runtime, why = ex.find_runtime()
        if runtime is None:
            print(f"--llm: {why}. Using the template text.", file=sys.stderr)
        res = ex.rephrase(text, a.lang, runtime, why_none=why)
        if runtime is not None:
            print(f"--llm: {why}: {res['note']}", file=sys.stderr)
        text = res["text"]
        print(text)
    else:
        print("\n".join(sentences))
    print(f"\n[{source}; numbers from core.audit, not from a model]", file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
