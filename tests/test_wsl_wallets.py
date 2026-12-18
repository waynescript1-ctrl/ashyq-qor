"""infra/wsl_wallets.py: pure helpers (no WSL is started)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wsl_wallets", ROOT / "infra" / "wsl_wallets.py")
ww = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ww)


def test_ports_match_compose():
    compose = (ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    for rpc, health in ww.WALLETS.values():
        assert f'"127.0.0.1:{rpc}:{rpc}"' in compose and f'"127.0.0.1:{health}:{health}"' in compose


def test_redact_hides_mnemonic():
    words = " ".join(["abandon"] * 24)
    assert "abandon" not in ww.redact(f"init ok\n{words}\nbye")


def test_wallet_conf_moves_datadir_and_binds_localhost():
    s = ww.wallet_conf("fund")
    assert "/var/lib/zecd#" in s and "127.0.0.1" in s and "fund.toml" in s


def test_release_pinned_and_checksum_shape():
    assert len(ww.SHA256) == 64 and ww.VERSION in ww.URL
    assert ww.VERSION in (ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")


def test_read_mnemonic_missing_is_none(monkeypatch, tmp_path):
    monkeypatch.setattr(ww, "INFRA", tmp_path)
    assert ww.read_mnemonic("fund") is None
