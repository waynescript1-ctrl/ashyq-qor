"""The live scenario on the zecd wallets, one step per command.

    python infra/live.py status                                   # tip, sync, balances, block time
    python infra/live.py donate --donor A --amount 0.2            # donor -> fund, AQ1 donation memo
    python infra/live.py propose --draft 1                        # publish P1, deadline ~2 h ahead,
                                                                  #   anchor memo from the fund
    python infra/live.py vote --donor A --proposal 1 --choice yes # vote memo with the next vote key
    python infra/live.py spend --proposal 1 --receipt "invoice 12" # only once P1 is approved and final
    python infra/live.py frost-keygen --dir infra/secrets/frost --campaign klub-r6   # 2-of-3 treasurers, once
    python infra/live.py frost-sign --proposal 7 --signers 1,2 --dir infra/secrets/frost --out A.json
    python infra/live.py spend --proposal 7 --receipt "..." --frost A.json   # refused without a valid authorization
    python infra/live.py veto --proposal 3 --reason "..."        # fund -> itself, AQ1|slug|VETO|P3|<sha256>
    python infra/live.py report --proposal 2 --milestone 1 --report "..."  # AQ1|slug|RPT|P2|M1|<sha256>
    python infra/live.py vote --donor C --proposal 6 --choice yes --force   # a vote the tally will not count
                                                                  #   (late, no_weight, wrong_campaign, ...)
    python infra/live.py replay --txid <vote txid> --force        # the same vote memo again: stale_key
    python infra/live.py votes --proposal 6                       # each vote memo with its tally status
    python infra/live.py vcommit --donor A --proposal 5 --choice yes   # secret_ballot: sealed vote, salt kept
    python infra/live.py vreveal --donor A --proposal 5           # ... opened after the deadline
    python infra/live.py member --label R1                        # committee member: key chain, prints its code
    python infra/live.py draw --proposal 4                        # review_draw: reviewers from the block hash
    python infra/live.py rcommit --member R1 --proposal 4 --opinion approve   # sealed opinion: commitment
    python infra/live.py rreveal --member R1 --proposal 4         # ... opened after the commit phase
    python infra/live.py dispute --donor B --proposal 4 --reason not_delivered  # dispute_window: DISPUTE memo
    python infra/live.py resolve --member R1 --proposal 4 --decision uphold --proof R.mor-proof.json \
        --mor-proof R.mor-proof.json --mor-seals seals.json       # RESOLVE naming the sealed reasoning
    python infra/live.py audit                                    # watch-only recount vs the API
    python infra/live.py record                                   # txids + explorer links -> docs/LIVE_RUN.md
    python infra/live.py run --phase 1                            # resumable: fund, donate, anchor, vote; prints the spend height
    python infra/live.py run --phase 2 [--wait]                   # spend at/after that height, audit, write docs/LIVE_RUN.md
    python infra/live.py run --dry-run                            # both phases on fake wallets, no network

Global options (before the command): ``--net testnet|regtest`` (ports and network, default testnet),
``--api URL`` (the running app, default http://127.0.0.1:8000; ``none`` builds memos locally),
``--wallet-set run2`` (a fresh fund: docs/LIVE_RUN_2_PLAN.md), ``--fund-file`` (default infra/fund.json), ``--state`` (default infra/secrets/live-<net>.json:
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
import dataclasses
import json
import math
import os
import shutil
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
    Zip1016Rule,
    anchors,
    build_vote,
    key_levels,
    load_proposal,
    proposal_digest,
    reports,
    tally_all,
    vetoes,
)
from core.memo import MEMO_MAX_BYTES, anchor_memo, parse_memo, report_memo, spend_memo, veto_memo  # noqa: E402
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


# Wallet sets: run1 is the original fund (its viewing key holds run 1 and the aborted attempt, so the audit
# flags them for good); run2 is a fresh fund + fresh watch-only wallet, the donor wallet is shared.
WALLET_SETS = {
    "run1": {"ports": None, "fund_file": "infra/fund.json", "state": None, "ufvk": "infra/fund.ufvk.txt",
             "secrets": ("fund", "donor")},
    "run2": {"ports": {"fund": 18262, "donor": 18242, "watch": 18272}, "fund_file": "infra/fund2.json",
             "state": "infra/secrets/live3-testnet.json", "ufvk": "infra/fund2.ufvk.txt",
             "secrets": ("fund2", "donor")},
}


def net_for(name: str, wallet_set: str = "run1") -> Net:
    ports = WALLET_SETS[wallet_set]["ports"]
    net = NETS[name]
    if ports and name == "testnet":
        return dataclasses.replace(net, ports=dict(ports))
    return net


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


def parse_zip1016(value: str | None) -> Zip1016Rule | None:
    """``QUORUM_ZAT:REVIEW_UNTIL`` (as ``python -m tools quarterly --zip1016``) -> the rule, or None."""
    if not value:
        return None
    try:
        q, rv = (int(x) for x in str(value).split(":"))
    except ValueError:
        raise Refused(f"--zip1016 must be QUORUM_ZAT:REVIEW_UNTIL, got {value!r}") from None
    if q < 0 or rv < 0:
        raise Refused("--zip1016 values must not be negative")
    return Zip1016Rule(quorum_zat=q, review_until=rv)


def text_digest(text: str) -> str:
    """sha256 hex of a published text (veto reason, milestone report), as the VETO / RPT memos pin it."""
    import hashlib

    if not text or not text.strip():
        raise Refused("the text is empty: publish a reason or report and pin its hash")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def propose_hint(doc: dict[str, Any], pid: int, fund_name: str) -> str:
    """Why P<pid> is refused and which command to run instead (the next free draft, or --replace)."""
    taken = {p.get("id") for p in doc.get("proposals", [])}
    free = next((d["id"] for d in doc.get("drafts", []) if d.get("id") not in taken), None)
    msg = (f"P{pid} is already in {fund_name} but not anchored on chain yet. Next command: "
           f"python infra/live.py propose --draft {pid} --replace  (re-publishes P{pid} with a new deadline "
           "and sends a new anchor)")
    if free is not None:
        msg += (f"; or, to keep P{pid} as it is, publish another draft: "
                f"python infra/live.py propose --draft {free}")
    return msg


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
                 poll: float = 15.0, timeout: float = 1800.0, faucet: Any = None,
                 numbers_root: Path | None = None, fund_template: Path | None = None,
                 external_verify: Callable[[], tuple[int, str]] | None = None):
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
        self.faucet = faucet  # Faucet or None
        self.numbers_root = numbers_root  # repo root whose README marks phase 2 updates
        self.fund_template = fund_template  # read-only source of the run's fund file copy
        self.external_verify = external_verify  # () -> (exit code, text) of `python -m tools verify`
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
            res = tally_all(props, self.ledger(), tip, ballot_rules=self.ballot_rules())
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
        if getattr(a, "link_out", None):
            Path(a.link_out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.link_out).write_text(req["uri"] + "\n", encoding="utf-8")
            self.out(f"  link {req['uri']} -> {a.link_out}")
        if getattr(a, "guard", None):
            self.guard_link(req["uri"], Path(a.guard), getattr(a, "link_out", None))
        self.out(f"donor {a.donor}: {zec(zat)} ZEC to {slug}, memo {memo!r}")
        txid = self.send("donor", addr, zat, memo)
        st["donors"][a.donor] = {"seed": seed, "code": code, "slug": slug}
        self.save_state(st)
        self.add_step("donation", txid, zat, memo, donor=a.donor)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def guard_link(self, uri: str, policy: Path, link_out: str | None) -> None:
        """The donor's side, before paying: zip321-kit's ``guard`` (a separate project, found next to this
        repository or in $ZIP321_KIT_DIR) must ALLOW the link under the donor's policy; DENY or no kit refuses."""
        from tools.path import find_sibling

        kit = find_sibling("zip321-kit", "zip321/guard.py", "ZIP321_KIT_DIR")
        if kit is None:
            raise Refused("--guard: zip321-kit not found (put it next to this repository or set ZIP321_KIT_DIR)")
        env = {**os.environ, "PYTHONPATH": str(kit), "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, "-m", "zip321", "guard", uri, "--policy", str(Path(policy).resolve()),
                            "--dry-run", "--json"], cwd=kit, env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        try:
            verdict = json.loads(r.stdout)
        except ValueError:
            raise Refused(f"--guard: zip321 guard gave no verdict (exit {r.returncode}): {r.stderr.strip()[:200]}") from None
        if link_out:
            Path(str(link_out) + ".guard.json").write_text(json.dumps(verdict, indent=1, ensure_ascii=False) + "\n",
                                                          encoding="utf-8")
        reasons = [x.get("code") if isinstance(x, dict) else x for x in verdict.get("reasons", [])]
        self.out(f"  zip321 guard: {verdict.get('verdict')} (exit {r.returncode})"
                 + (f", reasons {reasons}" if reasons else ""))
        if r.returncode != 0 or verdict.get("verdict") != "ALLOW":
            raise Refused(f"zip321 guard did not allow the link: {reasons}")

    def cmd_propose(self, a: argparse.Namespace) -> int:
        doc = self.load_fund()
        draft = next((d for d in doc.get("drafts", []) if d.get("id") == a.draft), None)
        if draft is None:
            raise Failed(f"no draft with id {a.draft} in {self.fund_file}")
        pid = int(draft["id"])
        ledger = self.ledger()
        # The chain is the record: an id anchored before (even if the fund file was reset since)
        # is taken. A second anchor would be ignored and flagged anchor_mismatch.
        if any(k[1] == pid for k in anchors(ledger)):
            raise Refused(f"P{pid} is already anchored on chain: give the draft a new id")
        if any(p.get("id") == pid for p in doc["proposals"]):
            if not a.replace:
                raise Refused(propose_hint(doc, pid, self.fund_file.name))
        tip = self.tip()
        if getattr(a, "deadline_height", None):
            blocks = a.deadline_height - tip
            if blocks < 1:
                raise Refused(f"--deadline-height {a.deadline_height} is not above the tip {tip}")
            how = f"height {a.deadline_height} given ({blocks} blocks)"
        elif a.blocks:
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
        rule = None
        if getattr(a, "review_until", None) is not None or getattr(a, "quorum_zat", None) is not None:
            if a.review_until is None or a.quorum_zat is None:
                raise Refused("a zip1016 round needs both --review-until and --quorum-zat")
            if not tip < a.review_until < prop.deadline_height:
                raise Refused(f"--review-until {a.review_until} must be above the tip {tip} and below the "
                              f"deadline {prop.deadline_height}: votes mined at or below it do not count")
            rule = Zip1016Rule(quorum_zat=a.quorum_zat, review_until=a.review_until)
        digest = proposal_digest(prop)
        memo = anchor_memo(prop.campaign_slug, prop.id, digest)
        pm = parse_memo(memo)
        if pm.kind != "anchor" or pm.proposal_id != pid or pm.text != digest:
            raise Failed(f"anchor memo does not parse back: {memo!r}")
        self.out(f"P{pid} {prop.campaign_slug} '{prop.title_en}' {zec(prop.amount_zat)} ZEC to {prop.recipient}")
        self.out(f"  tip {tip}, deadline {prop.deadline_height}: {how}")
        self.out(f"  sha256 {digest}")
        if rule:
            self.out(f"  rule zip1016 on {prop.campaign_slug}: quorum {rule.quorum_zat} zat, votes count above "
                     f"height {rule.review_until} (public review), simple majority")
        self.out(f"  anchor memo {memo!r}")
        if a.dry_run:
            self.out("  dry run: nothing sent, fund file unchanged")
            return 0
        to = str(self.rpcs["fund"].call("getnewaddress", "", "orchard"))  # the fund's own address
        txid = self.send("fund", to, ANCHOR_ZAT, memo)
        doc["proposals"] = [p for p in doc["proposals"] if p.get("id") != pid] + [entry]
        self.write_fund(doc)
        extra = {"rule": rule.to_dict()} if rule else {}
        self.add_step("anchor", txid, 0, memo, proposal=pid, deadline_height=prop.deadline_height, **extra)
        self.out(f"  txid {txid}; {self.fund_file.name} now publishes P{pid} (the app reloads it)")
        if not a.no_wait:
            self.wait_seen(txid, "out")
        return 0

    def vote_problems(self, a: argparse.Namespace, ledger: list[LedgerTx], tip: int) -> tuple[list[str], dict]:
        """What the tally would do with this vote instead of counting it (the rules of core.governance), and the
        parts of the memo: ``(problems, {slug, pid, code, seed, key_seed, p})``. No problems: an ordinary vote."""
        from core.governance import weights

        seed, code = self.key_owner(a.donor)
        key_seed = seed
        problems: list[str] = []
        p = next((x for x in self.proposals() if x.id == a.proposal), None)
        slug = getattr(a, "slug", None) or (p.campaign_slug if p else self.load_state()["donors"].get(
            a.donor, {}).get("slug") or self.slugs()[0])
        if p is None:
            problems.append(f"P{a.proposal} is not published in {self.fund_file.name}: unknown_proposal, counted "
                            "nowhere, and its key level is used up")
        elif slug != p.campaign_slug:
            problems.append(f"the memo names campaign {slug!r} but P{p.id} is in {p.campaign_slug!r}: wrong_campaign")
        if getattr(a, "key_of", None):
            key_seed, other = self.key_owner(a.key_of)
            if other != code:
                problems.append(f"the key comes from {a.key_of}'s chain ({other}), not from {code}'s: bad_key")
        if not any(c == code for c in (pm.donor_code for t in ledger if t.direction == "in" and t.block_height
                                       for pm in [parse_memo(t.memo_raw)] if pm.kind == "donation")):
            problems.append(f"{a.donor} ({code}) never donated to this fund: no_weight")
        elif p is not None and slug == p.campaign_slug and \
                weights(ledger, p.campaign_slug, min(tip, p.deadline_height)).get(code, 0) <= 0:
            problems.append(f"{a.donor} ({code}) gave nothing to {p.campaign_slug}: no_weight")
        if p is not None and tip >= p.deadline_height:
            problems.append(f"voting on P{p.id} closed at block {p.deadline_height} (tip {tip}): a vote mined now is "
                            "late and does not count")
        return problems, {"slug": slug, "code": code, "seed": seed, "key_seed": key_seed, "p": p}

    def forced_vote(self, a: argparse.Namespace, problems: list[str], v: dict, ledger: list[LedgerTx]) -> int:
        """A vote memo the tally will not count, built by core.memo and sent anyway (``vote --force``): the hostile
        cases of docs/LIVE_RUN_5.md. A valid key raises the code's level like any vote; a bad key does not."""
        from core.memo import vote_memo

        code = v["code"]
        level = self.next_level(code, ledger)
        memo = vote_memo(v["slug"], a.proposal, code, a.choice, level, votekey.key_at(v["key_seed"], level))
        pm = parse_memo(memo)
        if pm.kind != "vote" or pm.proposal_id != a.proposal or pm.donor_code != code or pm.campaign_slug != v["slug"]:
            raise Failed(f"vote memo does not parse back: {memo!r}")
        good_key = votekey.verify(pm.vote_key, level, code)
        self.out(f"  --force: sending a vote the tally will not count: " + "; ".join(problems))
        self.out(f"{a.donor} ({code}) votes {a.choice} on P{a.proposal} in {v['slug']} with key level {level}"
                 + ("" if good_key else " (a key of another chain)"))
        addr = self.campaign(v["slug"]).address
        txid = self.send("donor", addr, VOTE_AMOUNT_ZAT, memo)
        st = self.load_state()
        if good_key:  # a verified key raises the code's level, counted or not: never reuse it
            st.setdefault("levels", {})[code] = max(level, int(st.get("levels", {}).get(code, -1)))
            self.save_state(st)
        self.add_step("vote", txid, VOTE_AMOUNT_ZAT, memo, donor=a.donor, proposal=a.proposal, code=code,
                      forced="; ".join(problems))
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def cmd_vote(self, a: argparse.Namespace) -> int:
        ledger, tip = self.ledger(), self.tip()
        problems, v = self.vote_problems(a, ledger, tip)
        if problems:
            if not a.force:
                raise Refused("vote refused: " + "; ".join(problems) + " (--force sends it anyway)")
            if v["p"] is None or v["p"].campaign_slug not in self.ballot_rules():
                return self.forced_vote(a, problems, v, ledger)
        st = self.load_state()
        d = st["donors"].get(a.donor)
        if d is None:
            raise Failed(f"unknown donor {a.donor!r}; donate first")
        seed, code = d["seed"], d["code"]
        p = self.proposal(a.proposal)
        if p.campaign_slug in self.ballot_rules():
            if not getattr(a, "force", False):
                raise Refused(f"campaign {p.campaign_slug!r} has secret_ballot: a plain vote shows its choice to the "
                              "fund's viewing key at once and is flagged unsealed, never counted; use vcommit, then "
                              "vreveal after the deadline (--force sends it anyway)")
            self.out("  --force: a plain vote under secret_ballot: it will be unsealed and not counted")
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

    def cmd_replay(self, a: argparse.Namespace) -> int:
        """Send a mined vote memo again, byte for byte, in a new transaction: what anyone who reads the memo can do.
        Its key level is not above the code's, so the tally marks the copy stale_key and keeps the original."""
        ledger = self.ledger()
        row = next((t for t in ledger if t.txid == a.txid and t.direction == "in"), None)
        if row is None:
            raise Failed(f"{a.txid} is not an incoming row of the fund's watch-only wallet")
        pm = parse_memo(row.memo_raw)
        if pm.kind != "vote":
            raise Refused(f"{a.txid[:16]}.. carries no vote memo ({pm.kind})")
        if not row.block_height:
            raise Refused(f"{a.txid[:16]}.. is not mined yet: a copy in the same block would cancel both")
        if not a.force:
            raise Refused(f"a copy of the vote memo of {a.txid[:16]}.. (level {pm.vote_level}) is stale_key: it counts "
                          "for no one and the original keeps its place (--force sends it anyway)")
        memo = row.memo_raw
        self.out(f"  --force: replaying the vote memo of {a.txid[:16]}.. (mined at {row.block_height}): {memo!r}")
        txid = self.send("donor", self.campaign(pm.campaign_slug).address, VOTE_AMOUNT_ZAT, memo)
        self.add_step("replay", txid, VOTE_AMOUNT_ZAT, memo, proposal=pm.proposal_id, code=pm.donor_code,
                      of=a.txid)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def cmd_votes(self, a: argparse.Namespace) -> int:
        """Every vote memo the fund received, with the status the tally gives it (core.governance), and votes that
        name a proposal the fund file does not publish (unknown_proposal: counted nowhere, the key level is used)."""
        ledger, tip = self.ledger(), self.tip()
        props = self.proposals()
        res = tally_all(props, ledger, tip, ballot_rules=self.ballot_rules())
        known = {p.id for p in props}
        voting = {p.campaign_slug for p in props}  # older runs' campaigns publish their proposals in their own files
        labels = {d["code"]: k for k, d in {**self.load_state()["donors"],
                                             **self.load_state().get("members", {})}.items()}
        for p in props:
            if a.proposal is not None and p.id != a.proposal:
                continue
            r = res[p.id]
            self.out(f"P{p.id} {p.campaign_slug}: {r.status}, deadline {p.deadline_height}, yes {r.yes_zat} no "
                     f"{r.no_zat}, eligible {r.eligible_zat}, quorum {r.quorum_zat}"
                     + (f", flags {r.flags}" if r.flags else ""))
            for v in sorted(r.votes, key=lambda x: (x.block_height or 0, x.txid)):
                self.out(f"  {v.txid[:16]}.. block {v.block_height} {v.donor_code} ({labels.get(v.donor_code, '?')}) "
                         f"L{v.level} {v.choice:7} weight {v.weight_zat:>7}  {v.status}")
        for t in sorted(ledger, key=lambda x: (x.block_height or 0, x.txid)):
            pm = parse_memo(t.memo_raw)
            if t.direction == "in" and pm.kind == "vote" and pm.proposal_id not in known and \
                    pm.campaign_slug in voting and (a.proposal is None or pm.proposal_id == a.proposal):
                ok = votekey.verify(pm.vote_key, pm.vote_level, pm.donor_code)
                self.out(f"  {t.txid[:16]}.. block {t.block_height} {pm.donor_code} ({labels.get(pm.donor_code, '?')}) "
                         f"L{pm.vote_level} {pm.choice:7} P{pm.proposal_id} {pm.campaign_slug}: unknown_proposal"
                         + (f", key level {pm.vote_level} used up" if ok else ", bad key"))
        return 0

    def cmd_spend(self, a: argparse.Namespace) -> int:
        p = self.proposal(a.proposal)
        tip = self.tip()
        rule = parse_zip1016(getattr(a, "zip1016", None))
        rules = {p.campaign_slug: rule} if rule else None
        ballots = self.ballot_rules()
        res = tally_all(self.proposals(), self.ledger(), tip, rules=rules, ballot_rules=ballots)
        r = res[p.id]
        quorum_ok = r.yes_zat + r.no_zat >= r.quorum_zat
        self.out(f"P{p.id} at tip {tip}: {r.status}, yes {r.yes_zat} no {r.no_zat}, quorum "
                 f"{r.quorum_zat} ({'met' if quorum_ok else 'NOT met'}), finalized {r.finalized}, "
                 f"anchor {'matches' if r.anchor and r.anchor['matches'] else 'missing/mismatch'}")
        problems = []
        if r.status != "approved":
            problems.append(f"status is {r.status}" + (f" ({r.blocks_left} blocks until the vote closes)"
                                                       if r.status == "open" else ""))
        if not quorum_ok:
            problems.append("quorum not met")
        if r.status == "approved" and not r.finalized:
            b = ballots.get(p.campaign_slug)
            final_at = p.deadline_height + (b.reveal_blocks if b else 0) + FINALITY_DEPTH
            problems.append(f"result not final until height {final_at} ({final_at - tip} blocks): "
                            "a reorg could still change it, and the tally flags such a spend before_finality")
        ms = getattr(a, "milestone", None)
        if ms is not None and not 1 <= ms <= len(p.milestones):
            problems.append(f"P{p.id} has no milestone M{ms} ({len(p.milestones)} in its anchored text)")
        if self.api is not None and rule is None:  # the app tallies with the default rules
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
        if ms is not None and 1 <= ms <= len(p.milestones):
            m = r.milestones[ms - 1]
            if m["spent_zat"] + amount > m["amount_zat"]:
                problems.append(f"{amount} zat would exceed milestone M{ms} ({m['amount_zat']} zat, "
                                f"{m['spent_zat']} already spent)")
        held = self.dispute_hold(p, a, self.ledger(), tip)
        if held:
            problems.append(held)
        if problems:
            if not a.force:
                raise Refused("spend refused: " + "; ".join(problems) + " (--force overrides)")
            self.out("  --force: spending anyway: " + "; ".join(problems))
        receipt, auth = a.receipt, self.frost_gate(a, p, res, r, amount, ms)
        if auth is not None:
            from core.frost_auth import auth_word

            receipt = f"{a.receipt} {auth_word(auth)}"
        to = a.to or str(self.rpcs["donor"].call("getnewaddress", "", "orchard"))
        memo = spend_memo(p.campaign_slug, receipt, proposal_id=p.id, milestone=ms)
        pm = parse_memo(memo)
        if pm.kind != "spend" or pm.proposal_id != p.id or (ms is not None and not pm.text.startswith(f"M{ms}|")):
            raise Failed(f"spend memo does not parse back: {memo!r}")
        self.out(f"fund -> {to[:24]}.. {zec(amount)} ZEC, memo {memo!r}")
        txid = self.send("fund", to, amount, memo)
        extra: dict[str, Any] = {"milestone": ms} if ms else {}
        if auth is not None:
            from core.frost_auth import auth_id

            doc = self.load_fund()  # the authorization is public: the audit checks the payout against it
            fr = doc["frost"]
            if all(auth_id(x) != auth_id(auth) for x in fr.setdefault("authorizations", [])):
                fr["authorizations"].append(auth)
                self.write_fund(doc)
            extra["frost"] = auth_id(auth)
        self.add_step("spend", txid, amount, memo, proposal=p.id, **extra)
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "out")
        return 0

    # --- FROST: a payout needs 2 of 3 treasurers (docs/FROST.md, docs/LIVE_RUN_6.md) -----------------------------

    def frost_record(self, slug: str | None = None) -> dict[str, Any] | None:
        """The fund file's public FROST record (group key, campaigns it covers, authorizations of the payouts), or
        None; with ``slug``, None unless the record covers that campaign."""
        fr = self.load_fund().get("frost")
        if not fr or (slug is not None and slug not in (fr.get("campaigns") or [])):
            return None
        return fr

    def frost_gate(self, a: argparse.Namespace, p: Proposal, res: dict[int, Any], r: Any, amount: int,
                   ms: int | None) -> dict[str, Any] | None:
        """When the fund's FROST record covers the campaign, the payout goes out only with a valid 2-of-3 authorization
        of exactly this payout (core.frost_auth.require_payout_authorization); ``--force`` does not override it. The
        on-chain spend is still signed by the fund's one wallet key: FROST gates it here, the chain does not."""
        from core.frost_auth import PayoutRefused, auth_word, parse_auth_word, require_payout_authorization

        fr = self.frost_record(p.campaign_slug)
        path = getattr(a, "frost", None)
        if fr is None:
            if path:
                raise Refused(f"--frost given, but {self.fund_file.name} publishes no FROST group for "
                              f"{p.campaign_slug} (run frost-keygen first)")
            return None
        auth = None
        if path:
            try:
                auth = json.loads(Path(path).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise Failed(f"cannot read the authorization {path}: {e}") from None
        used = [x for t in res.values() for s in t.spends for x in [parse_auth_word(s.get("note"))] if x]
        try:
            chk = require_payout_authorization(auth, fr["group"], network=self.net.name, proposal=p, tally=r,
                                               amount_zat=amount, recipient=p.recipient, milestone=ms, used=used)
        except PayoutRefused as e:
            raise Refused("spend refused by the FROST check (2 of 3 treasurers must sign exactly this payout; "
                          "--force does not override): " + "; ".join(e.reasons)) from None
        self.out(f"  FROST: {auth_word(auth)} {chk.label()}, for P{p.id}"
                 + (f" M{ms}" if ms else "") + f" {amount} zat to {p.recipient}")
        return auth

    def frost_folder(self, raw: str) -> Path:
        """Where the treasurers' shares are kept: the gitignored infra/secrets, or outside the repository."""
        d = Path(raw).resolve()
        secrets = (ROOT / "infra" / "secrets").resolve()
        if (d == ROOT.resolve() or ROOT.resolve() in d.parents) and not (d == secrets or secrets in d.parents):
            raise Refused(f"key shares belong in infra/secrets (gitignored) or outside the repository, not {d}")
        return d

    def frost_signer(self) -> Path:
        from core.frost_auth import build_signer

        b = build_signer()
        if b is None:
            raise Failed("the FROST signer is not built: install Rust (cargo), then python -m tools frost build")
        return b

    def cmd_frost_keygen(self, a: argparse.Namespace) -> int:
        """Distributed key generation once (2 of 3): each share in its own file under --dir, the public group key
        into the fund file's ``frost`` record for the campaigns named."""
        from core.frost_auth import Treasurers

        doc = self.load_fund()
        if doc.get("frost"):
            raise Refused(f"{self.fund_file.name} already publishes a FROST group: one group per fund file")
        for s in a.campaign:
            if s not in self.slugs():
                raise Failed(f"campaign {s!r} is not in {self.fund_file.name}")
        tr = Treasurers(self.frost_signer(), folder=self.frost_folder(a.dir))
        try:
            group = tr.public_group()
            shares = sorted(f.name for f in tr.dir.glob("share-*.json"))
        finally:
            tr.close()
        doc["frost"] = {"group": group, "campaigns": list(a.campaign), "authorizations": []}
        self.write_fund(doc)
        self.out(f"FROST group {group['threshold']} of {group['n']} ({group.get('keygen')}): group key {group['group_vk']}")
        self.out(f"  shares: {', '.join(shares)} in the folder given (never printed, never committed)")
        self.out(f"  {self.fund_file.name}: payouts of {', '.join(a.campaign)} now need 2 of 3 treasurers (spend --frost)")
        return 0

    def cmd_frost_sign(self, a: argparse.Namespace) -> int:
        """The treasurers named sign exactly one payout, after their own check that the proposal is approved and final
        (recounted here from the watch-only wallet, not taken from a coordinator). Below the threshold the signer
        refuses; ``--lone`` writes what one treasurer can sign alone (spend refuses it)."""
        from core.frost_auth import PayoutRefused, Treasurers, auth_word, spend_for

        p = self.proposal(a.proposal)
        fr = self.frost_record(p.campaign_slug)
        if fr is None:
            raise Refused(f"{self.fund_file.name} publishes no FROST group for {p.campaign_slug} (frost-keygen first)")
        tip = self.tip()
        res = tally_all(self.proposals(), self.ledger(), tip, ballot_rules=self.ballot_rules())
        r = res[p.id]
        if r.status != "approved" or not r.finalized:
            raise Refused(f"treasurers sign only an approved, final proposal: P{p.id} is {r.status} at tip {tip}, "
                          f"final {r.finalized}")
        amount = a.amount_zat if a.amount_zat else p.amount_zat - r.spent_zat - FEE_RESERVE_ZAT
        if amount <= 0 or r.spent_zat + amount + 10_000 > p.amount_zat:
            raise Refused(f"{amount} zat + fee would exceed the approved {p.amount_zat} zat ({r.spent_zat} spent)")
        try:
            signers = sorted({int(x) for x in str(a.signers).split(",") if x.strip()})
        except ValueError:
            raise Refused(f"--signers must be numbers like 1,2, got {a.signers!r}") from None
        sp = spend_for(self.net.name, p, r, amount, p.recipient, a.milestone)
        self.out(f"P{p.id} at tip {tip}: {r.status}, final, yes {r.yes_zat} no {r.no_zat}; the message to sign:")
        for line in sp.message().decode().rstrip("\n").split("\n"):
            self.out(f"  | {line}")
        tr = Treasurers(self.frost_signer(), folder=self.frost_folder(a.dir))
        try:
            if tr.public_group()["group_vk"] != fr["group"]["group_vk"]:
                raise Failed("the shares in --dir belong to another group than the fund file publishes")
            if a.lone:
                if len(signers) != 1:
                    raise Refused("--lone signs with one treasurer: give one --signers number")
                auth = tr.lone(sp, signers[0])
            else:
                auth = tr.sign(sp, signers)
        except PayoutRefused as e:
            raise Refused(f"the signer refused: {'; '.join(e.reasons)}") from None
        finally:
            tr.close()
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(auth, indent=1) + "\n", encoding="utf-8")
        self.out(f"{auth_word(auth)}: signed by treasurer{'s' if len(signers) > 1 else ''} "
                 f"{', '.join(map(str, signers))}" + (" alone (one share: not valid under the group key)" if a.lone else "")
                 + f" -> {a.out}")
        return 0

    def _fund_note(self, step: str, memo: str, kind: str, dry_run: bool, no_wait: bool, **extra: Any) -> int:
        """The fund sends ``memo`` to its own address (only the spending key can): VETO and RPT."""
        pm = parse_memo(memo)
        if pm.kind != kind:
            raise Failed(f"{kind} memo does not parse back: {memo!r}")
        self.out(f"  memo {memo!r}")
        if dry_run:
            self.out("  dry run: nothing sent")
            return 0
        to = str(self.rpcs["fund"].call("getnewaddress", "", "orchard"))
        txid = self.send("fund", to, ANCHOR_ZAT, memo)
        self.add_step(step, txid, 0, memo, **extra)
        self.out(f"  txid {txid}")
        if not no_wait:
            self.wait_seen(txid, "out")
        return 0

    def cmd_veto(self, a: argparse.Namespace) -> int:
        p = self.proposal(a.proposal)
        ledger = self.ledger()
        if not anchors(ledger).get((p.campaign_slug, p.id)):
            raise Refused(f"P{p.id} is not anchored on chain yet: there is nothing to veto")
        if vetoes(ledger).get((p.campaign_slug, p.id)):
            raise Refused(f"P{p.id} is already vetoed on chain (the first veto counts)")
        digest = text_digest(a.reason)
        self.out(f"veto of P{p.id} {p.campaign_slug}: reason sha256 {digest} (publish the reason text itself)")
        self.out("  counts only under the zip1016 rule of the campaign; spends mined after it are flagged vetoed")
        return self._fund_note("veto", veto_memo(p.campaign_slug, p.id, digest), "veto", a.dry_run, a.no_wait,
                               proposal=p.id, reason=a.reason)

    def cmd_report(self, a: argparse.Namespace) -> int:
        p = self.proposal(a.proposal)
        if not 1 <= a.milestone <= len(p.milestones):
            raise Refused(f"P{p.id} has no milestone M{a.milestone} ({len(p.milestones)} in its anchored text)")
        if reports(self.ledger()).get((p.campaign_slug, p.id, a.milestone)):
            raise Refused(f"the report of P{p.id} M{a.milestone} is already pinned on chain (the first counts)")
        digest = text_digest(a.report)
        due = p.milestones[a.milestone - 1].get("due_height")
        self.out(f"report of P{p.id} M{a.milestone}: sha256 {digest}" + (f", due by height {due} (tip {self.tip()})"
                                                                         if due else ""))
        return self._fund_note("report", report_memo(p.campaign_slug, p.id, a.milestone, digest), "report",
                               a.dry_run, a.no_wait, proposal=p.id, milestone=a.milestone, report=a.report)

    # --- reviewer draw, sealed opinions, disputes (docs/REVIEW_DRAW.md, docs/DISPUTES.md) ------------------

    def campaign_rules(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """``review_draw`` and ``dispute_window`` rules of the fund file's campaigns: ``({slug: rule}, {slug: rule})``."""
        from core.audit import review_rules_of
        from core.disputes import rules_of

        camps = self.load_fund()["campaigns"]
        return review_rules_of(camps), rules_of(camps)

    def ballot_rules(self) -> dict[str, Any]:
        """``secret_ballot`` rules of the fund file's campaigns: ``{slug: SecretBallotRule}`` (core/ballot.py)."""
        from core.audit import ballot_rules_of

        return ballot_rules_of(self.load_fund()["campaigns"])

    def key_owner(self, label: str) -> tuple[str, str]:
        """(seed, code) of a donor or committee member of this run (seeds only in the state file)."""
        st = self.load_state()
        d = st["donors"].get(label) or st.get("members", {}).get(label)
        if d is None:
            raise Failed(f"unknown label {label!r}: donate first, or add a committee member (member --label)")
        return d["seed"], d["code"]

    def next_level(self, code: str, ledger: list[LedgerTx]) -> int:
        """One key chain per code: above every verified level the code revealed (votes, delegations, disputes,
        resolutions, sealed votes, reviewer memos; mined or pending) and every level this run sent."""
        from core.ballot import parse_commit_memo
        from core.draw import parse_review_memo
        from core.memo import parse_dispute_memo

        top = int(self.load_state().get("levels", {}).get(code, -1))
        for t in ledger:
            if t.direction != "in":
                continue
            rm = parse_review_memo(t.memo_raw)
            if rm is not None:
                c, lvl, key = rm.code, rm.level, rm.key
            else:
                pm = parse_memo(t.memo_raw)
                if pm.kind == "foreign" and pm.campaign_slug is not None:
                    pm = parse_dispute_memo(t.memo_raw) or parse_commit_memo(t.memo_raw) or pm
                if pm.kind not in ("vote", "deleg", "dispute", "resolve", "vcommit"):
                    continue
                c, lvl, key = pm.donor_code, pm.vote_level, pm.vote_key
            if c == code and votekey.verify(key, lvl, code):
                top = max(top, lvl)
        return top + 1

    def send_keyed(self, step: str, slug: str, memo: str, code: str, level: int, no_wait: bool, **extra: Any) -> str:
        """A memo that reveals a key of ``code``'s chain, sent from the donor wallet to the fund (any wallet can send
        it: the key authenticates). The level is stored before the wait, so a retry never reuses it."""
        addr = self.campaign(slug).address
        txid = self.send("donor", addr, VOTE_AMOUNT_ZAT, memo)
        st = self.load_state()
        st.setdefault("levels", {})[code] = max(level, int(st.get("levels", {}).get(code, -1)))
        self.save_state(st)
        self.add_step(step, txid, VOTE_AMOUNT_ZAT, memo, code=code, **extra)
        self.out(f"  txid {txid}")
        if not no_wait:
            self.wait_seen(txid, "in")
        return txid

    def cmd_member(self, a: argparse.Namespace) -> int:
        st = self.load_state()
        members = st.setdefault("members", {})
        if a.label in members or a.label in st["donors"]:
            raise Refused(f"label {a.label!r} is already used in this run")
        seed = votekey.generate_seed()
        code = votekey.donor_code_for_seed(seed)
        members[a.label] = {"seed": seed, "code": code}
        self.save_state(st)
        self.out(f"committee member {a.label}: code {code} (its key chain's seed is in {self.state_file.name} only); "
                 "put the code into the campaign's review_draw / dispute_window committee")
        return 0

    def draw_of(self, p: Proposal, rule: Any, ledger: list[LedgerTx]) -> dict[str, Any]:
        """Pin block H, draw block H + delay, its hash from the node, and the reviewers drawn (core.draw)."""
        from core.draw import check_block_hash, draw_reviewers, review_all

        found = anchors(ledger).get((p.campaign_slug, p.id))
        if not found:
            raise Refused(f"P{p.id} is not pinned on chain yet: no draw")
        h = found[0]["block_height"]
        dh = h + rule.delay
        tip = self.tip()
        d: dict[str, Any] = {"pinned_height": h, "draw_height": dh, "tip": tip, "block_hash": None, "drawn": []}
        if tip < dh:
            return d
        try:
            bh = check_block_hash(self.rpcs["watch"].call("getblockhash", dh))
        except (ZecdError, ValueError) as e:
            raise Failed(f"cannot read the hash of block {dh}: {e}") from None
        from core.governance import conflicted_codes, recipient_codes

        excluded = (conflicted_codes(p) | recipient_codes(p)) & set(rule.committee)
        d.update(block_hash=bh, excluded=sorted(excluded),
                 drawn=draw_reviewers(bh, p.campaign_slug, p.id, rule.committee, rule.k, excluded))
        d["review"] = review_all([p], ledger, tip, {p.campaign_slug: rule}, {dh: bh})[p.id]
        return d

    def _review_rule(self, p: Proposal) -> Any:
        rule = self.campaign_rules()[0].get(p.campaign_slug)
        if rule is None:
            raise Refused(f"campaign {p.campaign_slug!r} has no review_draw rule in {self.fund_file.name}")
        return rule

    def cmd_draw(self, a: argparse.Namespace) -> int:
        p = self.proposal(a.proposal)
        rule = self._review_rule(p)
        d = self.draw_of(p, rule, self.ledger())
        self.out(f"P{p.id} {p.campaign_slug}: pinned at {d['pinned_height']}, draw block {d['draw_height']} "
                 f"(delay {rule.delay}), tip {d['tip']}")
        if d["block_hash"] is None:
            self.out(f"  draw block not mined yet: {d['draw_height'] - d['tip']} blocks to go, nobody is drawn")
            return EXIT_NOT_YET
        labels = {m["code"]: k for k, m in self.load_state().get("members", {}).items()}
        self.out(f"  block hash {d['block_hash']}")
        self.out(f"  drawn {rule.k} of {len(rule.committee)}: "
                 + ", ".join(f"{c} ({labels.get(c, '?')})" for c in d["drawn"])
                 + (f"; excluded {', '.join(d['excluded'])}" if d["excluded"] else ""))
        rv = d["review"]
        if rule.commit_reveal:
            self.out(f"  commits count in blocks {d['draw_height'] + 1}..{rv['commit_until']}"
                     + (f"; commit phase ended at {rv['commit_end']}, reveals until {rv['reveal_until']}"
                        if rv.get("commit_end") is not None else ""))
        for o in rv["opinions"]:
            self.out(f"  {o['kind']:7} {o['code']} {o['txid'][:16]}.. at {o['block_height']}: {o['status']}")
        return 0

    def _drawn_member(self, p: Proposal, rule: Any, label: str, ledger: list[LedgerTx]) -> tuple[dict, str, str]:
        seed, code = self.key_owner(label)
        d = self.draw_of(p, rule, ledger)
        if d["block_hash"] is None:
            raise Refused(f"the draw block {d['draw_height']} is not mined yet ({d['draw_height'] - d['tip']} blocks)")
        if code not in d["drawn"]:
            raise Refused(f"{label} ({code}) was not drawn for P{p.id}: drawn {', '.join(d['drawn'])}")
        return d, seed, code

    def cmd_rcommit(self, a: argparse.Namespace) -> int:
        import secrets as _secrets
        import string

        from core.draw import commit_memo, commitment, parse_review_memo

        p = self.proposal(a.proposal)
        rule = self._review_rule(p)
        if not rule.commit_reveal:
            raise Refused(f"campaign {p.campaign_slug!r} has no review_commit_reveal: send an open REVIEW instead")
        ledger = self.ledger()
        d, seed, code = self._drawn_member(p, rule, a.member, ledger)
        until = d["draw_height"] + rule.commit_blocks
        if d["tip"] >= until:
            raise Refused(f"the commit phase ends at block {until} (tip {d['tip']}): a commitment now is commit_late")
        st = self.load_state()
        key_ = f"P{p.id}:{code}"
        if key_ in st.get("commits", {}):
            raise Refused(f"{a.member} already committed on P{p.id} (the first commitment binds)")
        salt = "".join(_secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
        digest = commitment(p.campaign_slug, p.id, code, a.opinion, salt)
        level = self.next_level(code, ledger)
        memo = commit_memo(p.campaign_slug, p.id, code, digest, level, votekey.key_at(seed, level))
        rm = parse_review_memo(memo)
        if rm is None or rm.kind != "commit" or rm.digest != digest or not votekey.verify(rm.key, level, code):
            raise Failed(f"commit memo does not parse back: {memo!r}")
        st.setdefault("commits", {})[key_] = {"opinion": a.opinion, "salt": salt, "digest": digest}
        self.save_state(st)  # the salt is kept before anything is sent: without it the commitment cannot be opened
        self.out(f"{a.member} ({code}) commits on P{p.id} with key level {level}: sha256 {digest} "
                 f"(opinion and salt stay in {self.state_file.name} until the reveal)")
        self.send_keyed("rcommit", p.campaign_slug, memo, code, level, a.no_wait, proposal=p.id, member=a.member)
        return 0

    def cmd_rreveal(self, a: argparse.Namespace) -> int:
        from core.draw import parse_review_memo, reveal_memo

        p = self.proposal(a.proposal)
        rule = self._review_rule(p)
        ledger = self.ledger()
        d, seed, code = self._drawn_member(p, rule, a.member, ledger)
        c = self.load_state().get("commits", {}).get(f"P{p.id}:{code}")
        if c is None:
            raise Refused(f"{a.member} has no commitment on P{p.id} in this run: nothing to open")
        rv = d["review"]
        mine = [o for o in rv["opinions"] if o["code"] == code and o["kind"] == "commit"]
        if not any(o["status"] == "committed" for o in mine):
            raise Refused(f"{a.member}'s commitment is not mined and counted yet: "
                          f"{', '.join(o['status'] for o in mine) or 'not seen'}")
        end, last = rv["commit_end"], rv["reveal_until"]
        if d["tip"] < end:
            raise Refused(f"the commit phase ends at block {end} (tip {d['tip']}): a reveal now would be reveal_early")
        if d["tip"] >= last:
            raise Refused(f"the reveal window closed at block {last} (tip {d['tip']})")
        level = self.next_level(code, ledger)
        memo = reveal_memo(p.campaign_slug, p.id, code, c["opinion"], c["salt"], level, votekey.key_at(seed, level))
        rm = parse_review_memo(memo)
        if rm is None or rm.kind != "reveal" or rm.salt != c["salt"]:
            raise Failed(f"reveal memo does not parse back: {memo!r}")
        self.out(f"{a.member} ({code}) reveals {c['opinion']} on P{p.id} with key level {level} "
                 f"(commit phase ended at {end}, reveals count until {last})")
        self.send_keyed("rreveal", p.campaign_slug, memo, code, level, a.no_wait, proposal=p.id, member=a.member,
                        opinion=c["opinion"])
        return 0

    # --- sealed donor votes (campaign rule secret_ballot, core/ballot.py) ----------------------------------------

    def _ballot(self, p: Proposal, ledger: list[LedgerTx], tip: int) -> tuple[Any, Any]:
        """(rule, Tally) of ``p`` under the campaign's secret_ballot, judged at ``tip``."""
        rules = self.ballot_rules()
        rule = rules.get(p.campaign_slug)
        if rule is None:
            raise Refused(f"campaign {p.campaign_slug!r} has no secret_ballot rule in {self.fund_file.name}: "
                          "vote with a plain VOTE instead")
        return rule, tally_all(self.proposals(), ledger, tip, ballot_rules=rules)[p.id]

    def cmd_vcommit(self, a: argparse.Namespace) -> int:
        from core.ballot import commit_memo, commitment, new_salt, normalize_choice, parse_commit_memo
        from core.governance import weights

        p = self.proposal(a.proposal)
        seed, code = self.key_owner(a.donor)
        choice = normalize_choice(a.choice)
        ledger, tip = self.ledger(), self.tip()
        self._ballot(p, ledger, tip)
        if not anchors(ledger).get((p.campaign_slug, p.id)):
            raise Refused(f"P{p.id} is not pinned on chain yet: commit once its anchor is mined")
        if tip >= p.deadline_height:
            raise Refused(f"the deadline of P{p.id} is block {p.deadline_height} (tip {tip}): a commitment mined "
                          "after it is late and does not count")
        if weights(ledger, p.campaign_slug, tip).get(code, 0) <= 0:
            raise Refused(f"{a.donor} ({code}) has no mined donation to {p.campaign_slug}: no weight to vote with")
        st = self.load_state()
        key_ = f"P{p.id}:{code}"
        if key_ in st.get("ballots", {}) and not a.replace:
            raise Refused(f"{a.donor} already committed on P{p.id}; --replace sends a new one (the last one binds, "
                          "the earlier salt can no longer open it)")
        salt = new_salt()
        digest = commitment(p.campaign_slug, p.id, code, choice, salt)
        level = self.next_level(code, ledger)
        memo = commit_memo(p.campaign_slug, p.id, code, digest, level, votekey.key_at(seed, level))
        pm = parse_commit_memo(memo)
        if pm is None or pm.text != digest or pm.donor_code != code or not votekey.verify(pm.vote_key, level, code):
            raise Failed(f"VCOMMIT memo does not parse back: {memo!r}")
        st.setdefault("ballots", {})[key_] = {"choice": choice, "salt": salt, "digest": digest}
        self.save_state(st)  # the salt is kept before anything is sent: without it the vote can never be opened
        self.out(f"{a.donor} ({code}) commits a sealed vote on P{p.id} with key level {level}: sha256 {digest} "
                 f"(choice and salt stay in {self.state_file.name} until the reveal; deadline {p.deadline_height})")
        self.send_keyed("vcommit", p.campaign_slug, memo, code, level, a.no_wait, proposal=p.id, donor=a.donor)
        return 0

    def cmd_vreveal(self, a: argparse.Namespace) -> int:
        from core.ballot import new_salt, normalize_choice, parse_reveal_memo, reveal_memo

        p = self.proposal(a.proposal)
        _seed, code = self.key_owner(a.donor)
        ledger, tip = self.ledger(), self.tip()
        _rule, r = self._ballot(p, ledger, tip)
        until = r.ballot["reveal_until"]
        c = self.load_state().get("ballots", {}).get(f"P{p.id}:{code}")
        choice = normalize_choice(a.choice) if a.choice else (c or {}).get("choice")
        salt = (new_salt() if a.salt == "new" else a.salt) if a.salt else (c or {}).get("salt")
        problems = []
        if c is None:
            problems.append(f"{a.donor} has no commitment on P{p.id} in this run: the reveal opens nothing")
        elif (choice, salt) != (c["choice"], c["salt"]):
            problems.append("this choice and salt do not open the stored commitment: reveal_mismatch")
        if c is not None and not any(x["code"] == code and x["digest"] == c["digest"] for x in r.ballot["commits"]):
            problems.append(f"{a.donor}'s commitment is not on chain yet")
        if tip < p.deadline_height:
            problems.append(f"voting is open until block {p.deadline_height} (tip {tip}): a reveal now is "
                            "reveal_early, it makes the choice public and does not count")
        if tip >= until:
            problems.append(f"the reveal window closed at block {until} (tip {tip}): reveal_late")
        if choice is None or salt is None:
            raise Refused("; ".join(problems) or "nothing to reveal")
        if problems:
            if not a.force:
                raise Refused("reveal refused: " + "; ".join(problems) + " (--force sends it anyway)")
            self.out("  --force: revealing anyway: " + "; ".join(problems))
        memo = reveal_memo(p.campaign_slug, p.id, code, choice, salt)
        rm = parse_reveal_memo(memo)
        if rm is None or rm.donor_code != code or rm.choice != choice or rm.text != salt:
            raise Failed(f"VREVEAL memo does not parse back: {memo!r}")
        self.out(f"{a.donor} ({code}) reveals {choice} on P{p.id} (deadline {p.deadline_height}, reveals count "
                 f"in blocks {p.deadline_height + 1}..{until}; a reveal carries no key: the salt opens the commitment)")
        txid = self.send("donor", self.campaign(p.campaign_slug).address, VOTE_AMOUNT_ZAT, memo)
        self.add_step("vreveal", txid, VOTE_AMOUNT_ZAT, memo, code=code, proposal=p.id, donor=a.donor,
                      choice=choice, **({"forced": "; ".join(problems)} if problems else {}))
        self.out(f"  txid {txid}")
        if not a.no_wait:
            self.wait_seen(txid, "in")
        return 0

    def _dispute_rule(self, p: Proposal) -> Any:
        rule = self.campaign_rules()[1].get(p.campaign_slug)
        if rule is None:
            raise Refused(f"campaign {p.campaign_slug!r} has no dispute_window rule in {self.fund_file.name}")
        return rule

    def dispute_state(self, p: Proposal, ledger: list[LedgerTx], tip: int, seal: Any = None) -> dict[str, Any]:
        """The proposal's payouts and dispute memos as the audit judges them at ``tip`` (core/disputes.py)."""
        rule = self._dispute_rule(p)
        res = tally_all(self.proposals(), ledger, tip, dispute_rules={p.campaign_slug: rule}, dispute_seal=seal)
        return res[p.id].disputes or {"payouts": [], "memos": [], "open": 0}

    def cmd_dispute(self, a: argparse.Namespace) -> int:
        from core.governance import weights
        from core.memo import dispute_memo, parse_dispute_memo

        p = self.proposal(a.proposal)
        rule = self._dispute_rule(p)
        seed, code = self.key_owner(a.donor)
        ledger, tip = self.ledger(), self.tip()
        ds = self.dispute_state(p, ledger, tip)
        live = [pay for pay in ds["payouts"] if pay["block_height"] <= tip and tip + 1 <= pay["window_until"]]
        if not live:
            raise Refused(f"no payout of P{p.id} is open to dispute at tip {tip} "
                          f"({len(ds['payouts'])} counted payout(s); window {rule.blocks} blocks after each)")
        pay = live[-1]
        w = weights(ledger, p.campaign_slug, pay["block_height"]).get(code, 0)
        if w <= 0:
            raise Refused(f"{a.donor} ({code}) gave nothing to {p.campaign_slug} by block {pay['block_height']}: "
                          "no dispute weight")
        level = self.next_level(code, ledger)
        memo = dispute_memo(p.campaign_slug, p.id, code, a.reason, level, votekey.key_at(seed, level))
        pm = parse_dispute_memo(memo)
        if pm is None or pm.kind != "dispute" or pm.donor_code != code or pm.choice != a.reason:
            raise Failed(f"dispute memo does not parse back: {memo!r}")
        self.out(f"{a.donor} ({code}) disputes payout {pay['txid'][:16]}.. of P{p.id} (block {pay['block_height']}, "
                 f"window until {pay['window_until']}): {a.reason}, weight {w} of threshold {pay['threshold_zat']} zat, "
                 f"key level {level}")
        self.send_keyed("dispute", p.campaign_slug, memo, code, level, a.no_wait, proposal=p.id, donor=a.donor,
                        payout=pay["txid"])
        return 0

    def _seal(self, a: argparse.Namespace) -> Any:
        proofs, seals = getattr(a, "mor_proof", None) or [], getattr(a, "mor_seals", None)
        if not (proofs and seals):
            return None
        from core.audit_seal import load_mor

        return load_mor(proofs, seals)

    def cmd_resolve(self, a: argparse.Namespace) -> int:
        from core.audit_seal import load_proofs
        from core.memo import parse_dispute_memo, resolve_memo

        p = self.proposal(a.proposal)
        rule = self._dispute_rule(p)
        seed, code = self.key_owner(a.member)
        if code not in rule.committee:
            raise Refused(f"{a.member} ({code}) is not on the dispute committee of {p.campaign_slug}")
        from core.governance import conflicted_codes, recipient_codes

        if code in conflicted_codes(p) | recipient_codes(p):
            raise Refused(f"{a.member} ({code}) is conflicted on P{p.id}: the resolution would be flagged")
        if not a.mor_proof or not a.mor_seals:
            raise Refused("a resolution names a Mör seal of its written reasoning: pass --mor-proof and --mor-seals")
        proofs = load_proofs([a.proof]) if a.proof else []
        if len(proofs) != 1:
            raise Refused("--proof must be the one Mör proof file of the reasoning (*.mor-proof.json)")
        from core.audit_seal import proof_txid

        ref = (proof_txid(proofs[0]), str(proofs[0]["commitment"]).lower())
        ledger, tip = self.ledger(), self.tip()
        chk = self._seal(a).verify(ref, tip + 1)
        if not chk.get("ok"):
            raise Refused(f"the seal does not check for a resolution mined after block {tip}: {chk.get('why')}")
        ds = self.dispute_state(p, ledger, tip)
        open_ = [pay for pay in ds["payouts"] if pay["status"] == "disputed" and pay["disputed_height"] <= tip]
        if not open_:
            raise Refused(f"P{p.id} has no open dispute at tip {tip}: a resolution now is no_open_dispute")
        level = self.next_level(code, ledger)
        memo = resolve_memo(p.campaign_slug, p.id, code, a.decision, ref, level, votekey.key_at(seed, level))
        pm = parse_dispute_memo(memo)
        if pm is None or pm.kind != "resolve" or pm.text != f"MOR1:{ref[0]}:{ref[1]}":
            raise Failed(f"resolve memo does not parse back: {memo!r}")
        pay = open_[0]
        self.out(f"{a.member} ({code}) resolves the dispute of payout {pay['txid'][:16]}.. (disputed at "
                 f"{pay['disputed_height']}): {a.decision}, reasoning sealed in {ref[0][:16]}.. at block "
                 f"{chk['seal_height']}, key level {level}")
        self.send_keyed("resolve", p.campaign_slug, memo, code, level, a.no_wait, proposal=p.id, member=a.member,
                        decision=a.decision, seal_txid=ref[0], commitment=ref[1])
        return 0

    def dispute_hold(self, p: Proposal, a: argparse.Namespace, ledger: list[LedgerTx], tip: int) -> str | None:
        """Why a payout of ``p`` mined after ``tip`` would be held under the campaign's dispute_window, or None."""
        if p.campaign_slug not in self.campaign_rules()[1]:
            return None
        from core.disputes import _hold

        ds = self.dispute_state(p, ledger, tip, self._seal(a))
        flag = _hold(ds["payouts"], tip + 1)
        if flag is None:
            return None
        pay = next(x for x in ds["payouts"] if x["disputed_height"] is not None
                   and (x["resolution"] is None or x["resolution"]["decision"] == "reverse"))
        if flag == "paid_after_reverse":
            return (f"the committee reversed payout {pay['txid'][:12]}: later payouts of P{p.id} are held "
                    "(paid_after_reverse); the money moves only under a new proposal")
        return (f"payout {pay['txid'][:12]} is disputed since block {pay['disputed_height']} and not resolved with a "
                f"verified seal: the next payout would be paid_during_dispute"
                + ("" if self._seal(a) else " (pass --mor-proof/--mor-seals if a sealed resolution is mined)"))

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

    def cmd_run(self, a: argparse.Namespace) -> int:
        if a.dry_run:
            return fake_dry_run(a)
        if a.phase not in (1, 2):
            raise Refused("give --phase 1 or --phase 2 (or --dry-run)")
        tp = TwoPhase(self, a)
        return tp.phase1() if a.phase == 1 else tp.phase2()

    def cmd_mine(self, a: argparse.Namespace) -> int:
        if not self.mine:
            raise Refused("mine works on regtest only")
        self.mine(a.blocks)
        self.out(f"mined {a.blocks} blocks")
        return 0


# --- the resumable two-phase run -----------------------------------------------------------

BLOCK_S = 23.0  # testnet block time used for estimates when none can be measured
DONATIONS = (("A", "0.03", "for the shelter"), ("B", "0.02", ""))
VOTES = (("A", "yes"), ("B", "no"))
SPEND_ZAT = 3_000_000  # the whole run needs well under one faucet claim (0.125 TAZ)
FEE_EST_ZAT = 20_000  # per transaction; ZIP 317 with a memo, with headroom
EXIT_NOT_YET = 3  # phase 2 before the allowed height


DEFAULT_FAUCET = "https://faucet.testnet.valargroup.dev"  # the organizers' faucet (not fauzec.com: docs/ECOSYSTEM_FINDINGS.md #5)
FAUCET_PAYOUT_ZAT = 12_500_000  # 0.125 TAZ per claim; one claim per IP and per address per 24 h
FAUCET_POLL_S = 2.5
FAUCET_POLL_LIMIT_S = 900.0


class Faucet:
    """Client of the Valar faucet: GET /api/status, POST /api/claim -> 202 {id}, then GET /api/claim/<id>
    until status is `sent` (txid) or `failed` / `review`; 429 carries retryAfterSeconds.
    ``http(method, url, body) -> (status, json)`` and ``sleep`` are injectable."""

    def __init__(self, url: str, http: Callable[[str, str, Any], tuple[int, Any]] | None = None,
                 sleep: Callable[[float], None] = time.sleep, poll_s: float = FAUCET_POLL_S,
                 limit_s: float = FAUCET_POLL_LIMIT_S):
        self.url = url.rstrip("/")
        self.http = http or self._http
        self.sleep, self.poll_s, self.limit_s = sleep, poll_s, limit_s

    @staticmethod
    def _http(method: str, url: str, body: Any) -> tuple[int, Any]:
        return Api("", timeout=60)._req(method, url, body)

    def _call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        try:
            return self.http(method, self.url + path, body)
        except (Failed, OSError) as e:
            raise Failed(f"faucet unreachable: {e}") from None

    def claim(self, address: str) -> str:
        st, doc = self._call("GET", "/api/status")
        if st != 200 or not isinstance(doc, dict) or not doc.get("ready"):
            raise Failed(f"faucet is not ready ({st}): {str(doc)[:160]}")
        st, doc = self._call("POST", "/api/claim", {"address": address})
        doc = doc if isinstance(doc, dict) else {}
        if st == 429:
            wait = doc.get("retryAfterSeconds")
            raise Failed(f"faucet limit reached ({doc.get('message', 'one claim per 24 h')}): retry in "
                         f"{wait} s, or fund the donor wallet by hand")
        if st != 202 or not doc.get("id"):
            raise Failed(f"faucet refused the claim ({st}): {str(doc.get('message') or doc)[:160]}")
        cid, waited = str(doc["id"]), 0.0
        while True:
            st, c = self._call("GET", f"/api/claim/{cid}")
            c = c if isinstance(c, dict) else {}
            if st == 200 and c.get("status") == "sent" and c.get("txid"):
                return str(c["txid"])
            if st == 200 and c.get("status") in ("failed", "review"):
                raise Failed(f"faucet claim {c['status']}: {c.get('message') or 'no reason given'}")
            if waited >= self.limit_s:
                raise Failed(f"faucet claim {cid} not final after {self.limit_s:.0f} s (last status {c.get('status')})")
            self.sleep(self.poll_s)
            waited += self.poll_s


class FakeFaucetHttp:
    """Transport that mirrors the faucet's 202 / poll / 429 flow; ``credit()`` pays the donor."""

    def __init__(self, credit: Callable[[], None], ready: bool = True, polls: int = 2, limited: int | None = None,
                 final: str = "sent"):
        self.credit, self.ready, self.polls, self.limited, self.final = credit, ready, polls, limited, final
        self.n = 0
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method: str, url: str, body: Any) -> tuple[int, Any]:
        path = url.split("//", 1)[-1].split("/", 1)[-1]
        self.calls.append((method, path))
        if path == "api/status":
            return 200, {"ready": self.ready, "payout": "0.125", "balance": "100", "chainHeight": 1}
        if path == "api/claim":
            if self.limited is not None:
                return 429, {"message": "Limit reached", "retryAfterSeconds": self.limited}
            return 202, {"id": "a" * 32, "status": "queued", "amount": "0.125"}
        self.n += 1
        if self.final != "sent":
            return 200, {"status": self.final, "message": "x"}
        if self.n <= self.polls:
            return 200, {"status": "queued" if self.n == 1 else "sending"}
        if self.n == self.polls + 1:
            self.credit()
        return 200, {"status": "sent", "txid": "e" * 64, "broadcastOk": 1}


class TwoPhase:
    """Phase 1: fund, donate, anchor, vote; prints the height from which the spend is allowed.
    Phase 2 (later): spend with a receipt, sync, audit, write docs/LIVE_RUN.md. State: live2-<net>.json."""

    def __init__(self, lv: "Live", a: argparse.Namespace):
        self.lv, self.a = lv, a

    # state ---------------------------------------------------------------------------------
    def run_state(self) -> tuple[dict, dict]:
        st = self.lv.load_state()
        return st, st.setdefault("run", {})

    def out(self, s: str) -> None:
        self.lv.out(s)

    def eta(self, blocks: int) -> str:
        per = BLOCK_S
        bt = measure_block_time(self.lv.rpcs["watch"])
        if bt:
            per = bt[0]
        return f"about {math.ceil(blocks * per / 60)} min at {per:.0f} s per block"

    # waiting -------------------------------------------------------------------------------
    def wait_spendable(self, wallet: str, need: int, what: str) -> None:
        lv = self.lv
        t0, n = time.monotonic(), 0
        while True:
            have = to_zat(lv.rpcs[wallet].call("getbalance", "*", 1))
            if have >= need:
                return
            n += 1
            if time.monotonic() - t0 > lv.timeout or (lv.mine and n > 15):
                raise Refused(f"insufficient balance: {what} needs {zec(need)} ZEC spendable on the {wallet} "
                              f"wallet, it has {zec(have)} (new coins need about 10 blocks)")
            if lv.mine:
                lv.mine(1)
            else:
                lv.sleep(lv.poll)

    def ensure_donor_funds(self, run: dict, st: dict) -> None:
        lv = self.lv
        need = sum(to_zat(x[1]) for x in DONATIONS) + len(VOTES) * VOTE_AMOUNT_ZAT \
            + (len(DONATIONS) + len(VOTES)) * FEE_EST_ZAT
        if need > FAUCET_PAYOUT_ZAT:
            raise Failed(f"the plan needs {zec(need)} ZEC, more than one faucet claim ({zec(FAUCET_PAYOUT_ZAT)})")
        have = to_zat(lv.rpcs["donor"].call("getbalance", "*", 1))
        if have >= need:
            self.out(f"donor wallet: {zec(have)} ZEC spendable, run needs {zec(need)}")
            return
        addr = run.get("donor_address") or str(lv.rpcs["donor"].call("getnewaddress", "", "orchard"))
        run["donor_address"] = addr
        lv.save_state(st)
        if lv.faucet is None and not run.get("faucet_claim"):
            raise Refused(f"insufficient balance: donor wallet has {zec(have)} ZEC, the run needs {zec(need)}. "
                          f"Send testnet coins to {addr} and run phase 1 again")
        if not run.get("faucet_claim"):
            self.out(f"donor wallet has {zec(have)} ZEC, needs {zec(need)}: claiming from the faucet")
            txid = lv.faucet.claim(addr)  # Failed on any refusal: nothing else was sent yet
            run["faucet_claim"] = {"txid": txid, "at": utc_now(), "address": addr}
            lv.save_state(st)
            self.out(f"  faucet accepted the claim {txid[:16]}.. (not proof the coins arrive: waiting for them)")
        try:
            self.wait_spendable("donor", need, "the run")
        except Refused as e:
            raise Failed(f"{e}. A claim was made at {run['faucet_claim']['at']}: if the faucet is on a fork "
                         f"(docs/ECOSYSTEM_FINDINGS.md #5) send coins to {addr} yourself and run phase 1 again") from None

    # phase 1 -------------------------------------------------------------------------------
    def phase1(self) -> int:
        lv, a = self.lv, self.a
        st, run = self.run_state()
        if run.get("phase1_done"):
            self.out(f"phase 1 is already done; spend allowed from height {run['allowed_height']}. "
                     "Next: python infra/live.py run --phase 2")
            return 0
        if not lv.fund_file.exists() and lv.fund_template and Path(lv.fund_template).exists():
            lv.fund_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(lv.fund_template, lv.fund_file)  # working copy; the template is never written
        if lv.rpcs["watch"].call("getwalletinfo").get("private_keys_enabled"):
            raise Failed("the watch wallet holds spending keys; it must be watch-only")
        run.setdefault("started_at", utc_now())
        run["net"] = lv.net.name
        lv.save_state(st)
        self.ensure_donor_funds(run, st)
        for label, amount, note in DONATIONS:
            if label in lv.load_state()["donors"]:
                continue
            self.wait_spendable("donor", to_zat(amount) + FEE_EST_ZAT, f"donation {label}")
            rc = lv.cmd_donate(argparse.Namespace(donor=label, amount=amount, slug=None, note=note, no_wait=False))
            if rc:
                return rc
        st, run = self.run_state()
        if not any(s["step"] == "anchor" for s in st["steps"]):
            self.wait_spendable("fund", ANCHOR_ZAT + FEE_EST_ZAT, "the anchor")
            rc = lv.cmd_propose(argparse.Namespace(draft=1, hours=a.hours, blocks=a.blocks, replace=False,
                                                   dry_run=False, no_wait=False))
            if rc:
                return rc
        st, run = self.run_state()
        anchor = next(s for s in st["steps"] if s["step"] == "anchor")
        run["proposal"], run["deadline_height"] = 1, anchor["deadline_height"]
        lv.save_state(st)
        for label, choice in VOTES:
            if any(s["step"] == "vote" and s.get("donor") == label for s in st["steps"]):
                continue
            if lv.tip() >= run["deadline_height"]:
                raise Failed(f"voting is closed (deadline {run['deadline_height']}) before donor {label} voted: "
                             "delete the state file and start a new run")
            self.wait_spendable("donor", VOTE_AMOUNT_ZAT + FEE_EST_ZAT, f"vote {label}")
            rc = lv.cmd_vote(argparse.Namespace(donor=label, proposal=1, choice=choice, no_wait=False))
            if rc:
                return rc
            st = lv.load_state()
        st, run = self.run_state()
        heights = {t.txid: t.block_height for t in lv.ledger()}
        run["heights"] = {s["txid"]: heights.get(s["txid"]) for s in st["steps"]}
        run["allowed_height"] = run["deadline_height"] + FINALITY_DEPTH
        run["phase1_done"], run["phase1_at"] = True, utc_now()
        lv.save_state(st)
        tip = lv.tip()
        left = max(0, run["allowed_height"] - tip)
        self.out(f"PHASE 1 DONE at height {tip}: {len(st['steps'])} transactions, proposal P1 anchored, "
                 f"deadline {run['deadline_height']}")
        self.out(f"The spend becomes allowed at height {run['allowed_height']} (deadline + {FINALITY_DEPTH}): "
                 f"{left} blocks, {self.eta(left)}.")
        self.out("Later: python infra/live.py run --phase 2   (add --wait to wait for the height)")
        return 0

    # phase 2 -------------------------------------------------------------------------------
    def check_no_reorg(self, st: dict, run: dict) -> None:
        rows = {}
        for t in self.lv.ledger():
            if t.block_height:
                rows.setdefault(t.txid, t.block_height)
        for s in st["steps"]:
            h = rows.get(s["txid"])
            if h is None:
                raise Failed(f"reorg or lost transaction: {s['step']} {s['txid'][:16]}.. is not mined any more. "
                             "Nothing was spent; start a new run (delete the state file)")
            was = run.get("heights", {}).get(s["txid"])
            if was and was != h:
                self.out(f"  note: {s['step']} {s['txid'][:16]}.. moved from height {was} to {h}")

    def wait_synced(self, height: int) -> None:
        lv, t0 = self.lv, time.monotonic()
        while True:
            info = lv.rpcs["watch"].call("getwalletinfo")
            scanning = info.get("scanning")
            if lv.tip() >= height and not scanning:
                return
            if time.monotonic() - t0 > lv.timeout:
                raise Failed("the watch-only wallet did not finish syncing in time")
            if lv.mine:
                lv.mine(1)
            else:
                lv.sleep(lv.poll)

    def audit(self) -> tuple[bool, str]:
        """Recount from the viewing key (watch-only wallet) and require zero flagged spends."""
        import contextlib
        import io

        from core import audit as core_audit

        lv = self.lv
        tip = lv.tip()
        res = core_audit.audit(lv.ledger(), lv.slugs(), lv.proposals(), tip, require_anchor=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            core_audit._print_summary(res, f"{lv.net.name}")
            core_audit._print_checks("Invariants (chain rows only):", res.checks)
        flagged = [(pid, s["txid"][:16], s["flag"]) for pid, t in res.tallies.items() for s in t["spends"] if s.get("flag")]
        counted = sum(1 for t in res.tallies.values() for s in t["spends"] if not s.get("flag"))
        ok = res.ok and not flagged and counted >= 1 and all(t["status"] == "approved" for t in res.tallies.values())
        text = buf.getvalue()
        text += f"\nflagged spends: {len(flagged)}{' ' + str(flagged) if flagged else ''}; counted spends: {counted}\n"
        if lv.external_verify:
            rc, vtext = lv.external_verify()
            ok = ok and rc == 0 and "PASS:" in vtext
            text += "\n$ python -m tools verify --zecd --fund <fund file>\n" + vtext.rstrip() + "\n"
        text += "AUDIT PASS\n" if ok else "AUDIT FAIL\n"
        return ok, text

    def phase2(self) -> int:
        lv, a = self.lv, self.a
        st, run = self.run_state()
        if not run.get("phase1_done"):
            raise Refused("phase 1 is not done: python infra/live.py run --phase 1")
        if run.get("phase2_done"):
            self.out(f"phase 2 is already done and recorded in {lv.record_file.name}")
            return 0
        allowed = run["allowed_height"]
        t0 = time.monotonic()
        while lv.tip() < allowed:
            left = allowed - lv.tip()
            if not a.wait:
                self.out(f"NOT YET: chain height {lv.tip()} < {allowed}: {left} blocks, {self.eta(left)}. "
                         "Run phase 2 again then (or add --wait).")
                return EXIT_NOT_YET
            if time.monotonic() - t0 > a.wait_max:
                self.out(f"still {left} blocks to go after waiting {a.wait_max:.0f} s; run phase 2 again")
                return EXIT_NOT_YET
            self.out(f"waiting: {left} blocks, {self.eta(left)}")
            if lv.mine:
                lv.mine(left)
            else:
                lv.sleep(max(lv.poll, 30.0))
        self.check_no_reorg(st, run)
        if not any(s["step"] == "spend" for s in st["steps"]):
            self.wait_spendable("fund", SPEND_ZAT + FEE_EST_ZAT, "the spend")
            rc = lv.cmd_spend(argparse.Namespace(proposal=run["proposal"], receipt=a.receipt, to=None,
                                                 amount_zat=SPEND_ZAT, force=False, no_wait=False))
            if rc:
                return rc
            st, run = self.run_state()
        spend = next(s for s in st["steps"] if s["step"] == "spend")
        h = {t.txid: t.block_height for t in lv.ledger()}.get(spend["txid"])
        if not h:
            raise Failed(f"reorg or unconfirmed: the spend {spend['txid'][:16]}.. is not mined; run phase 2 again")
        if h <= allowed:
            raise Failed(f"the spend was mined at {h}, inside the finality window (<= {allowed}): not recording")
        run["spend_height"] = h
        lv.save_state(st)
        self.wait_synced(h)
        ok, text = self.audit()
        self.out(text.rstrip())
        if not ok:
            self.out("AUDIT did not pass with zero flagged spends: docs not written")
            return 1
        self.write_record(st, run, text)
        run["phase2_done"], run["phase2_at"] = True, utc_now()
        lv.save_state(st)
        return 0

    def write_record(self, st: dict, run: dict, audit_text: str) -> None:
        lv = self.lv
        heights = {t.txid: t.block_height for t in lv.ledger()}
        tip = lv.tip()
        res = tally_all(lv.proposals(), lv.ledger(), tip)
        p = lv.proposals()[0]
        r = res[p.id]
        L = ["# Live run (second run, finality rule applied)", "",
             f"Transactions of the live scenario (`infra/live.py run`), {lv.net.name}, as the fund's watch-only "
             "wallet sees them. Amounts in ZEC; memos are what the fund's viewing key decrypts. "
             "The first run is kept in [LIVE_RUN_1.md](LIVE_RUN_1.md).", "",
             f"Started {run['started_at']}, phase 1 finished {run['phase1_at']}, spend and audit "
             f"{utc_now()} (UTC).", "",
             "| step | sent (UTC) | txid | height | ZEC | memo |", "|---|---|---|---|---|---|"]
        for s in st["steps"]:
            link = (f"[`{s['txid'][:16]}…`]({lv.net.explorer.format(txid=s['txid'])})" if lv.net.explorer
                    else f"`{s['txid'][:16]}…`")
            L.append(f"| {s['step']} | {s['at']} | {link} | {heights.get(s['txid']) or 'pending'} | "
                     f"{zec(s['amount_zat']) if s['amount_zat'] else 'fee only'} | `{s['memo'].replace('|', chr(92) + '|')}` |")
        if run.get("faucet_claim"):
            L += ["", f"Faucet claim at {run['faucet_claim']['at']} (txid {run['faucet_claim']['txid'][:16] or 'not given'}…)."]
        L += ["", f"Tally at height {tip}: P{p.id} `{p.campaign_slug}` **{r.status}**, yes {zec(r.yes_zat)} / no "
              f"{zec(r.no_zat)} ZEC, spent {zec(r.spent_zat)} of {zec(p.amount_zat)}, deadline {p.deadline_height}, "
              f"flags: {', '.join(r.flags) or 'none'}.", "",
              "## Rules applied", "",
              f"- Finality: a spend is allowed only when the result is final, i.e. the chain height is at least "
              f"deadline + {FINALITY_DEPTH} = {run['allowed_height']} (deadline {run['deadline_height']}). "
              f"The script waited for that height; the spend was mined at {run['spend_height']}, after it.",
              "- The spend carries a memo receipt (`OUT`) under the approved proposal P1 and is counted: "
              "no `before_deadline`, `before_finality`, `not_approved` or other flag.",
              "- The proposal text is pinned by its anchor transaction; the audit ran with the anchor required.",
              "- Every transaction of phase 1 was checked to be still mined before the spend (no reorg).",
              "- The audit below runs from the watch-only wallet of the fund's viewing key; it passed only "
              "with zero flagged spends.", "",
              "## Commands", "",
              "```", "python infra/live.py run --phase 1", "python infra/live.py run --phase 2 --wait", "```", "",
              "Steps are in [LIVE_RUN_HOWTO.md](LIVE_RUN_HOWTO.md).", "",
              "## Audit output", "", "```", audit_text.rstrip(), "```", ""]
        lv.record_file.parent.mkdir(parents=True, exist_ok=True)
        lv.record_file.write_text("\n".join(L), encoding="utf-8", newline="\n")
        self.out(f"wrote {lv.record_file}")
        self.update_numbers(run)

    def update_numbers(self, run: dict) -> None:
        root = self.lv.numbers_root
        if root is None:
            return
        from tools import project_numbers as pn

        text = (f"second run {run['phase2_at'][:10] if run.get('phase2_at') else utc_now()[:10]}: AUDIT PASS, spend "
                f"at height {run['spend_height']} (final from {run['allowed_height']}), 0 flagged spends")
        data = pn.load(root)
        data["live2_status"] = {"text": text, "source": "infra/live.py run --phase 2"}
        (Path(root) / pn.NUMBERS).write_text(json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=1) + "\n",
                                             encoding="utf-8")
        changed = pn.apply(Path(root), data)
        self.out(f"numbers: live2_status written; rewritten: {', '.join(changed) or 'nothing'}")


def fake_dry_run(a: argparse.Namespace) -> int:
    """Both phases against the in-memory fake wallets of tests/fake_zecd.py: no network, no secrets."""
    import tempfile

    sys.path.insert(0, str(ROOT / "tests"))
    from fake_zecd import World, wallets  # noqa: E402

    tmp = Path(tempfile.mkdtemp(prefix="live-dry-"))
    shutil.copyfile(ROOT / "infra" / "fund.json", tmp / "fund.json")
    world = World()

    http = FakeFaucetHttp(lambda: world.credit("donor", FAUCET_PAYOUT_ZAT))

    lv = Live(wallets(world), NETS["testnet"], fund_file=tmp / "fund.json", state_file=tmp / "secrets" / "live2.json",
              record_file=tmp / "LIVE_RUN.md", mine=world.mine, sleep=lambda s: None, poll=0, timeout=5,
              faucet=Faucet("dry-run://faucet", http, sleep=lambda s: None))
    for phase in (1, 2):
        b = argparse.Namespace(**{**vars(a), "phase": phase, "wait": True})
        rc = TwoPhase(lv, b).phase1() if phase == 1 else TwoPhase(lv, b).phase2()
        if rc:
            print(f"DRY RUN FAILED in phase {phase} (exit {rc})")
            return rc
    print(f"DRY RUN OK: both phases ran on fake wallets, nothing touched the network; files in {tmp}")
    return 0


class _Moved(Exception):
    pass


# --- CLI -----------------------------------------------------------------------------------


def _mor_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--mor-proof", action="append", default=[], metavar="PATH",
                   help="Mör proof file(s) or a directory of them (seals named by resolutions)")
    p.add_argument("--mor-seals", default=None, metavar="FILE",
                   help="the sealer's seal list (mor-seals/1) or an export of its wallet")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python infra/live.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--net", choices=sorted(NETS), default="testnet")
    ap.add_argument("--api", default=os.environ.get("LIVE_API", "http://127.0.0.1:8000"),
                    help="the running app; 'none' builds memos and links locally with core")
    ap.add_argument("--wallet-set", choices=sorted(WALLET_SETS), default="run1",
                    help="run2 = fresh fund2 + watch2 wallets (ports 18262/18272), infra/fund2.json, "
                         "state infra/secrets/live3-testnet.json; the donor wallet is shared")
    ap.add_argument("--donor-port", type=int, default=None,
                    help="RPC port of the donor wallet, instead of the wallet set's shared one")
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
    d.add_argument("--link-out", default=None, metavar="FILE", help="write the payment link here before paying")
    d.add_argument("--guard", default=None, metavar="POLICY", help="zip321-kit guard policy: pay only on ALLOW")
    d.add_argument("--no-wait", action="store_true")
    p = sub.add_parser("propose", help="publish a draft proposal and anchor it on chain")
    p.add_argument("--draft", type=int, required=True, help="id of a draft in the fund file")
    p.add_argument("--hours", type=float, default=DEFAULT_HOURS, help="voting time (block time is measured)")
    p.add_argument("--blocks", type=int, default=None, help="voting time in blocks (overrides --hours)")
    p.add_argument("--deadline-height", type=int, default=None, help="voting closes at this height (overrides "
                   "--blocks; one round = proposals with the same deadline)")
    p.add_argument("--review-until", type=int, default=None, help="zip1016: votes mined at or below this height "
                   "do not count (public review); recorded with the anchor step")
    p.add_argument("--quorum-zat", type=int, default=None, help="zip1016: absolute quorum (yes + no + abstain weight)")
    p.add_argument("--replace", action="store_true", help="re-publish a proposal that is not anchored yet")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-wait", action="store_true")
    v = sub.add_parser("vote", help="vote with the donor's next vote key")
    v.add_argument("--donor", required=True)
    v.add_argument("--proposal", type=int, required=True)
    v.add_argument("--choice", choices=("yes", "no"), required=True)
    v.add_argument("--force", action="store_true", help="send a vote the tally will not count: a plain vote under "
                   "secret_ballot (unsealed), after the deadline (late), from a code that never donated (no_weight), "
                   "for an unpublished proposal (unknown_proposal), naming another campaign (wrong_campaign), or "
                   "with another chain's key (bad_key)")
    v.add_argument("--slug", default=None, help="campaign the memo names (default: the proposal's)")
    v.add_argument("--key-of", default=None, metavar="LABEL", help="sign with this donor's or member's key chain "
                   "(another code's: bad_key, needs --force)")
    v.add_argument("--no-wait", action="store_true")
    rpl = sub.add_parser("replay", help="send a mined vote memo again in a new tx (stale_key; needs --force)")
    rpl.add_argument("--txid", required=True, help="the vote transaction to copy")
    rpl.add_argument("--force", action="store_true")
    rpl.add_argument("--no-wait", action="store_true")
    vs = sub.add_parser("votes", help="every vote memo with the status the tally gives it")
    vs.add_argument("--proposal", type=int, default=None)
    vc = sub.add_parser("vcommit", help="secret_ballot: a sealed vote, sha256(choice, salt), before the deadline")
    vc.add_argument("--donor", required=True)
    vc.add_argument("--proposal", type=int, required=True)
    vc.add_argument("--choice", choices=("yes", "no", "abstain"), required=True)
    vc.add_argument("--replace", action="store_true", help="commit again (the last commitment binds)")
    vc.add_argument("--no-wait", action="store_true")
    vr = sub.add_parser("vreveal", help="secret_ballot: open the donor's commitment in the reveal window")
    vr.add_argument("--donor", required=True)
    vr.add_argument("--proposal", type=int, required=True)
    vr.add_argument("--choice", choices=("yes", "no", "abstain"), default=None,
                    help="default: the committed choice (another one needs --force: reveal_mismatch)")
    vr.add_argument("--salt", default=None, help="default: the stored salt; 'new' = a fresh random one (needs --force)")
    vr.add_argument("--force", action="store_true", help="send a reveal the audit will not count")
    vr.add_argument("--no-wait", action="store_true")
    s = sub.add_parser("spend", help="fund -> recipient under an approved, final proposal")
    s.add_argument("--proposal", type=int, required=True)
    s.add_argument("--receipt", required=True, help="receipt text for the memo")
    s.add_argument("--to", default=None, help="recipient address (default: a fresh donor-wallet address)")
    s.add_argument("--amount-zat", type=int, default=None,
                   help=f"default: proposal amount - already spent - {FEE_RESERVE_ZAT} zat fee reserve")
    s.add_argument("--milestone", type=int, default=None, help="pay this milestone (memo OUT|P<id>|M<n>|receipt)")
    s.add_argument("--zip1016", default=None, metavar="QUORUM_ZAT:REVIEW_UNTIL",
                   help="check the tally under the campaign's zip1016 rule (refuses vetoed, no_quorum)")
    s.add_argument("--force", action="store_true", help="spend even if the tally does not approve it (never "
                                                         "overrides the FROST check)")
    s.add_argument("--frost", default=None, metavar="AUTH.json",
                   help="the 2-of-3 FROST authorization of exactly this payout (frost-sign); required when the fund "
                        "file's FROST record covers the campaign")
    s.add_argument("--no-wait", action="store_true")
    fk = sub.add_parser("frost-keygen", help="FROST 2 of 3: key generation once, shares under --dir, group key into "
                                             "the fund file")
    fk.add_argument("--dir", required=True, help="folder for the shares: infra/secrets/... (gitignored) or outside")
    fk.add_argument("--campaign", action="append", required=True, help="campaign whose payouts need the authorization")
    fs = sub.add_parser("frost-sign", help="FROST: the named treasurers sign one payout of an approved, final proposal")
    fs.add_argument("--proposal", type=int, required=True)
    fs.add_argument("--signers", required=True, help="treasurer numbers, e.g. 1,2")
    fs.add_argument("--dir", required=True, help="the shares' folder (frost-keygen --dir)")
    fs.add_argument("--out", required=True, help="where to write the authorization (public JSON)")
    fs.add_argument("--amount-zat", type=int, default=None, help="default: what spend would pay")
    fs.add_argument("--milestone", type=int, default=None)
    fs.add_argument("--lone", action="store_true", help="what one treasurer can sign alone (spend refuses it)")
    _mor_args(s)
    mb = sub.add_parser("member", help="a new committee member: key chain seed in the state file, prints its code")
    mb.add_argument("--label", required=True, help="label for this member in the run (R1, R2, ...)")
    dr = sub.add_parser("draw", help="review_draw: pin block, draw block hash, the reviewers drawn, their memos")
    dr.add_argument("--proposal", type=int, required=True)
    rc = sub.add_parser("rcommit", help="review_commit_reveal: a drawn member commits to sha256(opinion, salt)")
    rc.add_argument("--member", required=True)
    rc.add_argument("--proposal", type=int, required=True)
    rc.add_argument("--opinion", choices=("approve", "veto"), required=True)
    rc.add_argument("--no-wait", action="store_true")
    rr = sub.add_parser("rreveal", help="review_commit_reveal: open the member's commitment after the commit phase")
    rr.add_argument("--member", required=True)
    rr.add_argument("--proposal", type=int, required=True)
    rr.add_argument("--no-wait", action="store_true")
    ds = sub.add_parser("dispute", help="dispute_window: a donor disputes the proposal's latest payout")
    ds.add_argument("--donor", required=True)
    ds.add_argument("--proposal", type=int, required=True)
    ds.add_argument("--reason", required=True, choices=("not_delivered", "poor_quality", "over_paid",
                                                         "wrong_recipient", "false_report", "conflict", "other"))
    ds.add_argument("--no-wait", action="store_true")
    rs = sub.add_parser("resolve", help="dispute_window: a committee member closes the open dispute, naming the "
                                        "Mör seal of the written reasoning")
    rs.add_argument("--member", required=True)
    rs.add_argument("--proposal", type=int, required=True)
    rs.add_argument("--decision", choices=("uphold", "reverse"), required=True)
    rs.add_argument("--proof", required=True, help="the Mör proof file of the reasoning (*.mor-proof.json)")
    rs.add_argument("--no-wait", action="store_true")
    _mor_args(rs)
    vt = sub.add_parser("veto", help="zip1016: the fund vetoes a proposal (VETO memo with the reason's sha256)")
    vt.add_argument("--proposal", type=int, required=True)
    vt.add_argument("--reason", required=True, help="the reason text; only its sha256 goes on chain")
    vt.add_argument("--dry-run", action="store_true")
    vt.add_argument("--no-wait", action="store_true")
    rp = sub.add_parser("report", help="zip1016: the fund pins a milestone report (RPT memo with its sha256)")
    rp.add_argument("--proposal", type=int, required=True)
    rp.add_argument("--milestone", type=int, required=True)
    rp.add_argument("--report", required=True, help="the report text; only its sha256 goes on chain")
    rp.add_argument("--dry-run", action="store_true")
    rp.add_argument("--no-wait", action="store_true")
    sub.add_parser("audit", help="recount from the watch-only wallet and compare with the app")
    r = sub.add_parser("record", help="append this run's txids and explorer links to docs/LIVE_RUN.md")
    r.add_argument("--note", default="")
    u = sub.add_parser("run", help="resumable two-phase live run: phase 1 until the spend height, phase 2 spends and audits")
    u.add_argument("--phase", type=int, choices=(1, 2), default=None)
    u.add_argument("--dry-run", action="store_true", help="both phases on fake wallets, no network")
    u.add_argument("--hours", type=float, default=DEFAULT_HOURS, help="voting time (phase 1)")
    u.add_argument("--blocks", type=int, default=None, help="voting time in blocks (overrides --hours)")
    u.add_argument("--receipt", default="run 2: 30 kg dry food, invoice 12", help="receipt text of the spend")
    u.add_argument("--wait", action="store_true", help="phase 2: wait until the allowed height")
    u.add_argument("--wait-max", type=float, default=14400.0, help="seconds --wait may take")
    u.add_argument("--faucet-url", default=DEFAULT_FAUCET, help="faucet base URL (one claim of 0.125 TAZ per address and IP per 24 h)")
    u.add_argument("--no-faucet", action="store_true", help="never contact a faucet; fund the donor wallet by hand (about 0.06 TAZ is enough)")
    m = sub.add_parser("mine", help="regtest only: mine N blocks")
    m.add_argument("blocks", type=int)
    return ap


