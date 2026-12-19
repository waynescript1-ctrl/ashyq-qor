"""infra/wsl_wallets.py: pure helpers (no WSL is started)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wsl_wallets", ROOT / "infra" / "wsl_wallets.py")
ww = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ww)


def test_ports_match_compose():
    compose = (ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    for name in ww.SETS["run1"]:
        rpc, health = ww.WALLETS[name]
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


def test_run2_set_is_separate_and_ordered():
    assert ww.SETS["run2"] == ["fund2", "watch2"]  # fund2 first: watch2 is paired with its key
    old = {ww.WALLETS[n][i] for n in ww.SETS["run1"] for i in (0, 1)}
    new = {ww.WALLETS[n][i] for n in ww.SETS["run2"] for i in (0, 1)}
    assert not old & new and ww.WALLETS["fund2"][0] == 18262 and ww.WALLETS["watch2"][0] == 18272
    for n in ww.SETS["run2"]:  # the shipped config carries the same ports
        toml = ww.toml_of(n)
        assert f"port = {ww.WALLETS[n][0]}" in toml and f"port = {ww.WALLETS[n][1]}" in toml
        assert f'/var/lib/zecd' in toml


def test_run2_init_never_prints_seed(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ww, "INFRA", tmp_path)
    words = " ".join(["abandon"] * 24)
    calls = []

    def sh(script, stdin=None, raw=False):
        calls.append((script, raw))
        if "chain-info" in script:
            return 0, "birthday for new  4761000"
        if " init " in script:
            return 0, f"Mnemonic:\n{words}\n"
        return 0, "uviewtest1" + "q" * 40
    assert ww.init_run2("fund2", "Ubuntu", sh) == 0
    assert "abandon" not in capsys.readouterr().out
    assert words in (tmp_path / "secrets" / "fund2.init.txt").read_text(encoding="utf-8")
    assert (tmp_path / "fund2.ufvk.txt").read_text().startswith("uviewtest1")
    assert (tmp_path / "fund2.birthday.txt").read_text().strip() == "4761000"
    assert any(raw for _, raw in calls)
    # the second call restores from the seed file instead of creating another wallet
    calls.clear()
    assert ww.init_run2("fund2", "Ubuntu", sh) == 0
    assert any("--restore" in c for c, _ in calls) and not any("chain-info" in c for c, _ in calls)
    assert ww.init_run2("watch2", "Ubuntu", sh) == 0
    assert "--ufvk=uviewtest1" in calls[-1][0]
