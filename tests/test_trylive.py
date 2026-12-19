"""python -m tools trylive: the simulated chain is labelled, testnet refuses mainnet and port 18282. The sale
itself on the MockChain (quote, simulated payment, delivery) is tested in tests/test_paid_report_web.py."""

from __future__ import annotations

import pytest

from tools import trylive


def test_dry_run_labels_the_simulated_chain(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    assert trylive.main(["--dry-run", "--db", str(tmp_path / "t.sqlite")]) == 0
    out = capsys.readouterr().out
    assert "SIMULATED (MockChain, DEMO DATA" in out and "Simulate payment" in out and "HTTP 402" in out


@pytest.mark.parametrize("env", [{"ZECD_URL": "http://127.0.0.1:18282/"}, {"PAYMENT_ZECD_URL": "http://127.0.0.1:18282/"},
                                 {"ZCASH_NETWORK": "mainnet"}])
def test_testnet_refuses_mainnet(env, monkeypatch, tmp_path):
    for k in ("ZECD_URL", "PAYMENT_ZECD_URL", "ZCASH_NETWORK"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit, match="refused"):
        trylive.main(["--testnet", "--dry-run", "--db", str(tmp_path / "t.sqlite")])
