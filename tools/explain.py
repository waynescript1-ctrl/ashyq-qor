"""python -m tools explain <slug> [--lang kk|ru|en] [--llm | --backend none|local|http|overpay] [--from-export FILE]
python -m tools explain --cost [--month YYYY-MM] [--from-export FILE] [--from-overpay]

A campaign's audit in plain words, offline. The numbers and verdicts come from
core.audit (the same recomputation as ``verify``); the text is a fixed template.
``--backend`` (or INFERENCE_BACKEND) lets a model reword it: ``local`` (``--llm``,
EXPLAIN_LLM=1), ``http`` (an OpenAI-compatible endpoint) or ``overpay``
(Overpay's AI Inference orders, docs/AI_HELPER.md). The result is used
only if every number, txid, donor code and verdict survives unchanged
(core/inference.py). ``--cost`` shows the helper's model calls of a month, their
estimated cost and its share of the fund's balance, for a donor vote on paying it.
"""

from __future__ import annotations

import argparse
import os
import sys

from core import audit as audit_mod
from core import explain as ex
from core import inference as inf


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


def fund_balance_zat(from_export: str | None = None) -> tuple[int, str]:
    """The fund's balance (all campaigns), recomputed from the chain rows as in ``verify``."""
    if from_export:
        chain = audit_mod.load_export(from_export)
        slugs = list(chain.doc["slugs"])
        props = [audit_mod.load_proposal(p) for p in chain.doc["proposals"]]
        source = chain.doc["network"]
    else:
        from core.chain_mock import DEMO_CAMPAIGNS, MockChain

        chain = MockChain()
        slugs, props, source = [c.slug for c in DEMO_CAMPAIGNS], list(chain.proposals), "demo (MockChain), DEMO DATA"
    a = audit_mod.audit(chain.list_transactions(), slugs, props, int(chain.tip_height()))
    return sum(c.balance_zat for c in a.campaigns.values()), source


def _price(env: dict[str, str], name: str) -> float | None:
    try:
        v = float(env.get(name, ""))
    except ValueError:
        return None
    return v if v > 0 or (v == 0 and name == "INFERENCE_ZEC_PER_1K_TOKENS") else None


def fmt_cents(v: object) -> str:
    """US cents as Overpay reports them: up to 4 decimals, no trailing zeros (0.4761, 5)."""
    c = inf.cents(v) or 0.0
    return f"{c:.4f}".rstrip("0").rstrip(".")


def overpay_lines(month: str, counted_cents: float) -> list[str]:
    """The account's own statement (read-only GETs) next to the local counter."""
    try:
        s = inf.overpay_statement(month=month)
    except Exception as e:  # noqa: BLE001 - no message text: it could echo a header
        return [f"overpay account: not read ({type(e).__name__})"]
    bal = f", core credits left {fmt_cents(s['core_balance_cents'])}" if s["core_balance_cents"] is not None else ""
    lines = [f"overpay account, {month}: {s['orders']} orders, US cents authorized {fmt_cents(s['authorized_cents'])}, "
             f"captured {fmt_cents(s['captured_cents'])} (= ${s['captured_cents'] / 100:.6f}), released "
             f"{fmt_cents(s['released_cents'])}{bal}"]
    if abs(s["captured_cents"] - counted_cents) >= 0.0001:
        lines.append(f"  the local counter says {fmt_cents(counted_cents)}: the account is what counts (calls made before "
                     "the fractional-cents fix were counted as 0)")
    return lines


