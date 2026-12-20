"""2-of-3 FROST for payouts (docs/FROST.md): python -m tools frost build|demo|spend|spend-check

``spend-check``: checks the committed testnet spends whose Orchard-protocol spend authorization is a 2-of-3 FROST
signature (docs/runs/frost-spend-testnet*.json and the mined transactions' bytes), offline, no Rust needed.
``spend <args>``: runs tools/frost_spend (Rust): keygen | init | sync | send --to ADDR --zat N --signers 1,3 |
check --receipt F; builds it first with cargo.

``build``: compile the signer in tools/frost (Rust, the Zcash Foundation's FROST crates, pinned Cargo.lock).
``demo``: DEMO DATA. Three treasurers run a DKG into a temporary folder (deleted at the end), the ZIP 1016
round of ``python -m tools club ccf`` pays its three milestones only with two of their signatures, the audit
lists the authorization of each payout, then seven attempts against the payout check: one signer, wrong
amount, wrong recipient, another proposal, the same authorization twice, a vetoed proposal, and a valid one.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def attempts(r: Any) -> list[tuple[str, bool, str]]:
    """(what, allowed, why) for each attempt on the finished round ``r`` (a CcfRound with treasurers)."""
    from core.frost_auth import PayoutRefused, auth_id, require_payout_authorization, spend_for

    tr, group = r.treasurers, r.treasurers.public_group()
    tallies = r.tallies()
    p1, p2, p4 = (next(p for p in r.proposals if p.id == i) for i in (1, 2, 4))
    used = [auth_id(a) for a in r.auths]
    m2 = p4.milestones[1]["amount_zat"]
    out: list[tuple[str, bool, str]] = []

    def gate(what: str, auth: Any, p: Any, amount: int, to: str, ms: int | None) -> None:
        try:
            chk = require_payout_authorization(auth, group, network="mock", proposal=p, tally=tallies[p.id],
                                               amount_zat=amount, recipient=to, milestone=ms, used=used)
            out.append((what, True, chk.label()))
        except PayoutRefused as e:
            out.append((what, False, "; ".join(e.reasons)))

    good = tr.sign(spend_for("mock", p4, tallies[4], m2, p4.recipient, 2), (2, 3))
    try:
        tr.sign(spend_for("mock", p4, tallies[4], m2, p4.recipient, 2), (1,))
        out.append(("one treasurer asks the signer", True, "signed"))
    except PayoutRefused as e:
        out.append(("one treasurer asks the signer", False, "; ".join(e.reasons)))
    gate("one treasurer signs alone", tr.lone(spend_for("mock", p4, tallies[4], m2, p4.recipient, 2), 1),
         p4, m2, p4.recipient, 2)
    gate("2 of 3 signed, the payout is 0.01 ZEC more", good, p4, m2 + 1_000_000, p4.recipient, 2)
    gate("2 of 3 signed, another recipient", good, p4, m2, "grantee-9", 2)
    gate("P4's authorization presented for P1", good, p1, m2, p1.recipient, 2)
    gate("P1 M1's authorization used a second time", r.auths[0], p1, p1.milestones[0]["amount_zat"], p1.recipient, 1)
    veto = tr.sign(spend_for("mock", p2, tallies[2], p2.milestones[0]["amount_zat"] if p2.milestones else p2.amount_zat,
                             p2.recipient, 1 if p2.milestones else None), (1, 2))
    gate("2 of 3 signed P2, but P2 was vetoed", veto, p2,
         p2.milestones[0]["amount_zat"] if p2.milestones else p2.amount_zat, p2.recipient, 1 if p2.milestones else None)
    gate("2 of 3 signed exactly P4 M2", good, p4, m2, p4.recipient, 2)
    return out


EXPECTED_ALLOWED = [False, False, False, False, False, False, False, True]

SPEND_CRATE = Path(__file__).resolve().parent / "frost_spend"


def spend_check() -> int:
    from core.frost_spend import check_all

    from .report import safe_stdout

    safe_stdout()
    good, total, lines = check_all()
    for line in lines:
        print(line)
    print(f"{'PASS' if total and good == total else 'FAIL'} {good}/{total} testnet spends signed by 2 of 3 treasurers "
          "with FROST (spend authorization signature under rk = group key + [alpha]G)")
    return 0 if total and good == total else 1


def spend(args: list[str]) -> int:
    from core.frost_auth import find_cargo

    cargo = find_cargo()
    if cargo is None:
        print("SKIP: tools/frost_spend needs Rust (cargo); install it from https://rustup.rs")
        return 2
    subprocess.run([cargo, "build", "--release", "--locked", "-q"], cwd=SPEND_CRATE, check=True)
    exe = SPEND_CRATE / "target" / "release" / ("ashyq-frost-spend.exe" if os.name == "nt" else "ashyq-frost-spend")
    return subprocess.run([str(exe), *args]).returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools frost", description=__doc__.split("\n\n")[0])
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["spend"]:
        return spend(argv[1:])
    if argv[:1] == ["spend-check"]:
        return spend_check()
    ap.add_argument("what", choices=("build", "demo", "spend", "spend-check"))
    ap.add_argument("--lang", choices=("kk", "ru", "en"), default="en")
    a = ap.parse_args(argv)
    from core.frost_auth import Treasurers, build_signer, find_cargo

    from .report import safe_stdout

    safe_stdout()
    if find_cargo() is None and a.what == "build":
        print("cargo not found: install Rust from https://rustup.rs, then run this again")
        return 2
    b = build_signer(quiet=False)
    if b is None:
        print("SKIP: the FROST signer needs Rust (cargo); install it from https://rustup.rs")
        return 2
    print(f"signer: {b}")
    if a.what == "build":
        return 0
    from .club import CcfRound

    with Treasurers(b) as tr:
        r = CcfRound(a.lang, print, tr)
        res = r.run()
        print("")
        print("11. The payout check, eight attempts (nothing is sent)")
        rows = attempts(r)
        good = 0
        for (what, allowed, why), want in zip(rows, EXPECTED_ALLOWED):
            ok = allowed == want
            good += ok
            print(f"  {'PASS' if ok else 'FAIL'}  {what}: {'ALLOWED' if allowed else 'REFUSED'} ({why})")
        print(f"FROST checks {good}/{len(rows)}; payouts authorized "
              f"{sum(x['ok'] for x in res.get('frost', []))}/{len(res.get('frost', []))}")
        print("On chain: the payouts above are MockChain rows. The FROST-signed testnet spends are checked by "
              "`python -m tools frost spend-check` (docs/FROST.md).")
    sys.stdout.flush()
    return 0 if res["ok"] and good == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
