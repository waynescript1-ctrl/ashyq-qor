"""python -m tools overpay-status [--key-file overpay.key] [--out FILE] [--check]

One real probe of Overpay AI Inference through the same code the paid reports use
(core.inference._overpay_backend: POST /api/v1/orders paid from credits, then GET until delivered or
rejected, the fallback chain of OVERPAY_MODELS on upstream_unavailable). The prompt is the fixed
instruction around one public demo sentence (no donor code, no key, no address).

The result goes to docs/runs/overpay-status.json, which the page #/ai shows as "Overpay: last check"
(/api/overpay-status): when, which models were ordered, what came back (the text, or each rejection
with its reason code and order id), and how many cents were charged. A rejected probe is written as
it is; it is the status. The last 20 probes are kept as a short history.

The key is read from infra/secrets/<key-file> (gitignored; in a worktree also the main checkout's), else
OVERPAY_API_KEY. It goes only into the Authorization header: it is never printed or written, and the
file is refused before writing if the key's text would appear in it.

--check  no network: read the file and say what the last probe found. Exit 0 delivered, 1 otherwise.
Exit code of a probe: 0 delivered, 1 rejected or failed, 2 no key.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "runs" / "overpay-status.json"
PROBE_TEXT = ("Campaign Food for an animal shelter in Almaty: 1.25 ZEC received from 4 donations. "
              "Proposal P1 was approved. Check it yourself: python -m core.audit verify.")
HISTORY = 20
ANSWER_CHARS = 400


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _row(r: dict[str, Any]) -> dict[str, Any]:
    return {"model": r.get("model"), "outcome": "rejected", "reason_code": r.get("reason_code"),
            "order_id": r.get("order_id"), "charged_cents": r.get("charged_cents") or 0}


def probe(backend: Any, *, when: str | None = None) -> dict[str, Any]:
    """Call the backend once with the fixed probe prompt and describe what happened (no key inside)."""
    from core import inference as inf

    rec: dict[str, Any] = {"probed_at": when or now_iso(), "service": "Overpay AI Inference",
                           "listing_id": inf.OVERPAY_LISTING, "backend": getattr(backend, "name", "overpay"),
                           "command": "python -m tools overpay-status", "prompt": "fixed instruction + one public "
                           "demo sentence (tools/overpay_status.py PROBE_TEXT)"}
    if backend is None or backend.call is None:
        why = getattr(backend, "why", "no backend")
        return rec | {"outcome": "not_configured", "model": None, "models_tried": [], "attempts": [],
                      "answer": why, "charged_cents": 0}
    if inf.outbound_problem(PROBE_TEXT):
        raise ValueError("the probe text must be public")
    prompt = inf.build_prompt(PROBE_TEXT, "en")
    attempts: list[dict[str, Any]] = []
    try:
        text, usage = backend.call(prompt)
        usage = usage or {}
        attempts = [_row(r) for r in usage.get("rejections") or []]
        attempts.append({"model": usage.get("model"), "outcome": "delivered", "reason_code": None,
                         "order_id": usage.get("order_id"), "charged_cents": usage.get("charged_cents") or 0})
        out = {"outcome": "delivered", "model": usage.get("model"), "answer": str(text)[:ANSWER_CHARS]}
    except inf.ProviderError as e:
        attempts = [_row(r) for r in e.rejections]
        out = {"outcome": "rejected", "model": None, "answer": str(e)}
    except Exception as e:  # noqa: BLE001 - the error's type only: a message could echo a request
        out = {"outcome": "error", "model": None, "answer": f"{type(e).__name__} before any answer"}
    charged = 0.0
    for a in attempts:
        charged = inf.add_cents(charged, a["charged_cents"])
    codes = sorted({a["reason_code"] for a in attempts if a["reason_code"]})
    return rec | out | {"models_tried": [a["model"] for a in attempts], "attempts": attempts,
                        "reason_codes": codes, "charged_cents": charged}


def write(rec: dict[str, Any], out: Path, key: str = "") -> dict[str, Any]:
    old: dict[str, Any] = {}
    if out.is_file():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    hist = [{k: h.get(k) for k in ("probed_at", "outcome", "model", "reason_codes", "charged_cents")}
            for h in [rec, *(old.get("history") or [])]][:HISTORY]
    doc = rec | {"history": hist}
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    if key and key in text:
        raise RuntimeError("refused to write: the key's text would be in the status file")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return doc


def say(rec: dict[str, Any]) -> str:
    lines = [f"Overpay probe {rec['probed_at']}: {rec['outcome']}"
             + (f" on {rec['model']}" if rec.get("model") else "")]
    for a in rec.get("attempts") or []:
        lines.append(f"  {str(a['model']):<36} {a['outcome']:<9} {a['reason_code'] or '':<22} "
                     f"order {str(a['order_id'] or '-')[:8]}  {a['charged_cents']:g} cents")
    lines.append(f"  answer: {rec['answer'][:200]}")
    lines.append(f"  charged: {rec['charged_cents']:g} cents")
    return "\n".join(lines)


def main(argv: list[str] | None = None, *, backend: Any = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools overpay-status", description=__doc__.split("\n\n")[0])
    ap.add_argument("--key-file", default="overpay.key", help="a file name inside infra/secrets (default overpay.key)")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--check", action="store_true", help="no network: what the last probe in the file found")
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    if a.check:
        if not a.out.is_file():
            print(f"{a.out.name}: no probe yet (python -m tools overpay-status)")
            return 1
        rec = json.loads(a.out.read_text(encoding="utf-8"))
        print(say(rec))
        return 0 if rec.get("outcome") == "delivered" else 1
    key = ""
    if backend is None:
        from core import autoreload as ar
        from core import inference as inf

        key = ar.read_key(a.key_file) or os.environ.get("OVERPAY_API_KEY", "").strip()
        if not key:
            print(f"no Overpay key: put it in infra/secrets/{a.key_file} or set OVERPAY_API_KEY (nothing written)")
            return 2
        env = {k: v for k, v in os.environ.items() if k.startswith(("OVERPAY_", "INFERENCE_"))}
        backend = inf._overpay_backend(env | {"OVERPAY_API_KEY": key})
    rec = probe(backend)
    write(rec, a.out, key)
    shown = say(rec)
    if key and key in shown:  # never: the record holds no key; checked anyway before anything is printed
        shown = shown.replace(key, "<key>")
    print(shown)
    print(f"saved {a.out.relative_to(ROOT).as_posix() if a.out.is_relative_to(ROOT) else a.out}")
    return 0 if rec["outcome"] == "delivered" else 1


if __name__ == "__main__":
    raise SystemExit(main())
