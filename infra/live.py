"""The live scenario on the zecd wallets, one step per command.

    python infra/live.py status                                   # tip, sync, balances, block time
    python infra/live.py donate --donor A --amount 0.2            # donor -> fund, AQ1 donation memo
    python infra/live.py propose --draft 1                        # publish P1, deadline ~2 h ahead,
                                                                  #   anchor memo from the fund
    python infra/live.py vote --donor A --proposal 1 --choice yes # vote memo with the next vote key
    python infra/live.py spend --proposal 1 --receipt "invoice 12" # only once P1 is approved and final
    python infra/live.py audit                                    # watch-only recount vs the API
    python infra/live.py record                                   # txids + explorer links -> docs/LIVE_RUN.md

Global options (before the command): ``--net testnet|regtest`` (ports and network, default testnet),
``--api URL`` (the running app, default http://127.0.0.1:8000; ``none`` builds memos locally),
``--fund-file`` (default infra/fund.json), ``--state`` (default infra/secrets/live-<net>.json:
donor vote-key seeds live there, never in the repository), ``--record-file``.

Every memo is built by core (``core.memo``), checked with ``core.memo.parse_memo`` and every
payment link with ``core.zip321.parse_uri`` before anything is sent; donations and votes pay
exactly what the link says. The RPC password comes from ``ZECD_RPC_PASSWORD``, ``infra/.env``,
or (testnet) the running container's environment; it is never printed.

Exit codes: 0 ok, 1 failure, 2 refused (e.g. spend of a proposal that is not approved,
or approved but not final yet: deadline + FINALITY_DEPTH blocks not reached).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import votekey  # noqa: E402
from core.chain_zecd import ZecdChain, ZecdError, ZecdRpc, _read_env_file, send_with_memo  # noqa: E402
from core.governance import (  # noqa: E402
    FINALITY_DEPTH,
    VOTE_AMOUNT_ZAT,
    VoteError,
    anchors,
    build_vote,
    key_levels,
    load_proposal,
    proposal_digest,
    tally_all,
)
from core.memo import MEMO_MAX_BYTES, anchor_memo, parse_memo, spend_memo  # noqa: E402
from core.models import Campaign, LedgerTx, Proposal, ZAT_PER_ZEC  # noqa: E402
from core.requests import create_payment_request  # noqa: E402
from core.zip321 import parse_uri, parse_zec_amount, wallet_compat_issues  # noqa: E402

DEFAULT_HOURS = 2.0
ANCHOR_ZAT = 10_000  # the anchor pays this back to the fund itself; only the fee is spent
FEE_RESERVE_ZAT = 50_000  # ZIP 317 fee headroom: a proposal's spend + fee must stay within its amount


@dataclass(frozen=True)
class Net:
    name: str
    ports: dict[str, int]
    address_network: str  # core.address network of the addresses this net uses
    explorer: str | None  # "{txid}" template
    zebra_url: str | None = None  # regtest: blocks are mined on demand
    container: str | None = None  # "{name}" template of the docker container (password lookup)
    password: str | None = None  # fixed RPC password (regtest only)


NETS = {
    "testnet": Net("testnet", {"fund": 18232, "donor": 18242, "watch": 18252}, "test",
                   "https://testnet.cipherscan.app/tx/{txid}", container="infra-zecd-{name}-1"),
    "regtest": Net("regtest", {"fund": 18332, "donor": 18342, "watch": 18352}, "regtest", None,
                   zebra_url="http://127.0.0.1:18432/", password="regtest-only"),
}


class Refused(Exception):
    """The command would break a rule (exit code 2)."""


class Failed(Exception):
    """Something did not work (exit code 1)."""


# --- small helpers -------------------------------------------------------------------------


def zec(zat: int | None) -> str:
    return "-" if zat is None else f"{Decimal(zat) / ZAT_PER_ZEC:.8f}"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def to_zat(value: Any) -> int:
    return int((Decimal(str(value)) * ZAT_PER_ZEC).to_integral_value())


def resolve_password(net: Net, name: str = "watch") -> str:
    """ZECD_RPC_PASSWORD, then infra/.env, then the running container's env (never printed)."""
    if net.password:
        return os.environ.get("LIVE_RPC_PASSWORD") or net.password
    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(ROOT / "infra" / ".env").get("ZECD_RPC_PASSWORD")
    if pw:
        return pw
    if net.container:
        try:
            r = subprocess.run(["docker", "inspect", net.container.format(name=name), "--format",
                                "{{json .Config.Env}}"], capture_output=True, text=True, timeout=20)
            for e in json.loads(r.stdout or "[]") or []:
                if e.startswith("ZECD_RPC_PASSWORD="):
                    return e.split("=", 1)[1]
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    raise Failed("no RPC password: set ZECD_RPC_PASSWORD, create infra/.env (infra/setup_wallets.py) "
                 "or start the wallets with docker compose")