def cost(month: str | None, from_export: str | None, from_overpay: bool = False) -> int:
    env = dict(os.environ)
    month = month or inf.month_now()
    path = inf.data_dir(env) / inf.USAGE_FILE
    balance, source = fund_balance_zat(from_export)
    r = inf.cost_report(inf.load_usage(path), month, zec_per_1k_tokens=_price(env, "INFERENCE_ZEC_PER_1K_TOKENS"),
                        fund_balance_zat=balance, usd_per_zec=_price(env, "INFERENCE_USD_PER_ZEC"))
    print(f"AI helper inference, {month} (counter: {path.name} in the data folder; only counts, never text)")
    if not r["backends"]:
        print("  no model calls this month")
    for name, m in sorted(r["backends"].items()):
        est = f", {m['estimated_tokens']} of them estimated" if m.get("estimated_tokens") else ""
        charged = (f", US cents authorized {fmt_cents(m.get('authorized_cents'))}, "
                   f"charged {fmt_cents(m.get('charged_cents'))}"
                   if m.get("authorized_cents") or m.get("charged_cents") else "")
        print(f"  {name}: {m['calls']} calls (accepted {m.get('accepted', 0)}, rejected by the guard "
              f"{m.get('rejected', 0)}, failed {m.get('failed', 0)}), {m['tokens']} tokens{est}{charged}")
    if from_overpay:
        for line in overpay_lines(month, r["charged_cents"]):
            print(line)
    print(f"fund balance: {ex.zec(balance)} ZEC [{source}]")
    if r["cost_zat"] is None:
        print("cost: unknown, set INFERENCE_USD_PER_ZEC (for charges a provider reports, e.g. Overpay) "
              "and INFERENCE_ZEC_PER_1K_TOKENS (for the http backend); local and none are free")
    else:
        share = f"{r['share_of_fund'] * 100:.2f}% of the fund's balance" if r["share_of_fund"] is not None else "fund is empty"
        print(f"cost: {ex.zec(r['cost_zat'])} ZEC for {r['paid_calls']} paid calls, {r['paid_tokens']} tokens = {share}")
    try:
        d = inf.load_draft()["draft"]
        state = "ready" if inf.draft_ready(d) else "recipient is still a PLACEHOLDER"
        print(f"draft proposal P{d['id']} \"{d['title_en']}\": {ex.zec(d['amount_zat'])} ZEC ({state}); "
              "donors decide by vote; the approved amount loads Overpay credits in ZEC (docs/AI_HELPER.md)")
    except (OSError, ValueError, KeyError):
        print("draft proposal: knowledge/inference_proposal.json is missing or unreadable")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools explain", description=__doc__.split("\n\n")[0])
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--lang", choices=ex.LANGS, default="kk")
    ap.add_argument("--llm", action="store_true", help="reword with a local model (EXPLAIN_LLM_URL or EXPLAIN_LLM_MODEL)")
    ap.add_argument("--backend", choices=inf.BACKENDS, help="who rewords the text (default: INFERENCE_BACKEND or none)")
    ap.add_argument("--from-export", metavar="FILE", help="an export file (python -m core.audit export) instead of the demo chain")
    ap.add_argument("--cost", action="store_true", help="the helper's model calls, cost and share of the fund this month")
    ap.add_argument("--month", metavar="YYYY-MM", help="with --cost: another month")
    ap.add_argument("--from-overpay", action="store_true",
                    help="with --cost: also read the Overpay account's orders and credits (GET only, OVERPAY_API_KEY)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.cost:
        try:
            return cost(a.month, a.from_export, a.from_overpay)
        except (OSError, ValueError) as e:
            print(f"FAIL: cannot read the chain: {e}", file=sys.stderr)
            return 2
    if not a.slug:
        ap.error("a campaign slug is required (or --cost)")
    try:
        sentences, source = build(a.slug, a.lang, a.from_export)
    except KeyError:
        print(f"no campaign {a.slug!r}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"FAIL: cannot read the chain: {e}", file=sys.stderr)
        return 2
    text = " ".join(sentences)
    name = a.backend or ("local" if a.llm or os.environ.get("EXPLAIN_LLM") == "1" else None)
    name = name or os.environ.get("INFERENCE_BACKEND") or "none"
    if name != "none":
        backend = inf.get_backend(name)
        res = inf.rephrase_result(text, a.lang, backend)
        note = res["note"].removesuffix(": template text")
        tail = "" if res["source"] != "template" else ". Using the template text."
        print(f"--backend {backend.name}: {note}{tail}", file=sys.stderr)
        print(res["text"])
    else:
        print("\n".join(sentences))
    print(f"\n[{source}; numbers from core.audit, not from a model]", file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
