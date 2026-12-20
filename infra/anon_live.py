"""The anonymous club vote on testnet (docs/ANON_VOTE.md), one step per command, on the run2 wallets.

    python infra/anon_live.py setup --votes-in 20 --window 60     # issuer key, round in the fund file, P10 anchored
    python infra/anon_live.py issue                               # one blind-signed token per member with dues
    python infra/anon_live.py ballot --member M3 --choice yes     # AVOTE memo, donor wallet -> fund
    python infra/anon_live.py ballot --member M1 --choice no --attack double     # the same token again
    python infra/anon_live.py ballot --member M2 --attack forged | selfsigned | malformed   # rejected on purpose
    python infra/anon_live.py --round 2 ballot --member M4 --attack foreign   # a round-1 token in round 2
    python infra/anon_live.py export                              # the watch-only wallet's rows -> export file
    python infra/anon_live.py status                              # tip, window, the count so far

Options (before the command): ``--fund-file`` (default docs/runs/anon-vote.fund.json), ``--state`` (members'
key-chain seeds and tokens, default infra/secrets/anon-vote-testnet.json), ``--issuer`` (the issuer's private
key, default infra/secrets/anon-vote-issuer.json), ``--env-file`` (RPC password). Secrets stay in
infra/secrets (gitignored) and are never printed. One transaction at a time; each waits until the watch-only
wallet sees it mined. The members here are labels of one test wallet: the run shows the protocol and the
recount, not separate people (docs/ANON_VOTE.md, "What the live run shows").
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "infra"))

import live  # noqa: E402
from core import anonvote as av  # noqa: E402
from core import blindsig as bs  # noqa: E402
from core import votekey  # noqa: E402
from core.chain_zecd import ZecdChain, ZecdRpc, _read_env_file, send_with_memo  # noqa: E402

SLUG = "klub-anon"
VOTE_ZAT = 10_000  # 0.0001 TAZ, as a pseudonymous vote pays
DRAFTS = {  # round id -> its one proposal
    1: {"id": 10, "campaign_slug": SLUG, "title_kk": "Клубқа 3D-принтер", "title_ru": "3D-принтер для клуба",
        "title_en": "A 3D printer for the club", "amount_zat": 200_000, "recipient": "«Принт» дүкені"},
    2: {"id": 11, "campaign_slug": SLUG, "title_kk": "Клубтың жазғы лагері", "title_ru": "Летний лагерь клуба",
        "title_en": "The club's summer camp", "amount_zat": 150_000, "recipient": "«Жайлау» лагері"},
}


def token_key(rid: int) -> str:
    return "token" if rid == 1 else f"token_r{rid}"


def rows_of(chain: ZecdChain) -> list[dict[str, Any]]:
    return [{"txid": t.txid, "direction": t.direction, "block_height": t.block_height, "amount_zat": t.amount_zat,
             "memo_raw": t.memo_raw, "confirmations": t.confirmations} for t in chain.list_transactions()]


class AnonLive:
    def __init__(self, a: argparse.Namespace):
        if not os.environ.get("ZECD_RPC_PASSWORD"):
            pw = _read_env_file(Path(a.env_file)).get("ZECD_RPC_PASSWORD")
            if pw:
                os.environ["ZECD_RPC_PASSWORD"] = pw
        self.net = live.net_for("testnet", "run2")
        self.rpcs = {n: ZecdRpc(f"http://127.0.0.1:{p}/", "zec", live.resolve_password(self.net, n), timeout=120)
                     for n, p in self.net.ports.items()}
        self.watch = ZecdChain(self.rpcs["watch"])
        self.fund_file, self.state_file, self.issuer_file = Path(a.fund_file), Path(a.state), Path(a.issuer)
        self.a = a

    # --- files ---
    def fund(self) -> dict[str, Any]:
        return json.loads(self.fund_file.read_text(encoding="utf-8"))

    def write_fund(self, d: dict[str, Any]) -> None:
        self.fund_file.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    def state(self) -> dict[str, Any]:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def save_state(self, st: dict[str, Any]) -> None:
        self.state_file.write_text(json.dumps(st, indent=1), encoding="utf-8")

    def round(self, rid: int | None = None) -> av.Round:
        rid = rid or self.a.round
        return av.Round.from_dict(next(r for r in self.fund()["anon_rounds"] if int(r["id"]) == rid))

    def tip(self) -> int:
        return self.watch.tip_height()

    def wait_mined(self, txid: str, direction: str = "in") -> dict[str, Any]:
        t0 = time.monotonic()
        while time.monotonic() - t0 < 1800:
            for r in rows_of(self.watch):
                if r["txid"] == txid and r["direction"] == direction and r["block_height"]:
                    print(f"  mined at {r['block_height']}")
                    return r
            time.sleep(10)
        raise SystemExit(f"{txid} not mined in 30 min")

    # --- commands ---
    def cmd_setup(self) -> int:
        d = self.fund()
        rid = self.a.round
        draft0, PID = DRAFTS[rid], DRAFTS[rid]["id"]
        if any(int(r["id"]) == rid for r in d.get("anon_rounds", [])):
            print("the round is already set up")
            return 2
        if not self.issuer_file.exists():
            sk = bs.generate(2048)
            self.issuer_file.write_text(json.dumps(sk.to_dict()), encoding="utf-8")
        sk = bs.PrivateKey.from_dict(json.loads(self.issuer_file.read_text(encoding="utf-8")))
        tip = self.tip()
        rnd = av.Round(rid, SLUG, [PID], sk.public, tip + self.a.votes_in, 100_000, 1, [])
        deadline = rnd.votes_from + self.a.window
        pin = rnd.pin_text()
        draft = dict(draft0, deadline_blocks=deadline - tip, disclosure_en=pin,
                     disclosure_ru=f"Анонимное голосование R{rid}: жетоны подписаны вслепую ключом RSABSSA sha256 "
                                   f"{sk.public.key_id()}; бюллетени считаются с высоты {rnd.votes_from + 1} до дедлайна.",
                     disclosure_kk=f"Жасырын дауыс R{rid}: жетондарға RSABSSA кілтімен (sha256 {sk.public.key_id()}) "
                                   f"соқыр қол қойылған; бюллетеньдер {rnd.votes_from + 1} биіктігінен дедлайнға дейін саналады.")
        d["drafts"] = [x for x in d.get("drafts", []) if x.get("id") != PID] + [draft]
        d["anon_rounds"] = d.get("anon_rounds", []) + [rnd.to_dict()]
        self.write_fund(d)
        print(f"round R{rid}: key sha256 {sk.public.key_id()}, tip {tip}, votes from {rnd.votes_from + 1}, deadline {deadline}")
        rc = live.main(["--wallet-set", "run2", "--api", "none", "--fund-file", str(self.fund_file),
                        "--state", str(self.state_file.with_name("anon-vote-live.json")), "propose", "--draft", str(PID),
                        "--deadline-height", str(deadline)])
        return rc

    def cmd_issue(self) -> int:
        sk = bs.PrivateKey.from_dict(json.loads(self.issuer_file.read_text(encoding="utf-8")))
        d, st = self.fund(), self.state()
        idx = next(i for i, r in enumerate(d["anon_rounds"]) if int(r["id"]) == self.a.round)
        rnd = av.Round.from_dict(d["anon_rounds"][idx])
        tk = token_key(rnd.id)
        rows, tip = rows_of(self.watch), self.tip()
        others = [av.Round.from_dict(r) for i, r in enumerate(d["anon_rounds"]) if i != idx]
        revealed = av.revealed_levels(others + [rnd])
        n = 0
        for label, m in st["members"].items():
            if m.get(tk):
                continue
            pend = av.request_token(rnd)  # the member's side
            level = revealed.get(m["code"], 0) + 1  # a key no log has shown yet
            try:  # the issuer's side: sees code, key and the blinded message only
                blind_sig, entry = av.issue(rnd, sk, code=m["code"], level=level, key=votekey.key_at(m["seed"], level),
                                            blinded=pend.blinded, rows=rows, tip=tip, revealed=revealed)
            except av.AnonError as e:
                print(f"{label} {m['code']}: refused ({e})")
                continue
            rnd.issued.append(entry)
            m[tk] = av.finish_token(rnd, pend, blind_sig)  # the member's side again
            n += 1
            print(f"{label} {m['code']}: token issued (blinded sha256 {entry['blinded_sha256'][:16]}..)")
        d["anon_rounds"][idx] = rnd.to_dict()
        self.write_fund(d)
        self.save_state(st)
        print(f"{n} tokens issued at tip {tip}; {rnd.tokens_issued()} in the round; issuance log sha256 "
              f"{av.issued_digest(rnd.issued)}")
        return 0

    def cmd_ballot(self) -> int:
        a, st = self.a, self.state()
        rnd = self.round()
        PID = rnd.proposals[0]
        m = st["members"][a.member] if a.member else None
        tok = dict(m[token_key(rnd.id)]) if m else None
        choice = a.choice
        if a.attack == "forged":  # a well-formed token with a random "signature"
            tok = {"t": av.b64e(secrets.token_bytes(64)), "s": av.b64e(secrets.token_bytes(256))}
        elif a.attack == "foreign":  # a valid token of round 1 presented in this round
            tok = dict(m["token"])
        elif a.attack == "selfsigned":  # a token the attacker signed with its own RSA key
            own = bs.generate(2048)
            fake = av.Round(rnd.id, rnd.campaign_slug, rnd.proposals, own.public, rnd.votes_from)
            p = av.request_token(fake)
            tok = av.finish_token(fake, p, bs.blind_sign(own, p.blinded))
        memo = av.ballot_memo(rnd, PID, choice, tok)
        if a.attack == "malformed":
            memo = memo[: memo.rindex("|") + 40]  # the signature cut short
        to = self.watch.new_address()
        print(f"{a.member or '-'} {a.attack or 'ballot'}: {choice} on P{PID}, memo {len(memo.encode())} bytes, tip {self.tip()}")
        txid = send_with_memo(self.rpcs["donor"], to, VOTE_ZAT, memo)
        print(f"  txid {txid}")
        st.setdefault("ballots", []).append({"round": rnd.id, "member": a.member, "attack": a.attack, "choice": choice, "txid": txid,
                                            "memo_sha256": hashlib.sha256(memo.encode()).hexdigest()})
        self.save_state(st)
        r = self.wait_mined(txid)
        st = self.state()
        st["ballots"][-1]["height"] = r["block_height"]
        self.save_state(st)
        return 0

    def cmd_export(self) -> int:
        env = {**os.environ, "PYTHONUTF8": "1", "ZECD_URL": f"http://127.0.0.1:{self.net.ports['watch']}/"}
        out = ROOT / "docs" / "runs" / "anon-vote.export.json"
        p = subprocess.run([sys.executable, "-m", "core.audit", "export", "--zecd", "--fund", str(self.fund_file),
                            "--out", str(out)], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        print((p.stdout + p.stderr).replace(os.environ.get("ZECD_RPC_PASSWORD", "\0"), "***")[-1500:])
        return p.returncode

    def cmd_status(self) -> int:
        d, tip = self.fund(), self.tip()
        rounds = [av.Round.from_dict(x) for x in d["anon_rounds"]]
        props = {int(p["id"]): p for p in d["proposals"]}
        r = av.tally(rounds, props, rows_of(self.watch), tip)
        for rnd in rounds:
            print(f"R{rnd.id}: tip {tip}, votes from {rnd.votes_from + 1}, deadline "
                  f"{props.get(rnd.proposals[0], {}).get('deadline_height')}, tokens {rnd.tokens_issued()}")
        for b in r["ballots"]:
            print(f"  R{b['round']} {b['height']} {b['txid'][:16]} {b['choice']} {b['status']}")
        print(json.dumps(r["rounds"], indent=1))
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python infra/anon_live.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--fund-file", default=str(ROOT / "docs" / "runs" / "anon-vote.fund.json"))
    ap.add_argument("--state", default=str(ROOT / "infra" / "secrets" / "anon-vote-testnet.json"))
    ap.add_argument("--issuer", default=str(ROOT / "infra" / "secrets" / "anon-vote-issuer.json"))
    ap.add_argument("--env-file", default=str(ROOT / "infra" / ".env"))
    ap.add_argument("--round", type=int, default=1, choices=sorted(DRAFTS))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--votes-in", type=int, default=20, help="blocks until ballots may count")
    s.add_argument("--window", type=int, default=60, help="blocks ballots may count")
    sub.add_parser("issue")
    b = sub.add_parser("ballot")
    b.add_argument("--member")
    b.add_argument("--choice", default="yes", choices=av.CHOICES)
    b.add_argument("--attack", choices=("double", "forged", "selfsigned", "malformed", "early", "late", "foreign"))
    sub.add_parser("export")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    return getattr(AnonLive(a), f"cmd_{a.cmd}")()


if __name__ == "__main__":
    raise SystemExit(main())