class Api:
    """JSON client for the running app (api/)."""

    def __init__(self, base: str, timeout: float = 30):
        self.base = base.rstrip("/")
        self.timeout = timeout

    def _req(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw or b"null")
            except ValueError:
                return e.code, {"detail": raw[:200].decode("utf-8", "replace")}
        except (urllib.error.URLError, OSError) as e:
            raise Failed(f"API {self.base} unreachable: {e}") from None

    def get(self, path: str) -> tuple[int, Any]:
        return self._req("GET", path)

    def post(self, path: str, body: Any) -> tuple[int, Any]:
        return self._req("POST", path, body)


def zebra_miner(url: str) -> Callable[[int], None]:
    def mine(n: int) -> None:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "generate", "params": [n]}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            doc = json.loads(resp.read())
        if doc.get("error"):
            raise Failed(f"zebra generate: {doc['error']}")
    return mine


def measure_block_time(rpc: Any, windows: tuple[int, ...] = (200, 100, 50, 20)) -> tuple[float, int] | None:
    """Average seconds per block over the last N blocks (from block header times).

    A light wallet only holds headers from its birthday on, so shorter windows are tried too.
    Returns (seconds, window) or None.
    """
    tip = int(rpc.call("getblockcount"))

    def ts(h: int) -> int:
        return int(rpc.call("getblockheader", rpc.call("getblockhash", h))["time"])

    try:
        t_tip = ts(tip)
    except (ZecdError, KeyError, TypeError):
        return None
    for n in windows:
        if tip - n < 1:
            continue
        try:
            dt = t_tip - ts(tip - n)
        except (ZecdError, KeyError, TypeError):
            continue
        if dt > 0:
            return dt / n, n
    return None


# --- the scenario --------------------------------------------------------------------------


