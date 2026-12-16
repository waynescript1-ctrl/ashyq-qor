"""Vote keys: a donor can vote without anyone else being able to vote for them.

Donor codes are public: anyone with the fund's viewing key reads them in the
memos. So a vote cannot be authorised by the donor code alone. Instead every
donation request starts from a secret **vote key seed** that only the donor
keeps, and the public donor code is derived from it:

    step(k)      = crockford(sha256("AQ1-vote-step|" + k)[:10])      16 chars
    key(seed, j) = step^(CHAIN_LEN - j)(seed)                         j = 0..CHAIN_LEN
    donor_code   = crockford(pbkdf2_sha256(key(seed, 0), "AQ1-donor-code", PBKDF2_ITERATIONS, 5))

A vote reveals ``key(seed, j)`` with its level ``j``. Anyone can check it:
``step^j(key)`` must give the base key whose (slow) hash is the donor code.
Nobody can go from a revealed key to a *higher* level (that needs a SHA-256
preimage), and a vote only counts if its level is higher than every earlier
verified vote of the same code. So copying a revealed key never works, and the
donor can always change their mind by voting again with the next level.

The slow PBKDF2 step protects the 40-bit donor code against a brute-force
search for some other base key that maps to it. The same derivation runs in
the browser with WebCrypto (web/app.js), so the seed never leaves the device.
"""

from __future__ import annotations

import hashlib
import secrets
from functools import lru_cache

from .memo import CROCKFORD, DONOR_CODE_LEN, VOTE_KEY_LEN, MemoError, normalize_vote_key

CHAIN_LEN = 64
PBKDF2_ITERATIONS = 100_000
STEP_TAG = b"AQ1-vote-step|"
CODE_SALT = b"AQ1-donor-code"


def crockford_encode(data: bytes) -> str:
    """Big-endian base32 (Crockford alphabet), no padding. len(data)*8 must divide by 5."""
    bits = len(data) * 8
    if bits % 5:
        raise ValueError("byte length must be a multiple of 5")
    n = int.from_bytes(data, "big")
    return "".join(CROCKFORD[(n >> (bits - 5 * (i + 1))) & 31] for i in range(bits // 5))


def generate_seed() -> str:
    """80 random bits as 16 Crockford characters. Show it as XXXX-XXXX-XXXX-XXXX."""
    return crockford_encode(secrets.token_bytes(10))


def format_seed(seed: str) -> str:
    s = normalize_vote_key(seed)
    return "-".join(s[i : i + 4] for i in range(0, VOTE_KEY_LEN, 4))


def step(key: str) -> str:
    return crockford_encode(hashlib.sha256(STEP_TAG + key.encode("ascii")).digest()[:10])


def step_n(key: str, n: int) -> str:
    for _ in range(n):
        key = step(key)
    return key


def key_at(seed: str, level: int) -> str:
    if not 0 <= level <= CHAIN_LEN:
        raise MemoError(f"vote key level must be 0..{CHAIN_LEN}")
    return step_n(normalize_vote_key(seed), CHAIN_LEN - level)


@lru_cache(maxsize=1 << 16)  # ~10 MB at most; keeps re-tallies from repeating PBKDF2 for every vote on chain
def code_of_base(base_key: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", base_key.encode("ascii"), CODE_SALT, PBKDF2_ITERATIONS, dklen=5)
    code = crockford_encode(dk)
    assert len(code) == DONOR_CODE_LEN
    return code


def donor_code_for_seed(seed: str) -> str:
    return code_of_base(key_at(seed, 0))


def verify(vote_key: str, level: int, donor_code: str) -> bool:
    """True if ``vote_key`` at ``level`` belongs to the key chain behind ``donor_code``."""
    try:
        key = normalize_vote_key(vote_key)
    except MemoError:
        return False
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= CHAIN_LEN:
        return False
    return code_of_base(step_n(key, level)) == donor_code