def build_live(a: argparse.Namespace) -> Live:
    ws = getattr(a, "wallet_set", "run1")
    net = net_for(a.net, ws)
    if getattr(a, "donor_port", None):  # a donor wallet of its own (the shared one may be in use by another run)
        net = dataclasses.replace(net, ports={**net.ports, "donor": a.donor_port})
    rpcs = {name: ZecdRpc(f"http://127.0.0.1:{port}/", "zec", resolve_password(net, name), timeout=120)
            for name, port in net.ports.items()}
    fund_file = a.fund_file or (ROOT / "infra" / "fund.json" if net.name == "testnet"
                                else ROOT / "infra" / "secrets" / f"live-{net.name}.fund.json")
    run = a.cmd == "run"
    if run and not a.fund_file:  # a working copy: infra/fund.json is only read
        fund_file = ROOT / "infra" / "secrets" / f"live2-{net.name}.fund.json"
    state = a.state or ROOT / "infra" / "secrets" / f"live{'2' if run else ''}-{net.name}.json"
    template = ROOT / "infra" / "fund.json"
    if ws != "run1" and net.name == "testnet":  # a fresh fund: its own file is the one the API serves
        spec = WALLET_SETS[ws]
        template = ROOT / spec["fund_file"]
        fund_file = a.fund_file or template
        state = a.state or ROOT / spec["state"]
    api = None if str(a.api).lower() == "none" else Api(a.api)
    return Live(rpcs, net, fund_file=fund_file, state_file=state, record_file=a.record_file, api=api,
                mine=zebra_miner(net.zebra_url) if net.zebra_url else None,
                poll=2.0 if net.zebra_url else 15.0, timeout=a.timeout,
                faucet=Faucet(a.faucet_url) if run and not a.no_faucet and net.name == "testnet" else None,
                numbers_root=ROOT if run else None, fund_template=template,
                external_verify=(lambda: _tools_verify(net, fund_file, resolve_password(net))) if run else None)


def _tools_verify(net: Net, fund_file: Path, password: str) -> tuple[int, str]:
    """`python -m tools verify --zecd` against the watch-only wallet; the password goes by environment."""
    env = {**os.environ, "PYTHONUTF8": "1", "ZECD_URL": f"http://127.0.0.1:{net.ports['watch']}/",
           "ZECD_RPC_PASSWORD": password}
    p = subprocess.run([sys.executable, "-m", "tools", "verify", "--zecd", "--fund", str(fund_file), "--require-anchor",
                        "--network", net.name], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return p.returncode, (p.stdout + p.stderr).replace(password, "***")


def main(argv: list[str] | None = None, live: Live | None = None) -> int:
    a = parser().parse_args(argv)
    out = live.out if live else print
    try:
        if a.cmd == "run" and a.dry_run:
            return fake_dry_run(a)
        live = live or build_live(a)
        return getattr(live, f"cmd_{a.cmd.replace('-', '_')}")(a)
    except Refused as e:
        out(f"REFUSED {e}")
        return 2
    except (Failed, ZecdError, ValueError) as e:  # ValueError: MemoError, Zip321Error, bad JSON
        out(f"FAILED {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
