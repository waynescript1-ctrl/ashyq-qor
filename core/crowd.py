"""A plain-language "crowd" estimate for a donor: how well would a gift blend in?

Computed only from confirmed donation rows of the public ledger, the same rows the page lists
(amount, donor code, time). It adds no new information: it only counts them. It is a rough
guide, not a measure of anonymity (see PRIVACY.md).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable

from .models import LedgerTx

WINDOW_DAYS = 30
SIMILAR = 0.20      # a gift is "of similar size" within +-20 %
BLEND_MIN = 3       # at least this many similar gifts from other donors to say "blends in"


def _when(s: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def crowd_estimate(rows: Iterable[LedgerTx], amount_zat: int | None = None, own_code: str | None = None,
                   now: datetime | None = None) -> dict:
    """``{days, donors, gifts, similar, blends}``.

    donors: distinct donor codes with a confirmed donation in the last 30 days; gifts: those donations;
    similar: gifts of other donors within +-20 % of ``amount_zat`` (None when no amount is given);
    blends: True when similar >= 3.
    """
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    codes: set[str] = set()
    gifts = similar = 0
    for r in rows:
        if r.direction != "in" or r.kind != "donation" or not r.donor_code or not r.confirmed:
            continue
        d = _when(r.seen_at)
        if d is None or d < since or d > now + timedelta(days=1):
            continue
        codes.add(r.donor_code)
        gifts += 1
        if (amount_zat and r.donor_code != own_code and r.amount_zat > 0
                and abs(r.amount_zat - amount_zat) <= SIMILAR * amount_zat):
            similar += 1
    return {"days": WINDOW_DAYS, "donors": len(codes), "gifts": gifts,
            "similar": similar if amount_zat else None, "blends": bool(amount_zat) and similar >= BLEND_MIN}
