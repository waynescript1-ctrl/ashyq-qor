"""Block-explorer links for txids: CipherScan (https://cipherscan.app, https://testnet.cipherscan.app).

A link is a convenience, not a proof: the explorer shows a shielded transaction exists at a
height, but cannot decrypt its memo or amount (only the fund's viewing key can). The demo chain
and regtest have no public explorer, so they get no links.
"""

from __future__ import annotations

import re

DEFAULT_TX = {
    "testnet": "https://testnet.cipherscan.app/tx/{txid}",
    "mainnet": "https://cipherscan.app/tx/{txid}",
}
TXID_RE = re.compile(r"^[0-9a-f]{64}$")


def tx_template(network: str, override: str | None = None) -> str | None:
    """The URL template for ``network``; ``override`` (EXPLORER_TX_URL) replaces it, "off" disables it."""
    if override is not None and override.strip():
        o = override.strip()
        if o.lower() in ("off", "none", "0"):
            return None
        if not o.startswith("https://") or o.count("{txid}") != 1:
            raise ValueError("EXPLORER_TX_URL must be an https:// URL with one {txid}, or 'off'")
        return o
    return DEFAULT_TX.get((network or "").strip().lower())


def tx_url(txid: str, template: str | None) -> str:
    """The explorer URL of a txid, or "" (no explorer, or not a txid)."""
    if not template or not isinstance(txid, str) or not TXID_RE.match(txid):
        return ""
    return template.replace("{txid}", txid)