class Live:
    def __init__(self, rpcs: dict[str, Any], net: Net, *, fund_file: Path, state_file: Path,
                 record_file: Path, api: Any = None, mine: Callable[[int], None] | None = None,
                 out: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep,
                 poll: float = 15.0, timeout: float = 1800.0):
        self.rpcs = rpcs
        self.net = net
        self.fund_file = Path(fund_file)
        self.state_file = Path(state_file)
        self.record_file = Path(record_file)
        self.api = api
        self.mine = mine
        self.out = out
        self.sleep = sleep
        self.poll = poll
        self.timeout = timeout
        self.watch = ZecdChain(rpcs["watch"])

    # --- state (donor seeds + the txids of this run) ---------------------------------------

    def load_state(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"net": self.net.name, "donors": {}, "steps": []}

    def save_state(self, st: dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")

    def add_step(self, step: str, txid: str, amount_zat: int, memo: str, **extra: Any) -> None:
        st = self.load_state()
        st["steps"].append({"step": step, "txid": txid, "amount_zat": amount_zat, "memo": memo,
                            "at": utc_now(), **extra})
        self.save_state(st)

    # --- fund file -------------------------------------------------------------------------

    def load_fund(self) -> dict[str, Any]:
        doc = json.loads(self.fund_file.read_text(encoding="utf-8"))
        doc.setdefault("campaigns", [])
        doc.setdefault("proposals", [])
        return doc

    def write_fund(self, doc: dict[str, Any]) -> None:
        # in place (same inode): the app container bind-mounts this single file
        text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
        with open(self.fund_file, "r+", encoding="utf-8", newline="\n") as fh:
            fh.seek(0)
            fh.write(text)
            fh.truncate()

    def proposals(self) -> list[Proposal]:
        return [load_proposal(p) for p in self.load_fund()["proposals"]]

    def proposal(self, pid: int) -> Proposal:
        for p in self.proposals():
            if p.id == pid:
                return p
        raise Failed(f"P{pid} is not published in {self.fund_file} (run: propose --draft {pid})")

    def slugs(self) -> list[str]:
        return [c["slug"] for c in self.load_fund()["campaigns"]]

    def campaign(self, slug: str, address: str | None = None) -> Campaign:
        for c in self.load_fund()["campaigns"]:
            if c["slug"] == slug:
                addr = address or (c["address"] if c.get("address", "auto") != "auto" else self.watch.new_address())
                return Campaign(slug, c["title_kk"], c["title_ru"], c["title_en"], addr, c.get("goal_zat", 0), "")
        raise Failed(f"campaign {slug!r} is not in {self.fund_file}")

    # --- chain helpers ---------------------------------------------------------------------

    def tip(self) -> int:
        return self.watch.tip_height()

    def ledger(self) -> list[LedgerTx]:
        return self.watch.list_transactions()

    def wait_seen(self, txid: str, direction: str, confirmations: int = 1) -> LedgerTx:
        """Until the WATCH-ONLY wallet shows the tx mined with enough confirmations."""
        if self.mine:
            self.mine(confirmations)
        t0 = time.monotonic()
        while True:
            for t in self.ledger():
                if t.txid == txid and t.direction == direction and t.block_height and \
                        t.confirmations >= confirmations:
                    self.out(f"  watch-only wallet: {direction} {txid[:16]}.. mined at {t.block_height}, "
                             f"{t.amount_zat} zat, memo {t.memo_raw!r}")
                    return t
            if time.monotonic() - t0 > self.timeout:
                raise Failed(f"{txid} not seen by the watch-only wallet as '{direction}' in {self.timeout:.0f} s")
            self.sleep(self.poll)

    def send(self, wallet: str, address: str, amount_zat: int, memo: str) -> str:
        if len(memo.encode("utf-8")) > MEMO_MAX_BYTES:
            raise Failed(f"memo is {len(memo.encode('utf-8'))} bytes; the limit is {MEMO_MAX_BYTES}")
        try:
            return send_with_memo(self.rpcs[wallet], address, amount_zat, memo)
        except ZecdError as e:
            hint = ""
            if "nsufficient" in str(e):
                hint = (" (new coins need about 10 blocks before zecd spends them; "
                        "check with: live.py status)")
            raise Failed(f"{wallet} send failed: {e}{hint}") from None

    def check_link(self, uri: str, memo: str) -> tuple[str, int]:
        """The link must parse, carry exactly ``memo`` and suit Zodl/Zingo; returns (address, zat)."""
        [p] = parse_uri(uri)
        if p.memo_text != memo:
            raise Failed(f"payment link memo {p.memo_text!r} differs from {memo!r}")
        if not p.amount_zat:
            raise Failed("payment link has no amount")
        for issue in wallet_compat_issues(uri):
            if self.net.name == "testnet":
                raise Failed(f"payment link not wallet compatible: {issue}")
            self.out(f"  note: {issue}")
        return p.address, p.amount_zat

    def api_call(self, method: str, path: str, body: Any = None, *, retry_on: tuple[str, ...] = ()) -> Any:
        """Call the app; retry while it has not synced yet (404 / listed details)."""
        t0 = time.monotonic()
        while True:
            status, doc = self.api.get(path) if method == "GET" else self.api.post(path, body)
            detail = doc.get("detail") if isinstance(doc, dict) else None
            if status == 200:
                return doc
            if (status == 404 or detail in retry_on) and time.monotonic() - t0 < self.timeout:
                self.sleep(min(self.poll, 5))
                continue
            raise Failed(f"API {method} {path}: {status} {doc}")

    # --- commands --------------------------------------------------------------------------

    def cmd_status(self, a: argparse.Namespace) -> int:
        self.out(f"net {self.net.name}, fund file {self.fund_file.name}")
        w = self.rpcs["watch"]
        try:
            bc = w.call("getblockchaininfo")
            wi = w.call("getwalletinfo")
        except ZecdError as e:
            raise Failed(f"watch wallet: {e}") from None
        self.out(f"chain {bc.get('chain')}: tip {bc.get('blocks')}, headers {bc.get('headers')}, "
                 f"initial download {bc.get('initialblockdownload')}, "
                 f"progress {float(bc.get('verificationprogress') or 0):.4f}, consensus {bc.get('consensus', {}).get('chaintip')}")
        bt = measure_block_time(w)
        if bt:
            per, n = bt
            self.out(f"block time {per:.1f} s (last {n} blocks) -> {DEFAULT_HOURS:g} h = "
                     f"{math.ceil(DEFAULT_HOURS * 3600 / per)} blocks")
        else:
            self.out("block time: not measurable from this wallet's headers")
        self.out(f"{'wallet':6} {'height':>8} {'spend keys':>10} {'confirmed ZEC':>14} {'incl. pending':>14}  notes")
        for name in ("fund", "donor", "watch"):
            r = self.rpcs.get(name)
            try:
                h = int(r.call("getblockcount"))
                info = r.call("getwalletinfo")
                b1 = to_zat(r.call("getbalance", "*", 1))
                b0 = to_zat(r.call("getbalance", "*", 0))
                s = info.get("scanning")
                prog = s.get("progress") if isinstance(s, dict) else s
                note = f"scan {float(prog):.4f}" if prog not in (None, False) else "synced"
                self.out(f"{name:6} {h:>8} {str(bool(info.get('private_keys_enabled'))):>10} {zec(b1):>14} "
                         f"{zec(b0):>14}  {note}, txcount {info.get('txcount')}")
            except (ZecdError, AttributeError) as e:
                self.out(f"{name:6} unreachable: {e}")
        if wi.get("private_keys_enabled"):
            self.out("WARNING the watch wallet holds spending keys; it must be watch-only")
        tip = int(bc.get("blocks") or 0)
        props = self.proposals()
        if props:
            res = tally_all(props, self.ledger(), tip)
            for p in props:
                r = res[p.id]
                self.out(f"P{p.id} {p.campaign_slug}: {r.status}, deadline {p.deadline_height} "
                         f"({r.blocks_left} blocks left), yes {r.yes_zat} no {r.no_zat}, "
                         f"anchor {'yes' if r.anchor else 'no'}" + (f", flags {r.flags}" if r.flags else ""))
        else:
            drafts = [d.get("id") for d in self.load_fund().get("drafts", [])]
            self.out(f"no published proposals; drafts {drafts}")
        if self.api is not None:
            try:
                st, h = self.api.get("/api/health")
                self.out(f"API: {st} tip {h.get('tip_height')} chain {h.get('chain')} error {h.get('error')}")
            except Failed:
                self.out(f"API: not reachable at {getattr(self.api, 'base', '?')} "
                         "(start the app: docker compose up -d in the repository root)")
        st = self.load_state()
        if st["donors"] or st["steps"]:
            self.out(f"this run: donors {sorted(st['donors'])}, {len(st['steps'])} transactions")
        return 0

    def cmd_donate(self, a: argparse.Namespace) -> int:
        st = self.load_state()
        if a.donor in st["donors"]:
            raise Refused(f"donor {a.donor!r} already donated in this run; use another --donor label")
        slug = a.slug or self.slugs()[0]
        amount = parse_zec_amount(a.amount)
        if self.api is not None:
            req = self.api_call("POST", f"/api/campaigns/{slug}/request", {"amount_zat": amount, "note": a.note})
        else:
            req = create_payment_request(self.campaign(slug), amount, text=a.note,
                                         network=self.net.address_network).to_dict()
        seed, code, memo = req["vote_key"], req["donor_code"], req["memo"]
        pm = parse_memo(memo)
        if pm.kind != "donation" or pm.campaign_slug != slug or pm.donor_code != code:
            raise Failed(f"donation memo does not parse back: {memo!r}")
        if not seed or votekey.donor_code_for_seed(seed) != code:
            raise Failed("donor code is not derived from the returned vote key seed")
        addr, zat = self.check_link(req["uri"], memo)
        if zat != amount:
            raise Failed(f"link asks {zat} zat, wanted {amount}")
        self.out(f"donor {a.donor}: {zec(zat)} ZEC to {slug}, memo {memo!r}")
        txid = self.send("donor", addr, zat, memo)
        st["donors"][a.donor] = {"seed": seed, "code": code, "slug": slug}
        self.save_state(st)
        self.add_step("donation", txid, zat, memo, donor=a.donor)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def cmd_propose(self, a: argparse.Namespace) -> int:
        doc = self.load_fund()
        draft = next((d for d in doc.get("drafts", []) if d.get("id") == a.draft), None)
        if draft is None:
            raise Failed(f"no draft with id {a.draft} in {self.fund_file}")
        pid = int(draft["id"])
        ledger = self.ledger()
        if any(p.get("id") == pid for p in doc["proposals"]):
            if any(k[1] == pid for k in anchors(ledger)):
                raise Refused(f"P{pid} is already published and anchored on chain")
            if not a.replace:
                raise Refused(f"P{pid} is already in {self.fund_file.name} (not anchored yet): add --replace")
        tip = self.tip()
        if a.blocks:
            blocks = a.blocks
            how = f"{blocks} blocks (given)"
        else:
            bt = measure_block_time(self.rpcs["watch"])
            if not bt:
                raise Failed("cannot measure the block time from this wallet: pass --blocks N")
            per, n = bt
            blocks = max(10, math.ceil(a.hours * 3600 / per))
            how = f"{a.hours:g} h at {per:.1f} s/block (measured over {n} blocks) = {blocks} blocks"
        entry = {k: v for k, v in draft.items() if k not in ("deadline_blocks",)}
        entry["deadline_height"] = tip + blocks
        entry["created_at"] = utc_now()
        prop = load_proposal(entry)
        digest = proposal_digest(prop)
        memo = anchor_memo(prop.campaign_slug, prop.id, digest)
        pm = parse_memo(memo)
        if pm.kind != "anchor" or pm.proposal_id != pid or pm.text != digest:
            raise Failed(f"anchor memo does not parse back: {memo!r}")
        self.out(f"P{pid} {prop.campaign_slug} '{prop.title_en}' {zec(prop.amount_zat)} ZEC to {prop.recipient}")
        self.out(f"  tip {tip}, deadline {prop.deadline_height}: {how}")
        self.out(f"  sha256 {digest}")
        self.out(f"  anchor memo {memo!r}")
        if a.dry_run:
            self.out("  dry run: nothing sent, fund file unchanged")
            return 0
        to = str(self.rpcs["fund"].call("getnewaddress", "", "orchard"))  # the fund's own address
        txid = self.send("fund", to, ANCHOR_ZAT, memo)
        doc["proposals"] = [p for p in doc["proposals"] if p.get("id") != pid] + [entry]
        self.write_fund(doc)
        self.add_step("anchor", txid, 0, memo, proposal=pid, deadline_height=prop.deadline_height)
        self.out(f"  txid {txid}; {self.fund_file.name} now publishes P{pid} (the app reloads it)")
        if not a.no_wait:
            self.wait_seen(txid, "out")
        return 0

    def cmd_vote(self, a: argparse.Namespace) -> int:
        st = self.load_state()
        d = st["donors"].get(a.donor)
        if d is None:
            raise Failed(f"unknown donor {a.donor!r}; donate first")
        seed, code = d["seed"], d["code"]
        p = self.proposal(a.proposal)
        if self.api is not None:
            t0 = time.monotonic()
            while True:  # the app must have synced the donation before it gives the code weight
                info = self.api_call("POST", "/api/voting", {"donor_code": code})
                if info["weights"].get(p.campaign_slug, 0) > 0 or time.monotonic() - t0 > self.timeout:
                    break
                self.sleep(min(self.poll, 5))
            level = int(info["next_level"])
            key = votekey.key_at(seed, level)
            v = self.api_call("POST", f"/api/proposals/{p.id}/vote",
                              {"choice": a.choice, "vote_key": key, "level": level},
                              retry_on=("no_weight",))
        else:
            ledger = self.ledger()
            level = key_levels(ledger).get(code, -1) + 1
            key = votekey.key_at(seed, level)
            try:
                v = build_vote(p, self.campaign(p.campaign_slug), ledger, self.tip(), a.choice,
                               vote_key=key, level=level).to_dict()
            except VoteError as e:
                raise Refused(f"vote refused: {e}") from None
        memo = v["memo"]
        pm = parse_memo(memo)
        if (pm.kind != "vote" or pm.proposal_id != p.id or pm.donor_code != code or pm.choice != a.choice
                or pm.vote_level != level or not votekey.verify(pm.vote_key, pm.vote_level, code)):
            raise Failed(f"vote memo does not verify: {memo!r}")
        addr, zat = self.check_link(v["uri"], memo)
        if zat != VOTE_AMOUNT_ZAT:
            raise Failed(f"vote link asks {zat} zat, expected {VOTE_AMOUNT_ZAT}")
        self.out(f"donor {a.donor} ({code}) votes {a.choice} on P{p.id} with key level {level}, "
                 f"weight {v.get('weight_zat')} zat")
        txid = self.send("donor", addr, zat, memo)
        self.add_step("vote", txid, zat, memo, donor=a.donor, proposal=p.id)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def cmd_spend(self, a: argparse.Namespace) -> int:
        p = self.proposal(a.proposal)
        tip = self.tip()
        r = tally_all(self.proposals(), self.ledger(), tip)[p.id]
        quorum_ok = r.yes_zat + r.no_zat >= r.quorum_zat
        self.out(f"P{p.id} at tip {tip}: {r.status}, yes {r.yes_zat} no {r.no_zat}, quorum "
                 f"{r.quorum_zat} ({'met' if quorum_ok else 'NOT met'}), finalized {r.finalized}, "
                 f"anchor {'matches' if r.anchor and r.anchor['matches'] else 'missing/mismatch'}")
        problems = []
        if r.status != "approved":
            problems.append(f"status is {r.status}" + (f" ({r.blocks_left} blocks to the deadline)"
                                                       if r.status == "open" else ""))
        if not quorum_ok:
            problems.append("quorum not met")
        if r.status == "approved" and not r.finalized:
            final_at = p.deadline_height + FINALITY_DEPTH
            problems.append(f"result not final until height {final_at} ({final_at - tip} blocks): "
                            "a reorg could still change it, and the tally flags such a spend before_finality")
        if self.api is not None:
            try:
                api_t = self.api_call("GET", f"/api/proposals/{p.id}")
                if api_t["status"] != r.status:
                    problems.append(f"the app says {api_t['status']} (at its tip {api_t['tip_height']})")
            except Failed as e:
                self.out(f"  note: {e}")
        amount = a.amount_zat if a.amount_zat else p.amount_zat - r.spent_zat - FEE_RESERVE_ZAT
        if amount <= 0 or r.spent_zat + amount + 10_000 > p.amount_zat:
            problems.append(f"{amount} zat + fee would exceed the approved {p.amount_zat} zat "
                            f"({r.spent_zat} already spent)")
        if problems:
            if not a.force:
                raise Refused("spend refused: " + "; ".join(problems) + " (--force overrides)")
            self.out("  --force: spending anyway: " + "; ".join(problems))
        to = a.to or str(self.rpcs["donor"].call("getnewaddress", "", "orchard"))
        memo = spend_memo(p.campaign_slug, a.receipt, proposal_id=p.id)
        pm = parse_memo(memo)
        if pm.kind != "spend" or pm.proposal_id != p.id:
            raise Failed(f"spend memo does not parse back: {memo!r}")
        self.out(f"fund -> {to[:24]}.. {zec(amount)} ZEC, memo {memo!r}")
        txid = self.send("fund", to, amount, memo)
        self.add_step("spend", txid, amount, memo, proposal=p.id)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "out")
        return 0

    def audit_once(self) -> tuple[list[tuple[str, bool, str]], int]:
        api = self.api
        _, health = api.get("/api/health")
        at = int(health.get("tip_height") or 0)
        _, camps = api.get("/api/campaigns")
        _, tallies = api.get("/api/proposals")
        _, health2 = api.get("/api/health")
        if int(health2.get("tip_height") or 0) != at:
            raise _Moved()
        ledger_all = self.ledger()
        # the chain as the app saw it: rows above its tip are not confirmed yet
        ledger = []
        for t in ledger_all:
            if t.block_height is not None and t.block_height <= at:
                ledger.append(LedgerTx(**{**t.to_dict(), "confirmations": at - t.block_height + 1}))
            else:
                ledger.append(LedgerTx(**{**t.to_dict(), "block_height": None, "confirmations": 0}))
        checks: list[tuple[str, bool, str]] = []
        known = {c["campaign"]["slug"] for c in camps}
        for c in camps:
            slug = c["campaign"]["slug"]
            raised = spent = 0
            for t in ledger:
                if t.block_height is None or parse_memo(t.memo_raw).campaign_slug != slug:
                    continue
                if t.direction == "in":
                    raised += t.amount_zat
                else:
                    spent += t.amount_zat
            mine_ = (raised, spent, raised - spent)
            theirs = (c["raised_zat"], c["spent_zat"], c["balance_zat"])
            checks.append((f"{slug}: raised/spent/balance", mine_ == theirs, f"watch {mine_} app {theirs}"))
        unknown = sum(t.amount_zat * (1 if t.direction == "in" else -1) for t in ledger
                      if t.block_height is not None and parse_memo(t.memo_raw).campaign_slug not in known)
        props = [load_proposal(t["proposal"]) for t in tallies]
        fund_digests = {p.id: proposal_digest(p) for p in self.proposals()}
        mine_t = tally_all(props, ledger, at)
        for t in tallies:
            pid = t["proposal"]["id"]
            r = mine_t[pid]
            ok_digest = fund_digests.get(pid) == t["proposal"]["digest"] == proposal_digest(r.proposal)
            checks.append((f"P{pid}: text = {self.fund_file.name}", ok_digest, t["proposal"]["digest"][:16]))
            a = (r.status, r.yes_zat, r.no_zat, r.yes_voters, r.no_voters, r.spent_zat, sorted(r.flags),
                 (r.anchor or {}).get("txid"))
            b = (t["status"], t["yes_zat"], t["no_zat"], t["yes_voters"], t["no_voters"], t["spent_zat"],
                 sorted(t["flags"]), (t.get("anchor") or {}).get("txid"))
            checks.append((f"P{pid}: tally", a == b, f"{a[0]} yes {a[1]} no {a[2]} spent {a[5]} flags {a[6]}"
                           + ("" if a == b else f" | app {b}")))
        # the whole fund: confirmed in - out at the wallet's own tip = the watch-only balance
        wtip = self.tip()
        rows = [t for t in self.ledger()]
        pending = [t for t in rows if not t.block_height]
        if pending:
            checks.append(("fund balance = watch-only wallet", True, f"skipped: {len(pending)} unmined tx"))
        else:
            bal = sum(t.amount_zat * (1 if t.direction == "in" else -1) for t in rows if t.block_height <= wtip)
            wb = self.watch.balance_zat(minconf=1)
            checks.append(("fund balance = watch-only wallet", bal == wb, f"ledger {bal} wallet {wb}"))
        if unknown:
            checks.append(("rows outside known campaigns", True, f"net {unknown} zat (counted in the fund only)"))
        return checks, at

    def cmd_audit(self, a: argparse.Namespace) -> int:
        if self.api is None:
            raise Failed("audit compares with the app: pass --api URL")
        for _ in range(5):
            try:
                checks, at = self.audit_once()
                break
            except _Moved:
                self.sleep(2)
        else:
            raise Failed("the app kept syncing during the audit; try again")
        self.out(f"audit at the app's tip {at}: watch-only wallet recount vs the app")
        ok = True
        for name, good, detail in checks:
            self.out(f"  {'PASS' if good else 'FAIL'} {name}: {detail}")
            ok = ok and good
        self.out("AUDIT PASS" if ok else "AUDIT FAIL")
        return 0 if ok else 1

    def cmd_record(self, a: argparse.Namespace) -> int:
        st = self.load_state()
        todo = [s for s in st["steps"] if not s.get("recorded")]
        if not todo:
            self.out("nothing new to record")
            return 0
        heights = {(t.txid): t.block_height for t in self.ledger()}
        lines = []
        if not self.record_file.exists():
            lines += ["# Live run", "",
                      "Transactions of the live scenario (`infra/live.py`), as the fund's watch-only wallet "
                      "sees them. Amounts in ZEC; memos are what the fund's viewing key decrypts.", ""]
        lines += [f"## {self.net.name}, recorded {utc_now()}", ""]
        if a.note:
            lines += [a.note, ""]
        lines += ["| step | txid | height | ZEC | memo |", "|---|---|---|---|---|"]
        for s in todo:
            link = (f"[`{s['txid'][:16]}…`]({self.net.explorer.format(txid=s['txid'])})" if self.net.explorer
                    else f"`{s['txid'][:16]}…`")
            memo = s["memo"].replace("|", "\\|")
            lines.append(f"| {s['step']} | {link} | {heights.get(s['txid']) or 'pending'} | "
                         f"{zec(s['amount_zat']) if s['amount_zat'] else 'fee only'} | `{memo}` |")
        props = self.proposals()
        if props:
            tip = self.tip()
            res = tally_all(props, self.ledger(), tip)
            lines += ["", f"Tally at height {tip}:", ""]
            for p in props:
                r = res[p.id]
                lines.append(f"- P{p.id} `{p.campaign_slug}`: **{r.status}**, yes {zec(r.yes_zat)} / "
                             f"no {zec(r.no_zat)} ZEC, spent {zec(r.spent_zat)} of {zec(p.amount_zat)}, "
                             f"deadline {p.deadline_height}, anchor "
                             + (f"`{r.anchor['txid'][:16]}…`" if r.anchor else "none")
                             + (f", flags {', '.join(r.flags)}" if r.flags else ""))
        lines.append("")
        self.record_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.record_file, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        for s in todo:
            s["recorded"] = True
        self.save_state(st)
        self.out(f"recorded {len(todo)} transactions in {self.record_file}")
        return 0

    def cmd_mine(self, a: argparse.Namespace) -> int:
        if not self.mine:
            raise Refused("mine works on regtest only")
        self.mine(a.blocks)
        self.out(f"mined {a.blocks} blocks")
        return 0


