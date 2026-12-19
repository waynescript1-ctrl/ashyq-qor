"""python -m tools trylive: run the paid-report service yourself in about two minutes (docs/TRY_IT.md#run-the-paid-report-service-yourself).

  trylive                 SIMULATED CHAIN (DEMO DATA, no coins, offline): the real API and watcher with
                          PAID_REPORTS=1 on the MockChain; open #/ai, get a quote, press "Simulate payment",
                          the watcher delivers the report. Also answers HTTP 402 on POST /api/reports.
  trylive --testnet       the same service against a TESTNET watch-only wallet you run (ZECD_URL, default
                          watch2 on 127.0.0.1:18272, FUND_FILE default infra/fund2.json): pay the quote with
                          TAZ from any testnet wallet and the report arrives after one confirmation.

The model is off unless you set INFERENCE_BACKEND (then the report text is the checked template); with
INFERENCE_BACKEND=overpay and a key it is the live paid model. Mainnet is refused here, and so is port 18282.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

from .demo import ROOT, env_for, port_busy, prepare

BANNER = """
==================================================================
  Ashyq Qor paid AI report, running on THIS computer
  chain: {chain}
==================================================================
  page:     http://{host}:{port}/#/ai     (pick a campaign, kk/ru/en, get the QR)
  books:    http://{host}:{port}/#/books
  program:  curl -si -X POST http://{host}:{port}/api/reports -H 'content-type: application/json' \\
              -d '{{"campaign": "{slug}", "lang": "en"}}'      -> HTTP 402 with what to pay
  model:    {model}
  book:     {book}
{extra}  Ctrl+C to stop
"""


def testnet_env(a: argparse.Namespace) -> dict[str, str]:
    url = os.environ.get("ZECD_URL") or "http://127.0.0.1:18272/"
    if urlsplit(url).port == 18282 or urlsplit(os.environ.get("PAYMENT_ZECD_URL", "")).port == 18282:
        raise SystemExit("refused: port 18282 is the mainnet watch-only wallet; trylive runs on testnet only")
    if os.environ.get("ZCASH_NETWORK", "testnet").strip().lower() in ("main", "mainnet"):
        raise SystemExit("refused: trylive runs on testnet only (ZCASH_NETWORK=mainnet is set)")
    return {"CHAIN": "zecd", "ZECD_URL": url, "ZCASH_NETWORK": "testnet",
            "FUND_FILE": os.environ.get("FUND_FILE") or str(ROOT / "infra" / "fund2.json"),
            "ASHYQ_DB": str(Path(a.db).with_name("trylive.testnet.sqlite")),
            "PAID_REPORTS_FILE": os.environ.get("PAID_REPORTS_FILE") or str(ROOT / "data" / "paid_reports.trylive.test.json")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools trylive", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testnet", action="store_true", help="a testnet watch-only wallet instead of the simulated chain")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", default=str(ROOT / "data" / "trylive.sqlite"))
    ap.add_argument("--dry-run", action="store_true", help="print the settings, do not start the server")
    a = ap.parse_args(argv)

    if not a.dry_run and port_busy(a.host, a.port):
        print(f"Port {a.port} is in use: python -m tools trylive --port {a.port + 1}")
        return 2
    env = {"PAID_REPORTS": "1", "PAID_REPORTS_DAILY_CAP_CENTS": os.environ.get("PAID_REPORTS_DAILY_CAP_CENTS", "50"),
           "INFERENCE_BACKEND": os.environ.get("INFERENCE_BACKEND", "none")}
    if a.testnet:
        env |= testnet_env(a)
        chain, slug = f"TESTNET, watch-only wallet {env['ZECD_URL']} (TAZ has no market value)", "baspana-almaty"
        extra = ("  pay:      the quote's ZIP 321 link from any testnet wallet; one confirmation, then the report\n"
                 "            (zingo-cli, Zodl, or python -m tools paidreport pay --wallet-url ...)\n")
    else:
        db = Path(a.db)
        prepare(db)
        env |= env_for(db, 5.0, 2.0, False)
        chain, slug = "SIMULATED (MockChain, DEMO DATA: no coins, no keys, offline)", "auyl-mektep"
        extra = ("  pay:      press \"Simulate payment\" under the QR: the demo chain adds the payment, the\n"
                 "            watcher sees it, confirms it and delivers the report a few seconds later\n")
    model = env["INFERENCE_BACKEND"]
    print(BANNER.format(chain=chain, host=a.host, port=a.port, slug=slug, extra=extra,
                        book=env.get("PAID_REPORTS_FILE") or "data/paid_reports.demo.json (DEMO DATA, separate)",
                        model="off: the checked template text (set INFERENCE_BACKEND=overpay + key for the live model)"
                        if model == "none" else model))
    if a.dry_run:
        return 0
    os.environ.update(env)
    import uvicorn

    from api.main import create_app

    uvicorn.run(create_app(), host=a.host, port=a.port, access_log=False, log_level="warning", server_header=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
