"""python -m tools seal: the fund seals its own public outputs with Mör, and anyone checks them offline.

  seal [--period P] [--doc FILE ...]            copy the period's public documents to docs/seals/<P>/documents/
       [--chain zecd --rpc URL --env-file F]    and seal them as ONE Mör batch (one memo MOR1|<root>|B<n>)
       [--ufvk-file K] [--wait SECONDS]         then record the seal's txid and block in every proof
       [--dry-run]                              Merkle root and proofs only, nothing sent
  seal --anchor --period P [--chain ...]        later: look the seal up (mined?) and finish the manifest
  seal --verify [--period P | --all]            offline: every file of the manifest against its proof and the
                                                exported seal list (core/audit_seal.py), PASS/FAIL per file

What is sealed by default (the public outputs of the current period): the quarterly report (.md and .csv)
and the export it is computed from, the public books of the paid AI reports, the delivered paid report texts
and their books, and the ZCG replay report. All of them are public, so the batch manifest with its salts is
published too.

Mör is our sister project (a separate repository). It is used as a library when ``import mor`` works, else
as ``python -m mor`` from its folder: ``--mor DIR``, ``MOR_REPO``, or a folder named ``mor`` next to this
repository (or next to one of its parents). If none is found the command stops with an error: it never
writes a seal it did not make. Docs: docs/SEALING.md.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.audit_seal import root_from_path, seal_memo_root, seal_txs_from_doc

ROOT = Path(__file__).resolve().parent.parent
SEALS_DIR = ROOT / "docs" / "seals"
FORMAT = "ashyq-qor-seals/1"
MANIFEST = "manifest.json"
BATCH = "documents.mor-batch.json"
SEAL_LIST = "seals.json"
PROOF_SUFFIX = ".mor-proof.json"

# the public outputs of the current period (the live round on testnet), repository paths
DEFAULT_DOCS = [
    "docs/runs/live-round/quarterly-4762185-4762252.md",
    "docs/runs/live-round/quarterly-4762185-4762252.csv",
    "docs/runs/live-round.audit.json",
    "docs/runs/paid-report-books.public.json",
    "docs/runs/paid-report-live.reports.txt",
    "docs/runs/paid-report-live.books.txt",
    "docs/zcg_replay/REPORT.md",
]


class SealError(Exception):
    """A clear stop: missing Mör, a failed Mör call, a manifest that does not fit."""


def default_period(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{now.year}-Q{(now.month - 1) // 3 + 1}"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _commit(data: bytes, salt: str | None) -> str:
    """Mör's commitment: sha256(salt || bytes), or sha256(bytes) unsalted (mor/hashing.py)."""
    h = hashlib.sha256()
    if salt:
        h.update(bytes.fromhex(salt))
    h.update(data)
    return h.hexdigest()


def _write_json(p: Path, doc: dict[str, Any]) -> None:
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# --- Mör: library or sibling repository ---------------------------------------------------------


def find_mor_repo(explicit: str | None = None, start: Path = ROOT) -> Path | None:
    """The Mör repository folder (one holding mor/cli.py): --mor, MOR_REPO, or a ``mor`` folder next to this
    repository or next to one of its parents (a git worktree sits a few levels below the checkout)."""
    def ok(p: Path) -> bool:
        return (p / "mor" / "cli.py").is_file()

    for c in (explicit, os.environ.get("MOR_REPO")):
        if c:
            return Path(c).resolve() if ok(Path(c)) else None  # named but wrong: no silent fallback
    for parent in [start, *start.parents][:8]:
        if ok(parent.parent / "mor"):
            return (parent.parent / "mor").resolve()
    return None


Runner = Callable[[list[str]], tuple[int, str]]