class _Moved(Exception):
    pass


# --- CLI -----------------------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python infra/live.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--net", choices=sorted(NETS), default="testnet")
    ap.add_argument("--api", default=os.environ.get("LIVE_API", "http://127.0.0.1:8000"),
                    help="the running app; 'none' builds memos and links locally with core")
    ap.add_argument("--fund-file", type=Path, default=None)
    ap.add_argument("--state", type=Path, default=None)
    ap.add_argument("--record-file", type=Path, default=ROOT / "docs" / "LIVE_RUN.md")
    ap.add_argument("--timeout", type=float, default=1800.0, help="seconds to wait for a confirmation")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="tip, sync state, balances, measured block time, proposals")
    d = sub.add_parser("donate", help="donor -> fund with an AQ1 donation memo")
    d.add_argument("--donor", required=True, help="label for this donor in the run (A, B, ...)")
    d.add_argument("--amount", required=True, help="ZEC, e.g. 0.2")
    d.add_argument("--slug", default=None, help="campaign (default: the first in the fund file)")
    d.add_argument("--note", default="", help="short text in the memo")
    d.add_argument("--no-wait", action="store_true")
    p = sub.add_parser("propose", help="publish a draft proposal and anchor it on chain")
    p.add_argument("--draft", type=int, required=True, help="id of a draft in the fund file")
    p.add_argument("--hours", type=float, default=DEFAULT_HOURS, help="voting time (block time is measured)")
    p.add_argument("--blocks", type=int, default=None, help="voting time in blocks (overrides --hours)")
    p.add_argument("--replace", action="store_true", help="re-publish a proposal that is not anchored yet")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-wait", action="store_true")
    v = sub.add_parser("vote", help="vote with the donor's next vote key")
    v.add_argument("--donor", required=True)
    v.add_argument("--proposal", type=int, required=True)
    v.add_argument("--choice", choices=("yes", "no"), required=True)
    v.add_argument("--no-wait", action="store_true")
    s = sub.add_parser("spend", help="fund -> recipient under an approved, final proposal")
    s.add_argument("--proposal", type=int, required=True)
    s.add_argument("--receipt", required=True, help="receipt text for the memo")
    s.add_argument("--to", default=None, help="recipient address (default: a fresh donor-wallet address)")
    s.add_argument("--amount-zat", type=int, default=None,
                   help=f"default: proposal amount - already spent - {FEE_RESERVE_ZAT} zat fee reserve")
    s.add_argument("--force", action="store_true", help="spend even if the tally does not approve it")
    s.add_argument("--no-wait", action="store_true")
    sub.add_parser("audit", help="recount from the watch-only wallet and compare with the app")
    r = sub.add_parser("record", help="append this run's txids and explorer links to docs/LIVE_RUN.md")
    r.add_argument("--note", default="")
    m = sub.add_parser("mine", help="regtest only: mine N blocks")
    m.add_argument("blocks", type=int)
    return ap


