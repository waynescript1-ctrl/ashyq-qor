"""Create a PaymentRequest for a campaign: donor code, AQ1 memo, ZIP 321 URI, QR."""

from __future__ import annotations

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
    qr_path = None
    if qr_dir is not None:
        qr_path = str(qr_png(uri, Path(qr_dir) / f"{code}.png"))
    req = PaymentRequest(campaign.slug, campaign.address, amount_zat, code, memo, uri, qr_path, vote_key=seed)
    if store is not None:
        store.save_request(req)
    return req