def mor_runner(explicit: str | None = None) -> tuple[Runner, str]:
    """A function running one Mör command (argv after ``python -m mor``) -> (exit code, output), and how."""
    spec = importlib.util.find_spec("mor") if explicit is None and not os.environ.get("MOR_REPO") else None
    if spec is not None and importlib.util.find_spec("mor.cli") is not None:
        from mor import cli as mor_cli  # type: ignore[import-not-found]

        def run_lib(argv: list[str]) -> tuple[int, str]:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = mor_cli.main(argv)
            return rc, buf.getvalue()

        return run_lib, "library (import mor)"
    repo = find_mor_repo(explicit)
    if repo is None:
        where = explicit or os.environ.get("MOR_REPO") or f"a folder 'mor' next to {ROOT}"
        raise SealError(f"Mör not found ({where}): clone the Mör repository next to this one, or pass --mor DIR "
                        "or set MOR_REPO. Nothing was sealed.")

    def run_sub(argv: list[str]) -> tuple[int, str]:
        env = {**os.environ, "PYTHONPATH": str(repo) + os.pathsep + os.environ.get("PYTHONPATH", ""),
               "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, "-m", "mor", *argv], cwd=str(ROOT), env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode, r.stdout + r.stderr

    return run_sub, f"python -m mor (repository {repo.name}/)"  # no local path in a published manifest


def _call(run: Runner, argv: list[str]) -> str:
    rc, out = run(argv)
    if rc != 0:
        raise SealError(f"mor {argv[0]} failed (exit {rc}): {out.strip()[-600:]}")
    return out


# --- collect and seal ---------------------------------------------------------------------------


def collect(docs: list[str], dest: Path, root: Path = ROOT) -> list[dict[str, str]]:
    """Copy each public document byte for byte into ``dest``; names must not collide."""
    if dest.exists() and any(dest.iterdir()):
        raise SealError(f"{dest} is not empty: this period was sealed already (use another --period)")
    dest.mkdir(parents=True, exist_ok=True)
    out, seen = [], set()
    for d in docs:
        src = (root / d) if not Path(d).is_absolute() else Path(d)
        if not src.is_file():
            raise SealError(f"document not found: {d}")
        if src.name in seen:
            raise SealError(f"two documents named {src.name}")
        seen.add(src.name)
        shutil.copyfile(src, dest / src.name)
        try:
            rel = src.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = src.name
        out.append({"file": f"documents/{src.name}", "source": rel})
    return out


def chain_args(a: argparse.Namespace, sealdir: Path) -> list[str]:
    if a.chain == "mock":
        return ["--chain", "mock", "--mock-dir", str(sealdir / ".mor-mock")]
    out = ["--chain", "zecd"]
    if a.rpc:
        out += ["--rpc", a.rpc]
    if a.env_file:
        out += ["--env-file", str(Path(a.env_file).resolve())]
    return out


def build_manifest(sealdir: Path, period: str, entries: list[dict[str, str]], how: str) -> dict[str, Any]:
    """The manifest from Mör's batch file and proofs: one row per document (file, sha256, leaf, root, txid, block)."""
    batch = json.loads((sealdir / BATCH).read_text(encoding="utf-8"))
    seals_doc = None
    if (sealdir / SEAL_LIST).is_file():
        seals_doc = json.loads((sealdir / SEAL_LIST).read_text(encoding="utf-8"))
    txid = batch.get("txid")
    block = None
    files = []
    by_name = {f["name"]: i for i, f in enumerate(batch["files"])}
    for e in entries:
        name = e["file"].split("/", 1)[1]
        i = by_name[name]
        proof_rel = f"proofs/{name}{PROOF_SUFFIX}"
        proof = json.loads((sealdir / proof_rel).read_text(encoding="utf-8"))
        sealed = proof.get("sealed") or {}
        if sealed.get("height") is not None:
            block = sealed["height"]
        files.append({"file": e["file"], "source": e["source"], "sha256": sha256_file(sealdir / e["file"]),
                      "commitment": proof["commitment"], "leaf": i + 1, "leaves": len(batch["files"]),
                      "root": batch["root"], "txid": txid, "block": sealed.get("height"), "proof": proof_rel})
    return {"format": FORMAT, "period": period, "made_at": _now(), "made_with": how, "memo": batch.get("memo"),
            "root": batch["root"], "leaves": len(batch["files"]), "txid": txid, "block": block,
            "network": (seals_doc or {}).get("network"), "batch": BATCH,
            "seal_list": SEAL_LIST if seals_doc else None, "files": files}


def anchor(run: Runner, a: argparse.Namespace, sealdir: Path) -> bool:
    """Record where the batch's root was mined, in every proof, and export the sealer's seal list."""
    if not a.ufvk_file:
        return False
    ca = chain_args(a, sealdir)
    _call(run, ["proofs", str(sealdir / BATCH), "--ufvk-file", str(Path(a.ufvk_file).resolve()),
                "--out", str(sealdir / "proofs"), *ca])
    _call(run, ["export", "--ufvk-file", str(Path(a.ufvk_file).resolve()), "-o", str(sealdir / SEAL_LIST), *ca])
    proof = next(iter(sorted((sealdir / "proofs").glob(f"*{PROOF_SUFFIX}"))))
    return bool(json.loads(proof.read_text(encoding="utf-8")).get("sealed"))


def cmd_seal(a: argparse.Namespace, run: Runner | None = None, how: str = "") -> int:
    period = a.period or default_period()
    sealdir = Path(a.out or SEALS_DIR) / period
    if run is None:
        run, how = mor_runner(a.mor)  # before touching anything: no Mör, no files
    if (sealdir / MANIFEST).exists():
        raise SealError(f"{sealdir / MANIFEST} exists: this period is sealed (use --anchor or --verify)")
    entries = collect(a.doc or DEFAULT_DOCS, sealdir / "documents")
    argv = ["batch", str(sealdir / "documents"), "--salt", "--out", str(sealdir / BATCH),
            "--proofs", str(sealdir / "proofs")]
    if a.dry_run:
        argv.append("--dry-run")
    print(f"sealing {len(entries)} public documents of {period} with Mör ({how})")
    try:
        out = _call(run, argv + ([] if a.dry_run else chain_args(a, sealdir)))
    except SealError:
        shutil.rmtree(sealdir / "documents", ignore_errors=True)  # nothing sent: leave no half period behind
        raise
    print(out.rstrip())
    (sealdir / ".gitattributes").write_text("* -text\n", encoding="utf-8", newline="\n")
    mined = False
    if not a.dry_run:
        deadline = time.monotonic() + max(0.0, a.wait)
        while True:
            mined = anchor(run, a, sealdir)
            if mined or time.monotonic() >= deadline:
                break
            time.sleep(min(30.0, a.interval))
    m = build_manifest(sealdir, period, entries, how)
    _write_json(sealdir / MANIFEST, m)
    print(f"manifest: {sealdir / MANIFEST}  root {m['root']}  txid {m['txid'] or '-'}  block {m['block'] or '-'}")
    if not a.dry_run and not mined:
        print(f"not mined yet (or no --ufvk-file): run python -m tools seal --anchor --period {period} ... later")
    return 0


def cmd_anchor(a: argparse.Namespace, run: Runner | None = None, how: str = "") -> int:
    period = a.period or default_period()
    sealdir = Path(a.out or SEALS_DIR) / period
    old = json.loads((sealdir / MANIFEST).read_text(encoding="utf-8"))
    if run is None:
        run, how = mor_runner(a.mor)
    if not anchor(run, a, sealdir):
        print("the seal is not mined yet under this viewing key (or no --ufvk-file given)")
        return 1
    entries = [{"file": f["file"], "source": f["source"]} for f in old["files"]]
    m = build_manifest(sealdir, period, entries, old.get("made_with") or how)
    m["made_at"] = old.get("made_at", m["made_at"])
    _write_json(sealdir / MANIFEST, m)
    print(f"manifest: txid {m['txid']} block {m['block']}")
    return 0


# --- verify (offline) ---------------------------------------------------------------------------


def verify_period(sealdir: Path) -> tuple[bool, list[str]]:
    """Every file of the manifest against its Mör proof and the seal list: no network, no Mör needed."""
    lines: list[str] = []
    try:
        m = json.loads((sealdir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, [f"FAIL  {sealdir.name}: no readable {MANIFEST} ({e})"]
    if m.get("format") != FORMAT:
        return False, [f"FAIL  {sealdir.name}: not a {FORMAT} manifest"]
    seal_txs: dict[str, dict[str, Any]] = {}
    if m.get("seal_list"):
        try:
            seal_txs = seal_txs_from_doc(json.loads((sealdir / m["seal_list"]).read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            lines.append(f"FAIL  seal list {m['seal_list']}: {e}")
    ok_all = not lines
    root, txid, block = m.get("root"), (m.get("txid") or "").lower(), m.get("block")
    for f in m.get("files", []):
        name = f.get("file", "?")
        why = _check_file(sealdir, f, root, txid)
        if why:
            ok_all = False
            lines.append(f"FAIL  {name}: {why}")
        else:
            lines.append(f"PASS  {name}: leaf {f['leaf']} of {f['leaves']}, root {root[:16]}...")
    # the seal itself: the root is in the memo of a mined transaction of the sealer's exported list
    if not txid:
        ok_all = False
        lines.append("FAIL  seal: no seal transaction in the manifest (a dry run, never sent)")
    elif not seal_txs:
        ok_all = False
        lines.append(f"FAIL  seal: tx {txid} is not backed by a seal list (run seal --anchor)")
    else:
        tx = seal_txs.get(txid)
        if tx is None:
            ok_all = False
            lines.append(f"FAIL  seal: tx {txid} is not in the sealer's exported seal list")
        elif seal_memo_root(str(tx.get("memo") or "")) != (root, int(m.get("leaves") or 0)):
            ok_all = False
            lines.append(f"FAIL  seal: the memo of tx {txid} does not commit to root {root}")
        elif not isinstance(tx.get("height"), int) or tx["height"] != block:
            ok_all = False
            lines.append(f"FAIL  seal: tx {txid} is mined at {tx.get('height')}, the manifest says {block}")
        else:
            lines.append(f"PASS  seal: MOR1|{root[:16]}...|B{m['leaves']} in tx {txid} at block {block} "
                         f"({m.get('network') or '?'})")
    return ok_all, lines


def _check_file(sealdir: Path, f: dict[str, Any], root: str | None, txid: str) -> str:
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
    ptx = str(proof.get("txid") or (proof.get("sealed") or {}).get("txid") or "").lower()
    if txid and ptx != txid:
        return "the proof names another seal transaction"
    return ""


def cmd_verify(a: argparse.Namespace) -> int:
    base = Path(a.out or SEALS_DIR)
    if a.all or not a.period:  # every sealed period
        dirs = sorted(p for p in base.iterdir() if (p / MANIFEST).is_file()) if base.is_dir() else []
    else:
        dirs = [base / a.period]
    if not dirs:
        print(f"no sealed period under {base}")
        return 1
    ok = True
    for d in dirs:
        good, lines = verify_period(d)
        ok &= good
        print(f"## {d.name}")
        print("\n".join(lines))
        print(f"{'PASS' if good else 'FAIL'}: {d.name}")
    print("Shows: these exact files were committed under this root, and the root sits in the sealer's exported "
          "seal list at that block. Does not show: that they are true, or that the list is the sealer's whole "
          "history (confirm with mor verify --ufvk-file against your own watch-only wallet).")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools seal", description=__doc__.split("\n\n")[0])
    ap.add_argument("--period", help="period label, the folder under docs/seals/ (default: this quarter, e.g. 2026-Q4)")
    ap.add_argument("--verify", action="store_true", help="check every sealed file offline (all periods by default)")
    ap.add_argument("--all", action="store_true", help="with --verify: every period")
    ap.add_argument("--anchor", action="store_true", help="look the seal up again and finish the manifest")
    ap.add_argument("--doc", action="append", help="a public document to seal (repeat; default: the period's outputs)")
    ap.add_argument("--mor", help="the Mör repository folder (default: MOR_REPO or a 'mor' folder next to this repo)")
    ap.add_argument("--chain", choices=["zecd", "mock"], default="zecd")
    ap.add_argument("--rpc", help="the sealer wallet's zecd JSON-RPC URL")
    ap.add_argument("--env-file", help="file with ZECD_RPC_PASSWORD=... (read by Mör, never printed)")
    ap.add_argument("--ufvk-file", help="the sealer's public viewing key: records tx and block, exports the seal list")
    ap.add_argument("--wait", type=float, default=0.0, help="seconds to wait for the seal to be mined")
    ap.add_argument("--interval", type=float, default=30.0, help=argparse.SUPPRESS)
    ap.add_argument("--dry-run", action="store_true", help="Merkle root and proofs only, nothing sent")
    ap.add_argument("--out", help=argparse.SUPPRESS)  # base folder instead of docs/seals (tests)
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    try:
        if a.verify:
            return cmd_verify(a)
        if a.anchor:
            return cmd_anchor(a)
        return cmd_seal(a)
    except SealError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
