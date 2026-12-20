"""python -m tools <command> [args]: the same commands as the Makefile, on any OS.

  quickstart  from a fresh clone: .venv, the main feature end to end, run-2 evidence, quick tests, demo on a free port
  doctor    is this machine ready (Python, deps, Docker, zecd, ports, keys, secrets)
  demo      offline demo with seeded DEMO DATA on the MockChain
  trylive   the paid AI report service on this computer in about 2 minutes: simulated chain (DEMO DATA), or --testnet with a watch-only wallet
  verify    independent audit: recompute totals and tally from chain rows, compare with the app
  newfund   set up your own open fund (charity, club, grant round): a config folder, no keys, no network (docs/ADOPT.md)
  club      student club voting on DEMO DATA: club demo|budget|ccf [--members N] [--lang kk|ru|en] (docs/CLUB_VOTING.md)
  anonvote  the club's anonymous mode (blind-signed tokens, RFC 9474): anonvote page [--check] | demo (docs/ANON_VOTE.md)
  frost     2-of-3 FROST: frost build | frost demo [--lang kk|ru|en] | frost spend-check | frost spend ... (docs/FROST.md)
  quarterly  quarterly transparency report (incoming, decisions, payouts, flags) as md + csv: quarterly --from H --to H
  seal      the fund seals its public outputs with Mör (one batch per period, docs/seals/); --verify: offline check
  cvc-check  Zcash coinholder votes: published tallies cross-checked across >= 3 vote servers and the ratified key (--snapshot: offline)
  zcg-replay  public Zcash Community Grants data read by our milestone rules (no chain): docs/zcg_replay/REPORT.md; fetch: refresh the data
  bench     sync speed, tally of 10,000 vote memos, page weight
  redteam   adversarial chain rows through sync, tally and audit: "0 of N attacks accepted"
  vote-attacks  named attacks on donor voting (stuffing, double vote, replay across proposals and rounds, forged blind
            signature, late ballot, tampered published tally, spend against the vote ...) against the real counting code:
            CAUGHT per attack with the check that caught it, plus honest cases (docs/VOTE_ATTACKS.md)
  numbers   regenerate every number the README states (--check: report drift, --bench: re-measure)
  docs      every command, path, link and anchor in the docs exists; numbers match
  promises  no overclaims ("fully anonymous", "untraceable", "guaranteed") in docs, page and bot texts
  ask       offline Zcash and fund helper (no language model): ask "question" [--lang kk|ru|en], ask --eval
  explain   a campaign's audit in 4-6 plain sentences (kk/ru/en): explain <slug> --lang ru [--llm | --backend overpay]; --cost: AI helper cost vs the fund
  paidreport  paid AI report: pay a little ZEC with a memo, get a campaign's audit in plain words (docs/OVERPAY.md): quote, serve, show, books, demo
  buyer     a program that buys a paid report over HTTP 402 and pays it from a testnet wallet: guard (cap, address; zip321-kit guard when found), poll, receipt check
  agent-buy  an AI agent buys the report by itself: 402 -> pinned address, cap, ledger (never pays twice) -> shielded payment -> report (--sim: offline; MCP: tools/mcp_agent.py)
  treasury  Overpay credits from earned ZEC: a reload request (ZIP 321 link) within caps, never more than earned; --confirm TXID
  autoreload  the reload by itself: watch earnings and credits, create the Overpay ZEC load order, ZIP 321 link, pluggable signer (dry run by default; --testnet: fake Overpay)
  autopilot  unattended on testnet: sync the fund, deliver paid reports (Overpay, fallback), recount, reload decision, status file; --once | --loop
  economics  one paid report: price vs AI cost in KZT at the dated rate, margin, break-even (public books)
  resources  each Category IV resource, the question it raises and the test or live run that answers it (--run: run those tests)
  myvote    check my vote: a donor code's donations, votes, and why a vote did not count: myvote CODE --campaign SLUG
  wishes    donor wishes next to actual spending, recomputed from the committed testnet rows (--live: the run itself)
  txids     every txid the README and docs claim, looked up on a public explorer (no key): "N of M found on chain" (--offline: format and links)
  report-check  a treasurer's written report (CSV, Markdown table, JSON) against every outgoing payment: MATCHED / AMOUNT DIFFERS / NOT ON CHAIN / DUPLICATE CLAIM / UNREPORTED SPEND (docs/REPORT_CHECK.md)
  crosscheck  audit rows vs a transaction list from your own wallet (zecd JSON or the fork's journal CSV): MATCH/MISMATCH per txid
  export    auditor pack of a campaign (ledger.csv, proposals.csv, balance_check.json, manifest.json): export <slug> --format zip; --verify <zip>
  poster    printable A4 poster for a campaign (kk/ru, QR, how to check the books): poster <slug> --url URL
  i18n      kk / ru / en completeness of the page and the bot
  a11y      contrast, labels, alt text, skip link, zoom (static checks)
  secrets   secret scan of git-tracked files (--history: every commit too)
  shots     screenshots of the key pages at 1440 and 390 px (needs Playwright)
  demo-capture  headless screen clips of the web beats of the video (mock chain, dark and light): dist/capture/<theme>/<beat>.webm + manifest.json; --check, --reset, --fast
  video-assets  subtitles en/kk/ru (docs/video), edge-tts voice check (--voices), ffmpeg draft of the videos (--assemble main|unstoppable|all)
  verify-all  the project's checks in one command: claimed txids on chain, club ccf audit, live run 6 audit, path, the buyer-guard record, the separate recount; one PASS/FAIL with numbers (--offline: txids without network)
  scenarios  twenty questions a sceptic asks (double vote, late vote, forged token, FROST one signature, tampered seal, Overpay down ...), each answered by offline tests: SCENARIOS PASS n/n (docs/SCENARIOS.md; --live: the network checks too)
  retally   the club vote of live run 6 counted again by separate code (no shared tally module) and compared with docs/club/live.json;
            retally anon: the anonymous round (blind-signed tokens) the same way, vs docs/club/anon.json
  overpay-status  one real Overpay inference probe (key from infra/secrets/overpay.key, never shown): docs/runs/overpay-status.json and the #/ai page
  check     everything a reviewer runs offline: doctor, i18n, a11y, secrets, verify, tests
  path      one donation through the five tools from committed testnet records, offline: PASS/FAIL/SKIP per step (--json, --lang kk|ru|en, --live docs/runs/path-live.json; docs/PATH.md, docs/PATH_LIVE.md)
  pipeline  the whole pipeline with one verdict and a report: docs/pipeline/REPORT.md + .html
  findings  what our tools found in Zcash: docs/findings.json -> docs/FINDINGS.md and the #/findings page data (--check)
  timeline  README "built before / during the event" from git history (--check: compare only)
  share     public demo from this PC: read-only server on 127.0.0.1 + the cloudflared command (tunnel only with --yes-publish)
  snapshot  static fallback folder (no server): the page plus a frozen audit and ledger
  readme-art  the README poster and path SVGs from the committed records (--check; --gif: the story GIF)
  preflight  read-only readiness check before the live testnet run: secrets, light server, faucet status, balances, fund.json, finality time, git; ends with the next command
  submitcheck  pre-submission gate: clean, pushed main, full hash, README template, links, video <= 3:00, secrets, tests
"""