def build_live(a: argparse.Namespace) -> Live:
    net = NETS[a.net]
    rpcs = {name: ZecdRpc(f"http://127.0.0.1:{port}/", "zec", resolve_password(net, name), timeout=120)
            for name, port in net.ports.items()}
    fund_file = a.fund_file or (ROOT / "infra" / "fund.json" if net.name == "testnet"
                                else ROOT / "infra" / "secrets" / f"live-{net.name}.fund.json")
    state = a.state or ROOT / "infra" / "secrets" / f"live-{net.name}.json"
    api = None if str(a.api).lower() == "none" else Api(a.api)
    return Live(rpcs, net, fund_file=fund_file, state_file=state, record_file=a.record_file, api=api,
                mine=zebra_miner(net.zebra_url) if net.zebra_url else None,
                poll=2.0 if net.zebra_url else 15.0, timeout=a.timeout)


def main(argv: list[str] | None = None, live: Live | None = None) -> int:
    a = parser().parse_args(argv)
    out = live.out if live else print
    try:
        live = live or build_live(a)
        return getattr(live, f"cmd_{a.cmd}")(a)
    except Refused as e:
        out(f"REFUSED {e}")
        return 2
    except (Failed, ZecdError, ValueError) as e:  # ValueError: MemoError, Zip321Error, bad JSON
        out(f"FAILED {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
