"""Match what the chain delivered against what a payment request asked for.

The ledger always holds the amount of the note(s) the fund actually received.
A payment request only says what the donor was *asked* to pay. The donor's
wallet may send less, more, several times, from an edited link, or to the
wrong campaign. This module turns that into one status per donor code:

=============  ==========================================================
unpaid         request exists, nothing on chain with this code
pending        something arrived but is not mined yet
paid           confirmed total == requested amount
underpaid      confirmed total <  requested amount
overpaid       confirmed total >  requested amount
received       confirmed, request had no amount (donor chose it)
unrequested    code seen on chain but never issued by this server
=============  ==========================================================

``payments`` > 1 means the code was used more than once (repeated code);
every payment counts toward the campaign named in its own memo.
``other_campaign_zat`` is money with this code whose memo names a campaign
other than the request's.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .models import LedgerTx, PaymentRequest


@dataclass
class Reconciliation:
    donor_code: str
    status: str
    requested_zat: int | None
    received_zat: int  # confirmed, to the requested campaign (or any campaign without a request)
    pending_zat: int
    delta_zat: int | None  # received - requested
    payments: int
    other_campaign_zat: int
    campaign_slug: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def reconcile(donor_code: str, request: PaymentRequest | None, txs: list[LedgerTx]) -> Reconciliation:
    """``txs``: incoming donation rows carrying ``donor_code`` (votes excluded)."""
    slug = request.campaign_slug if request else (txs[0].campaign_slug if txs else None)
    mine = [t for t in txs if request is None or t.campaign_slug == request.campaign_slug]
    other = [t for t in txs if t not in mine]
    received = sum(t.amount_zat for t in mine if t.confirmed)
    pending = sum(t.amount_zat for t in mine if not t.confirmed)
    other_zat = sum(t.amount_zat for t in other)
    requested = request.amount_zat if request else None

    if request is None:
        status = "unrequested" if txs else "unpaid"
    elif not mine:
        status = "unpaid"
    elif received == 0:
        status = "pending"
    elif requested is None:
        status = "received"
    elif received == requested:
        status = "paid"
    elif received < requested:
        status = "underpaid"
    else:
        status = "overpaid"
    delta = received - requested if requested is not None and (received or pending) else None
    return Reconciliation(donor_code, status, requested, received, pending, delta, len(txs), other_zat, slug)
