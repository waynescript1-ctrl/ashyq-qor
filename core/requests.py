"""Create a PaymentRequest for a campaign: donor code, AQ1 memo, ZIP 321 URI, QR."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import address as addr_mod
from . import votekey
from .memo import MemoError, donation_memo, normalize_donor_code
from .models import MAX_MONEY_ZAT, Campaign, PaymentRequest
from .qr import qr_png
from .store import Store
from .zip321 import payment_uri

MIN_DONATION_ZAT = 10_000  # 0.0001 ZEC, same order as the ZIP 317 base fee
MAX_DONATION_ZAT = 10_000 * 100_000_000  # 10 000 ZEC
# An unpaid payment request older than this is deleted (purge_old_unpaid_requests). Paid ones stay.
REQUEST_RETENTION_DAYS = 90


class RequestError(ValueError):
    pass


def check_amount(amount_zat: int | None, min_zat: int = MIN_DONATION_ZAT, max_zat: int = MAX_DONATION_ZAT) -> None:
    if amount_zat is None:
        return
    if isinstance(amount_zat, bool) or not isinstance(amount_zat, int):
        raise RequestError("amount_zat must be an integer (zatoshi)")
    if amount_zat < min_zat:
        raise RequestError(f"amount is below the minimum of {min_zat} zat")
    if amount_zat > min(max_zat, MAX_MONEY_ZAT):
        raise RequestError(f"amount is above the maximum of {max_zat} zat")


def create_payment_request(
    campaign: Campaign,
    amount_zat: int | None,
    *,
    text: str = "",
    lang: str = "kk",
    message: str | None = None,
    qr_dir: str | Path | None = None,
    store: Store | None = None,
    min_zat: int = MIN_DONATION_ZAT,
    max_zat: int = MAX_DONATION_ZAT,
    donor_code: str | None = None,
    network: str | None = None,
) -> PaymentRequest:
    """Build a donation request.

    ``amount_zat=None`` lets the donor choose the amount in the wallet.
    With ``store`` the request is saved and the donor code is guaranteed
    not to collide with earlier ones. With ``qr_dir`` a PNG is written
    to ``<qr_dir>/<donor_code>.png``.

    Without ``donor_code`` a fresh vote key seed is generated, the code is
    derived from it (core/votekey.py) and the seed is returned in
    ``PaymentRequest.vote_key`` (it is not stored). A caller that derived the
    code itself (the web page does it in the browser) passes ``donor_code``.

    ``network`` (``main`` / ``test`` / ``regtest``, or ``mainnet`` / ``testnet``)
    refuses an address of another network, so a testnet deployment never hands
    out a main-net QR code and vice versa.
    """
    check_amount(amount_zat, min_zat, max_zat)
    try:
        addr_mod.require_memo_capable(campaign.address, addr_mod.network_name(network))
    except addr_mod.AddressError as e:
        raise RequestError(f"campaign '{campaign.slug}' address cannot take donations with memo: {e}") from None

    seed = None
    if donor_code is not None:
        try:
            code = normalize_donor_code(donor_code)
        except MemoError as e:
            raise RequestError(str(e)) from None
        if store is not None and store.donor_code_exists(code):
            raise RequestError("donor code already used")
    else:
        for _ in range(16):
            seed = votekey.generate_seed()
            code = votekey.donor_code_for_seed(seed)
            if store is None or not store.donor_code_exists(code):
                break
        else:  # pragma: no cover - 40-bit space
            raise RequestError("could not allocate a unique donor code")
    try:
        memo = donation_memo(campaign.slug, code, text, truncate=True)
    except MemoError as e:
        raise RequestError(str(e)) from None
    code = memo.split("|")[2]

    uri = payment_uri(campaign.address, amount_zat, memo, label=campaign.title(lang), message=message)
    qr_file = Path(qr_dir) / f"{code}.png" if qr_dir is not None else None
    req = PaymentRequest(campaign.slug, campaign.address, amount_zat, code, memo, uri,
                         str(qr_file) if qr_file is not None else None, vote_key=seed)
    if store is None:
        if qr_file is not None:
            qr_png(uri, qr_file)
        return req
    # The check above is only a fast path: two requests for one code can both pass it. The final
    # check and the insert run in one transaction, and the primary key catches a writer outside
    # this process, so a race ends in "already used" (HTTP 409), never in a crash. The QR file is
    # written only once the row is ours, so a losing request never overwrites another donor's QR.
    try:
        with store.transaction():
            if store.donor_code_exists(code):
                raise RequestError("donor code already used")
            store.save_request(req)
            if qr_file is not None:
                qr_png(uri, qr_file)
    except sqlite3.IntegrityError:
        raise RequestError("donor code already used") from None
    return req


def purge_old_unpaid_requests(store: Store, *, days: int = REQUEST_RETENTION_DAYS,
                              now: datetime | None = None) -> int:
    """Delete payment requests older than ``days`` whose donor code never reached the chain.

    What stays, and why:
    - a request whose code has any ledger row: /lookup reconciles the amount asked with the amount
      received (paid / underpaid / overpaid), and an audit may ask for it;
    - every recent request: the donor may still pay.
    What goes: an old request nobody paid. Its code was never on chain, so only the person who asked
    for it knows it. If they still pay after ``days``, the money is counted as always (totals and
    votes come from the ledger alone) and /lookup shows "unrequested" instead of "paid".
    Call it only after a successful sync, so every payment the chain reports is already in the ledger.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=days)).astimezone(timezone.utc).replace(microsecond=0).isoformat()
    return store.purge_unpaid_requests(cutoff)
