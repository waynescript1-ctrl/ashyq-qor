"""Paid only after a sealed report: check a milestone payout's Mör seal offline.

Campaign rule ``milestone_needs_seal`` (core/governance.py). A milestone payout's receipt names the seal of the
milestone's report, ``AQ1|slug|OUT|P<id>|M<n>|MOR1:<seal txid>:<commitment> ...``. :class:`MorSeals` answers,
with no network:

1. a Mör proof file (``mor-proof/1``) holds that commitment, and its Merkle path rebuilds the proof's root
   (RFC 9162 inclusion proof, the same tree as Mör's ``mor/hashing.py``);
2. the proof names the same seal transaction as the receipt;
3. that transaction is in the sealer's exported seal transactions (Mör's ``mor-seals/1`` list, or an
   ``ashyq-qor-export/1`` file of the sealer's wallet) and its memo is ``MOR1|<that root>|B<size>``;
4. the seal was mined in a block below the payout's block;
5. no other milestone was paid against the same sealed document.

Any failure gives the payout the flag ``paid_without_sealed_report`` (not counted), with the reason in
``seal.why``. What a pass shows: the report with this commitment existed, unchanged, no later than the seal's
block, and the fund paid after that. What it does not show: that the report is true or good enough; that the
seal list is the sealer's whole history (it is an export, as Mör's README says: confirm the txid and height
with ``mor verify --ufvk-file`` against your own watch-only wallet); who wrote the report.

    python -m core.audit verify --from-export E.json --milestone-needs-seal SLUG \\
        --mor-proof proofs/ --mor-seals seals.testnet.json
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Iterable

PROOF_FORMAT = "mor-proof/1"
SEALS_FORMAT = "mor-seals/1"
EXPORT_FORMAT = "ashyq-qor-export/1"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_BATCH_MEMO = re.compile(r"^MOR1\|([0-9a-f]{64})\|B([1-9][0-9]{0,6})(?:\|R[0-9a-f]{64})?$")
_FILE_MEMO = re.compile(r"^MOR1\|([0-9a-f]{64})(?:\|S)?(?:\|R[0-9a-f]{64})?$")

WHY = {
    "no_reference": "the receipt names no seal (MOR1:<txid>:<commitment>)",
    "no_proof": "no Mör proof file holds this document hash",
    "bad_path": "the proof's Merkle path does not rebuild its root",
    "other_txid": "the proof belongs to another seal transaction",
    "seal_tx_unknown": "the seal transaction is not in the sealer's exported transactions",
    "root_not_in_memo": "the seal transaction's memo does not commit to this root",
    "seal_not_mined": "the seal transaction is not mined",
    "sealed_after_payment": "the seal was mined in the payout's block or later",
    "seal_reused": "this sealed document was already used for another milestone",
}


# --- RFC 9162 Merkle inclusion, as Mör's mor/hashing.py (copied, not imported: no dependency) --------------


def _leaf(c: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + c).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def root_from_path(commitment: str, index: int, size: int, path: list[str]) -> str | None:
    """RFC 9162 2.1.3.2: the root from one leaf and its audit path; None if the path is malformed."""
    try:
        if not 0 <= index < size:
            return None
        fn, sn = index, size - 1
        r = _leaf(bytes.fromhex(commitment))
        for p_hex in path:
            p = bytes.fromhex(p_hex)
            if sn == 0 or len(p) != 32:
                return None
            if fn & 1 or fn == sn:
                r = _node(p, r)
                if not fn & 1:
                    while not fn & 1 and fn != 0:
                        fn >>= 1
                        sn >>= 1
            else:
                r = _node(r, p)
            fn >>= 1
            sn >>= 1
        return r.hex() if sn == 0 else None
    except (ValueError, TypeError):
        return None


def proof_txid(proof: dict[str, Any]) -> str:
    sealed = proof.get("sealed") if isinstance(proof.get("sealed"), dict) else {}
    return str(proof.get("txid") or sealed.get("txid") or "").lower()


def seal_memo_root(memo: str) -> tuple[str, int] | None:
    """(root or commitment, leaves) of a Mör seal memo; a single-file seal is a tree of one leaf (its root is
    then the leaf hash, not the commitment, so a single seal is matched by commitment below)."""
    text = (memo or "").rstrip("\x00").strip()
    m = _BATCH_MEMO.match(text)
    if m:
        return m.group(1), int(m.group(2))
    m = _FILE_MEMO.match(text)
    if m:
        return m.group(1), 0
    return None


# --- the evidence ---------------------------------------------------------------------------------


class MorSeals:
    """Mör proofs and the sealer's seal transactions; call it as the ``seal_rules`` check of ``tally_all``.

    ``proofs``: ``mor-proof/1`` dicts. ``seal_txs``: ``{txid: {"height": int | None, "memo": str}}``.
    Reuse is judged in chain order: the first (proposal, milestone) paid against a commitment owns it.
    """

    def __init__(self, proofs: Iterable[dict[str, Any]], seal_txs: dict[str, dict[str, Any]]):
        self.proofs: dict[str, list[dict[str, Any]]] = {}
        for p in proofs:
            if isinstance(p, dict) and p.get("format") == PROOF_FORMAT and _HEX64.match(str(p.get("commitment", ""))):
                self.proofs.setdefault(p["commitment"], []).append(p)
        self.seal_txs = {str(k).lower(): v for k, v in seal_txs.items()}
        self.owner: dict[str, tuple[int, int]] = {}  # commitment -> (proposal, milestone) that used it first

    def verify(self, ref: tuple[str, str] | None, height: int) -> dict[str, Any]:
        """The checks 1 to 4 for one reference (reuse is :meth:`__call__`'s)."""
        if ref is None:
            return {"ok": False, "why": "no_reference"}
        txid, commitment = ref
        out: dict[str, Any] = {"ok": False, "txid": txid, "commitment": commitment}
        candidates = self.proofs.get(commitment, [])
        if not candidates:
            return dict(out, why="no_proof")
        why = "no_proof"
        for proof in candidates:  # the receipt's txid picks the proof when one document was sealed twice
            try:
                root = root_from_path(commitment, int(proof["index"]), int(proof["size"]), list(proof["path"]))
            except (KeyError, ValueError, TypeError):
                root = None
            if root is None or root != proof.get("root"):
                why = "bad_path"
                continue
            if proof.get("memo") is not None and seal_memo_root(str(proof["memo"])) != (root, int(proof["size"])):
                why = "bad_path"  # the proof's own memo names another root or size
                continue
            if proof_txid(proof) != txid:
                why = "other_txid"
                continue
            tx = self.seal_txs.get(txid)
            if tx is None:
                return dict(out, why="seal_tx_unknown", root=root)
            if seal_memo_root(str(tx.get("memo") or "")) != (root, int(proof["size"])):
                return dict(out, why="root_not_in_memo", root=root)
            h = tx.get("height")
            if not isinstance(h, int):
                return dict(out, why="seal_not_mined", root=root)
            if h >= height:
                return dict(out, why="sealed_after_payment", root=root, seal_height=h)
            return dict(out, ok=True, why="", root=root, seal_height=h, leaf=int(proof["index"]) + 1,
                        leaves=int(proof["size"]))
        return dict(out, why=why)

    def __call__(self, proposal_id: int, milestone: int, ref: tuple[str, str] | None, height: int) -> dict[str, Any]:
        res = self.verify(ref, height)
        if res["ok"]:
            first = self.owner.setdefault(res["commitment"], (proposal_id, milestone))
            if first != (proposal_id, milestone):
                res = dict(res, ok=False, why="seal_reused", used_by=f"P{first[0]} M{first[1]}")
        return res


def seal_txs_from_doc(doc: Any) -> dict[str, dict[str, Any]]:
    """Seal transactions from Mör's ``mor-seals/1`` list or an ``ashyq-qor-export/1`` file of the sealer's wallet
    (its ``out`` rows: only the spending key can send them)."""
    if not isinstance(doc, dict):
        raise ValueError("a seal list must be a JSON object")
    out: dict[str, dict[str, Any]] = {}
    if doc.get("format") == SEALS_FORMAT:
        for s in doc.get("seals", []):
            if isinstance(s, dict) and _HEX64.match(str(s.get("txid", "")).lower()):
                h = s.get("height")
                out[str(s["txid"]).lower()] = {"height": h if type(h) is int else None, "memo": str(s.get("memo") or "")}
        return out
    if doc.get("format") == EXPORT_FORMAT:
        from .audit import ExportChain  # checks rows_sha256

        for t in ExportChain(doc).list_transactions():
            if t.direction == "out" and seal_memo_root(t.memo_raw):
                out[t.txid.lower()] = {"height": t.block_height, "memo": t.memo_raw}
        return out
    raise ValueError(f"not a {SEALS_FORMAT} or {EXPORT_FORMAT} file")


def load_proofs(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    """Proof files, or directories of them (``*.mor-proof.json``, sorted)."""
    out = []
    for p in map(Path, paths):
        files = sorted(p.glob("*.mor-proof.json")) if p.is_dir() else [p]
        for f in files:
            doc = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or doc.get("format") != PROOF_FORMAT:
                raise ValueError(f"{f.name}: not a {PROOF_FORMAT} file")
            out.append(doc)
    return out


def load_mor(proof_paths: Iterable[str | Path], seals_path: str | Path) -> MorSeals:
    return MorSeals(load_proofs(proof_paths), seal_txs_from_doc(json.loads(Path(seals_path).read_text(encoding="utf-8"))))


# --- payouts cite the last period seal (rule payout_needs_period_seal) ------------------------------------------

SEALS_MANIFEST_FORMAT = "ashyq-qor-seals/1"  # tools/seal.py writes it: docs/seals/<period>/manifest.json
MANIFEST_NAME = "manifest.json"

PERIOD_WHY = {
    "no_reference": "the receipt does not end with SEAL:<seal txid>:<manifest root>",
    "no_manifest": "the period has no readable seal manifest",
    "manifest_other_period": "the manifest is not this period's",
    "report_not_sealed": "the period's quarterly report is not in the sealed manifest",
    "file_changed": "a sealed file does not match its manifest and Mör proof",
    "no_seal_list": "the manifest has no readable seal list",
    "seal_tx_unknown": "the seal transaction is not in the sealer's exported seal list",
    "root_not_in_memo": "the seal transaction's memo does not commit to the manifest root",
    "seal_not_mined": "the seal transaction is not mined",
    "block_mismatch": "the seal list and the manifest name different blocks",
    "sealed_before_period_end": "the seal was mined before the period ended",
    "other_period": "the receipt cites the seal of another period",
    "wrong_seal": "the receipt cites a seal transaction that is not the period's",
    "root_mismatch": "the receipt's root is not the manifest root",
    "sealed_after_payment": "the seal was mined in the payout's block or later",
    "earlier_period_unsealed": "an earlier ended period has no verified seal before the payout",
}


def _commit(data: bytes, salt: str | None) -> str:
    """Mör's commitment: sha256(salt || bytes), or sha256(bytes) unsalted (mor/hashing.py)."""
    h = hashlib.sha256()
    if salt:
        h.update(bytes.fromhex(salt))
    h.update(data)
    return h.hexdigest()


def sealed_file_problem(sealdir: Path, f: dict[str, Any], root: str | None, txid: str) -> str:
    """One file of a seal manifest against its bytes and Mör proof: '' when it checks, else why not."""
    p = sealdir / str(f.get("file", ""))
    if not p.is_file():
        return "file missing"
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != f.get("sha256"):
        return "changed since it was sealed (sha256 differs from the manifest)"
    try:
        proof = json.loads((sealdir / str(f.get("proof", ""))).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "proof missing or unreadable"
    try:
        c = _commit(data, proof.get("salt"))
    except ValueError:
        return "proof salt is not hex"
    if c != proof.get("commitment") or c != f.get("commitment"):
        return "the file does not match its proof's commitment"
    try:
        r = root_from_path(c, int(proof["index"]), int(proof["size"]), list(proof["path"]))
    except (KeyError, TypeError, ValueError):
        r = None
    if r is None or r != proof.get("root") or r != root:
        return "the proof's Merkle path does not rebuild the manifest's root"
    if int(proof["index"]) + 1 != f.get("leaf") or int(proof["size"]) != f.get("leaves"):
        return "leaf position differs from the manifest"
    if txid and proof_txid(proof) != txid:
        return "the proof names another seal transaction"
    return ""


def quarterly_report_name(from_height: int, to_height: int) -> str:
    """The file name ``python -m tools quarterly --from H --to H`` writes (tools/quarterly.py ``write``)."""
    return f"quarterly-{from_height}-{to_height}.md"


class PeriodSeals:
    """The check of rule ``payout_needs_period_seal`` for one campaign: ``check(ref, height)`` for ``tally_all``.

    ``rule``: a :class:`core.governance.PeriodSealRule` (the declared periods). ``seals_dir``: the folder holding one
    sealed period per sub-folder, ``<label>/manifest.json`` as ``python -m tools seal`` writes it (docs/seals/).
    Offline: the manifest's files, their Mör proofs and the exported seal list ``seals.json`` beside them.
    """

    def __init__(self, rule: Any, seals_dir: str | Path):
        self.rule = rule
        self.dir = Path(seals_dir)
        self._ev: dict[str, dict[str, Any]] = {}

    def evidence(self, label: str, lo: int, hi: int) -> dict[str, Any]:
        """Is period ``label`` (blocks lo..hi) sealed: its manifest intact, holding its quarterly report, and its
        root in the memo of a mined seal transaction above ``hi``? Cached per period."""
        if label not in self._ev:
            self._ev[label] = dict(self._evidence(label, lo, hi), period=label)
        return self._ev[label]

    def _evidence(self, label: str, lo: int, hi: int) -> dict[str, Any]:
        sealdir = self.dir / label
        try:
            m = json.loads((sealdir / MANIFEST_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "why": "no_manifest"}
        if not isinstance(m, dict) or m.get("format") != SEALS_MANIFEST_FORMAT or m.get("period") != label:
            return {"ok": False, "why": "manifest_other_period"}
        root, txid = str(m.get("root") or ""), str(m.get("txid") or "").lower()
        out: dict[str, Any] = {"ok": False, "txid": txid, "root": root}
        files = [f for f in m.get("files") or [] if isinstance(f, dict)]
        want = quarterly_report_name(lo, hi)
        if not any(str(f.get("file", "")).rsplit("/", 1)[-1] == want for f in files):
            return dict(out, why="report_not_sealed", detail=want)
        for f in files:  # every sealed file, the report among them
            problem = sealed_file_problem(sealdir, f, root, txid)
            if problem:
                return dict(out, why="file_changed", detail=f"{f.get('file')}: {problem}")
        try:
            txs = seal_txs_from_doc(json.loads((sealdir / str(m.get("seal_list") or "")).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return dict(out, why="no_seal_list")
        tx = txs.get(txid)
        if not _HEX64.match(txid) or tx is None:
            return dict(out, why="seal_tx_unknown")
        if seal_memo_root(str(tx.get("memo") or "")) != (root, int(m.get("leaves") or 0)):
            return dict(out, why="root_not_in_memo")
        h = tx.get("height")
        if not isinstance(h, int):
            return dict(out, why="seal_not_mined")
        if h != m.get("block"):
            return dict(out, why="block_mismatch", seal_height=h)
        if h <= hi:
            return dict(out, why="sealed_before_period_end", seal_height=h)
        return dict(out, ok=True, why="", seal_height=h)

    def __call__(self, ref: tuple[str, str] | None, height: int) -> dict[str, Any] | None:
        ended = self.rule.ended(height)
        if not ended:
            return None  # no period has ended below this payout: nothing to cite yet
        label, lo, hi = ended[-1]
        ev = self.evidence(label, lo, hi)
        base = {"ok": False, "period": label}
        if ref is None:
            return dict(base, why="no_reference")
        txid, root = ref
        base.update(txid=txid, root=root)
        if ev.get("txid") is not None and txid != ev["txid"]:
            others = [p for p in ended[:-1] if self.evidence(*p).get("txid") == txid]
            return dict(base, why="other_period" if others else "wrong_seal")
        if not ev["ok"]:
            return dict(base, why=ev["why"], **({"detail": ev["detail"]} if "detail" in ev else {}))
        if root != ev["root"]:
            return dict(base, why="root_mismatch")
        if ev["seal_height"] >= height:
            return dict(base, why="sealed_after_payment", seal_height=ev["seal_height"])
        for p in ended[:-1]:  # the periods before it: each sealed before this payout too
            e = self.evidence(*p)
            if not e["ok"] or e["seal_height"] >= height:
                return dict(base, why="earlier_period_unsealed", detail=p[0])
        return dict(base, ok=True, why="", seal_height=ev["seal_height"])


def load_period_seals(rules: dict[str, Any], seals_dir: str | Path) -> dict[str, PeriodSeals]:
    """``{slug: PeriodSeals}`` from ``{slug: PeriodSealRule}``, all reading one seals folder."""
    return {s: PeriodSeals(r, seals_dir) for s, r in rules.items()}


def period_seal_line(slug: str, checked: list[dict[str, Any]]) -> tuple[str, bool, str]:
    """The audit line of one campaign under the rule: every payout after an ended period cites its verified seal.
    ``checked``: ``{"txid", "period_seal"}`` per payout that needed a seal."""
    bad = [c for c in checked if not c["period_seal"].get("ok")]
    name = f"{slug}: payouts cite the last period seal"
    if not bad:
        return (name, True, f"{len(checked)} payout(s) after an ended period, each citing its verified seal"
                if checked else "no payout after an ended period")
    return (name, False, "paid without the period seal: " + ", ".join(
        f"{c['txid'][:12]} {c['period_seal'].get('period')} ({c['period_seal']['why']})" for c in bad))


def seal_check_line(pid: int, t: dict[str, Any]) -> tuple[str, bool, str]:
    """The audit line of one proposal under the rule: every milestone payout has a verified seal."""
    sealed = [s for s in t["spends"] if "seal" in s]
    bad = [s for s in sealed if not s["seal"].get("ok")]
    if not bad:
        return (f"P{pid} milestone reports sealed", True,
                f"{len(sealed)} milestone payout(s), each after a verified seal" if sealed else "no milestone payouts")
    return (f"P{pid} milestone reports sealed", False,
            "paid without a sealed report: " + ", ".join(f"{s['txid'][:12]} M{s.get('milestone')} ({s['seal']['why']})"
                                                          for s in bad))
