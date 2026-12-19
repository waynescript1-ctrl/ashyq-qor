"""Run the three zecd testnet wallets in a WSL2 distro, without Docker.

Same wallets, ports and config as infra/docker-compose.yml (watch 18252, fund 18232, donor 18242);
only the datadirs move to ~/zecd/data/<name> inside WSL. WSL2 forwards the ports to 127.0.0.1, so
`python infra/live.py` works unchanged. Binary: official zecrocks/zecd release, sha256 checked.

    python infra/wsl_wallets.py install      # download + verify the binary in WSL
    python infra/wsl_wallets.py init         # watch (from fund.ufvk.txt); fund/donor restored from
                                             # infra/secrets/*.init.txt (mnemonics never printed)
    python infra/wsl_wallets.py up | down | status

Options: --distro NAME (default Ubuntu), --only watch|fund|donor|fund2|watch2 (repeatable),
--set run1|run2 (default run1).

--set run2 is the second live run on a fresh fund (docs/LIVE_RUN_2_PLAN.md): `init` creates a NEW fund2
wallet (seed -> infra/secrets/fund2.init.txt only, never printed), writes its public viewing key to
infra/fund2.ufvk.txt and the birthday to infra/fund2.birthday.txt, then pairs watch2 with that key.
fund2 RPC 18262, watch2 RPC 18272. The donor wallet (18242) and the run-1 wallets are not touched.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parent
VERSION = "0.11.0-rc1"
TARBALL = f"zecd-{VERSION}-linux-amd64.tar.gz"
URL = f"https://github.com/zecrocks/zecd/releases/download/v{VERSION}/{TARBALL}"
SHA256 = "ec47faf897bc0a0319e21d823424e368c3a3a4f1fa345ba6cde7a33cc1c348d9"
WALLETS = {"watch": (18252, 9253), "fund": (18232, 9233), "donor": (18242, 9243),
           "fund2": (18262, 9263), "watch2": (18272, 9273)}
SETS = {"run1": ["watch", "fund", "donor"], "run2": ["fund2", "watch2"]}  # fund2 first: watch2 needs its key
BIN = f"$HOME/zecd/zecd-{VERSION}-linux-amd64/zecd"
DATA = "$HOME/zecd/data"
_MNEMONIC_RE = re.compile(r"\b(?:[a-z]{3,8}\s+){11,}[a-z]{3,8}\b")


def wallet_conf(name: str) -> str:
    """Shell snippet writing the WSL copy of infra/zecd/<name>.toml (paths moved into $HOME)."""
    return (f"mkdir -p {DATA}/{name} && sed -e 's#/var/lib/zecd#{DATA}/{name}#g' "
            f"-e 's#bind = \"0.0.0.0\"#bind = \"127.0.0.1\"#' > {DATA}/{name}.toml")


def read_mnemonic(name: str) -> str | None:
    f = INFRA / "secrets" / f"{name}.init.txt"
    if not f.exists():
        return None
    m = _MNEMONIC_RE.search(f.read_text(encoding="utf-8", errors="replace"))
    return m.group(0) if m else None


def wsl(distro: str, script: str, stdin: str | None = None, env: dict | None = None):
    e = {**os.environ, **(env or {})}
    e["WSLENV"] = ":".join(env or {})
    r = subprocess.run(["wsl", "-d", distro, "--", "bash", "-c", script],
                       input=stdin.encode() if stdin is not None else None, capture_output=True, env=e)
    r.stdout, r.stderr = (x.decode("utf-8", "replace") for x in (r.stdout, r.stderr))
    return r


def password() -> str:
    envf = INFRA / ".env"
    if not envf.exists():
        envf.write_text(f"ZECD_RPC_PASSWORD={secrets.token_hex(16)}\nZECD_SERVER=zecrocks\n", encoding="ascii")
    m = re.search(r"^ZECD_RPC_PASSWORD=(\S+)", envf.read_text(encoding="ascii"), re.M)
    if not m:
        raise SystemExit("infra/.env has no ZECD_RPC_PASSWORD")
    return m.group(1)


def redact(text: str) -> str:
    return _MNEMONIC_RE.sub("<mnemonic redacted>", text)


def toml_of(name: str) -> str:
    return (INFRA / "zecd" / f"{name}.toml").read_text(encoding="utf-8")


def init_run2(n: str, distro: str, sh) -> int:
    """fund2: restore from infra/secrets/fund2.init.txt if it holds a mnemonic, else create a NEW wallet
    (seed saved to that gitignored file, UFVK to infra/fund2.ufvk.txt). watch2: from infra/fund2.ufvk.txt."""
    conf = f"--conf={DATA}/{n}.toml --server=zecrocks"
    bfile, ufile = INFRA / "fund2.birthday.txt", INFRA / "fund2.ufvk.txt"
    if n == "fund2":
        mn = read_mnemonic("fund2")
        if mn:  # restore (the seed file exists, the wallet does not): same birthday as when it was created
            bd = bfile.read_text().strip() if bfile.exists() else None
            cmd = f"{BIN} init {conf} --restore" + (f" --birthday={bd}" if bd else "")
            rc, out = sh(cmd, mn + "\n")
        else:
            rc, out = sh(f"{BIN} chain-info {conf}")
            m = re.search(r"birthday for new\s+(\d+)", out)
            if rc or not m:
                print("fund2: chain-info failed:", out[-400:])
                return 1
            bd = m.group(1)
            rc, out = sh(f"{BIN} init {conf} --birthday={bd}", raw=True)
            sec = INFRA / "secrets"
            sec.mkdir(exist_ok=True)
            (sec / "fund2.init.txt").write_text(out, encoding="utf-8")  # holds the mnemonic: gitignored
            out = ""
            if rc == 0:
                bfile.write_text(f"{bd}\n", encoding="ascii")
        if rc:
            print(f"fund2: init rc={rc}", out[-400:])
            return rc
        rc, out = sh(f"{BIN} export-ufvk {conf}")
        m = re.search(r"\buview(?:test)?1[0-9a-z]+\b", out)
        if not m:
            print("fund2: export-ufvk gave no UFVK")
            return 1
        ufile.write_text(m.group(0) + "\n", encoding="ascii")
        print(f"fund2: init rc=0; seed in infra/secrets/fund2.init.txt, public key in infra/fund2.ufvk.txt")
        return 0
    if not ufile.exists():
        print("watch2: infra/fund2.ufvk.txt is missing: init fund2 first")
        return 1
    bd = bfile.read_text().strip() if bfile.exists() else None
    rc, out = sh(f"{BIN} init {conf} --ufvk={ufile.read_text().strip()}" + (f" --birthday={bd}" if bd else ""))
    print(f"watch2: init rc={rc}", "" if rc == 0 else out[-400:])
    return rc


def run(a: argparse.Namespace) -> int:
    names = a.only or SETS[a.set]
    pw = {"ZECD_RPC_PASSWORD": password()}
    d = a.distro

    def sh(script, stdin=None, raw=False):  # raw: only for output that goes straight into infra/secrets
        r = wsl(d, script, stdin, pw)
        return r.returncode, (r.stdout + r.stderr) if raw else redact(r.stdout + r.stderr)

    if a.cmd == "install":
        rc, out = sh(f"set -e; mkdir -p ~/zecd && cd ~/zecd && curl -sSLf -o z.tgz {URL} && "
                     f"echo '{SHA256}  z.tgz' | sha256sum -c - && tar xzf z.tgz && {BIN} --version")
        print(out.strip())
        return rc
    for n in names:
        port, _ = WALLETS[n]
        if a.cmd == "init":
            rc, _o = sh(f"test -f {DATA}/{n}/default/keys.toml -o -d {DATA}/{n}/default/wallet")
            if _o == "" and rc == 0:
                print(f"{n}: already initialized")
                continue
            rc, out = sh(wallet_conf(n), toml_of(n))
            if rc:
                print(out)
                return rc
            if n in ("fund2", "watch2"):
                if init_run2(n, d, sh) != 0:
                    return 1
                continue
            base = f"{BIN} init --conf={DATA}/{n}.toml --server=zecrocks --birthday=$(cat ~/zecd/birthday)"
            if n == "watch":
                ufvk = (INFRA / "fund.ufvk.txt").read_text(encoding="ascii").strip()
                cmd, stdin = f"{base} --ufvk={ufvk}", None
            else:
                mn = read_mnemonic(n)
                if not mn:
                    print(f"{n}: no mnemonic in infra/secrets/{n}.init.txt, skipped")
                    continue
                cmd, stdin = f"{base} --restore", mn + "\n"
            sh(f"cat > ~/zecd/birthday", (INFRA / "fund.birthday.txt").read_text().strip() + "\n")
            rc, out = sh(cmd, stdin)
            print(f"{n}: init rc={rc}", "" if rc == 0 else out[-600:])
        elif a.cmd == "up":
            rc, _o = sh(f"pgrep -f '[z]ecd run --conf={DATA}/{n}.toml'")
            if rc == 0:
                out = "running"
            else:
                sh(f"setsid nohup {BIN} run --conf={DATA}/{n}.toml --server=zecrocks "
                   f">{DATA}/{n}.log 2>&1 </dev/null & sleep 2")
                out = "started"
            print(f"{n}: {out.strip()} (RPC 127.0.0.1:{port})")
        elif a.cmd == "down":
            sh(f"pkill -f '[z]ecd run --conf={DATA}/{n}.toml'")
            print(f"{n}: stopped")
        elif a.cmd == "status":
            rc, _o = sh(f"pgrep -f '[z]ecd run --conf={DATA}/{n}.toml'")
            print(f"{n}: {'up' if rc == 0 else 'down'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["install", "init", "up", "down", "status"])
    ap.add_argument("--distro", default="Ubuntu")
    ap.add_argument("--only", action="append", choices=list(WALLETS))
    ap.add_argument("--set", choices=sorted(SETS), default="run1")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
