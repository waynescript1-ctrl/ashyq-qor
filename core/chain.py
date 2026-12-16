"""Chain adapter protocol (see CONTRACT.md)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import LedgerTx


@runtime_checkable
class ChainAdapter(Protocol):
    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]:
        """Transactions mined at height >= since_height plus unmined ones.

        ``campaign_slug``/``donor_code``/``note`` may be left empty: sync()
        derives them from ``memo_raw``.
        """
        ...

    def tip_height(self) -> int: ...