from __future__ import annotations

import os
import subprocess
import sys


def _check(argv: list[str]) -> int:
    from . import a11y_check, docs_check, doctor, i18n_check, project_numbers, redteam, secrets_scan
    from core import audit

    steps = [("doctor", lambda: doctor.main([])), ("i18n", lambda: i18n_check.main([])), ("a11y", lambda: a11y_check.main([])),
             ("secrets", lambda: secrets_scan.main([])), ("verify", lambda: audit.main(["verify", "--mock"])),
             ("redteam", lambda: redteam.main([])), ("numbers", lambda: project_numbers.main(["--check"])),
             ("docs", lambda: docs_check.main_docs([])), ("promises", lambda: docs_check.main_promises([])),
             ("tests", lambda: subprocess.call([sys.executable, "-m", "pytest", "-q", *argv]))]
    failed = []
    for name, fn in steps:
        print(f"\n### {name}\n", flush=True)
        if fn():
            failed.append(name)
    print(f"\n{'FAIL: ' + ', '.join(failed) if failed else 'PASS: ' + ', '.join(n for n, _ in steps)}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if sys.platform == "win32" and "MSYSTEM" in os.environ:
        # Git Bash reads UTF-8, but Python writes to its pipes in the ANSI code page: paths with
        # Cyrillic folder names would print as mojibake
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "quickstart":
        from .quickstart import main as run
    elif cmd == "doctor":
        from .doctor import main as run
    elif cmd == "demo":
        from .demo import main as run
    elif cmd == "trylive":
        from .trylive import main as run
    elif cmd == "newfund":
        from .newfund import main as run
    elif cmd == "club":
        from .club import main as run
    elif cmd == "anonvote":
        from .anonvote import main as run
    elif cmd == "quarterly":
        from .quarterly import main as run
    elif cmd == "seal":
        from .seal import main as run
    elif cmd == "cvc-check":
        from .cvc_check import main as run
    elif cmd == "zcg-replay":
        from .zcg_replay import main as run
    elif cmd == "bench":
        from .bench import main as run
    elif cmd == "vote-attacks":
        from .vote_attacks import main as run
    elif cmd == "redteam":
        from .redteam import main as run
    elif cmd == "numbers":
        from .project_numbers import main as run
    elif cmd == "docs":
        from .docs_check import main_docs as run
    elif cmd == "promises":
        from .docs_check import main_promises as run
    elif cmd == "ask":
        from .ask import main as run
    elif cmd == "explain":
        from .explain import main as run
    elif cmd == "paidreport":
        from .paidreport import main as run
    elif cmd == "agent-buy":
        from .agent_buy import main as run
    elif cmd == "buyer":
        from .buyer import main as run
    elif cmd == "frost":
        from .frost_cmd import main as run
    elif cmd == "treasury":
        from .treasury import main as run
    elif cmd == "autoreload":
        from .autoreload import main as run
    elif cmd == "autopilot":
        from .autopilot import main as run
    elif cmd == "resources":
        from .resources import main as run
    elif cmd == "economics":
        from .economics import main as run
    elif cmd == "export":
        from .export import main as run
    elif cmd == "myvote":
        from .myvote import main as run
    elif cmd == "report-check":
        from .report_check import main as run
    elif cmd == "crosscheck":
        from .crosscheck import main as run
    elif cmd == "txids":
        from .txids import main as run
    elif cmd == "wishes":
        from .wishes import main as run
    elif cmd == "poster":
        from .poster import main as run
    elif cmd == "i18n":
        from .i18n_check import main as run
    elif cmd == "a11y":
        from .a11y_check import main as run
    elif cmd == "secrets":
        from .secrets_scan import main as run
    elif cmd == "shots":
        from .shots import main as run
    elif cmd == "demo-capture":
        from .demo_capture import main as run
    elif cmd == "video-assets":
        from .video_assets import main as run
    elif cmd == "path":
        from .path import main as run
    elif cmd == "pipeline":
        from .pipeline import main as run
    elif cmd == "timeline":
        from .timeline import main as run
    elif cmd == "findings":
        from .findings import main as run
    elif cmd == "share":
        from .share import main as run
    elif cmd == "snapshot":
        from .snapshot import main as run
    elif cmd == "readme-art":
        from .readme_art import main as run
    elif cmd == "preflight":
        from .preflight import main as run
    elif cmd == "submitcheck":
        from .submitcheck import main as run
    elif cmd == "verify":
        from core.audit import main as audit_main

        return audit_main(["verify", *(rest or ["--mock"])])
    elif cmd == "verify-all":
        from .verify_all import main as run
    elif cmd == "scenarios":
        from .scenarios import main as run
    elif cmd == "retally":
        from .retally import main as run
    elif cmd == "overpay-status":
        from .overpay_status import main as run
    elif cmd == "check":
        return _check(rest)
    else:
        print(f"unknown command {cmd!r}\n{__doc__}", file=sys.stderr)
        return 2
    return run(rest)


if __name__ == "__main__":
    raise SystemExit(main())
