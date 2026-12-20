"""RSA blind signatures, RSABSSA (RFC 9474), in plain Python (hashlib + int arithmetic, no extra package).

The anonymous club vote (core/anonvote.py) uses the variant RSABSSA-SHA384-PSS-Randomized: SHA-384, MGF1
with SHA-384, a 48-byte salt and a 32-byte random message prefix (PrepareRandomize). The four functions are
the RFC's, step by step:

    input_msg = prepare(msg)                       # client: 32 random bytes + msg
    blinded, inv = blind(pk, input_msg)           # client: the signer never sees input_msg
    blind_sig = blind_sign(sk, blinded)           # signer
    sig = finalize(pk, input_msg, blind_sig, inv) # client: unblinds and checks with RSASSA-PSS-VERIFY
    verify(pk, input_msg, sig) -> bool            # anyone

``tests/test_rfc9474_vectors.py`` checks all four RFC 9474 test vectors (Appendix A, 4096-bit key), byte for byte:
encoded message, blinded message, blind signature and final signature.

Not constant time: Python integers leak timing. The signer here is an offline issuer that signs a few
dozen tokens; a public signing service would want a constant-time library.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from dataclasses import dataclass

HASH = hashlib.sha384
H_LEN = 48
SALT_LEN = 48
PREFIX_LEN = 32
VARIANT = "RSABSSA-SHA384-PSS-Randomized"


class BlindSigError(ValueError):
    """The RFC's errors: message too long, encoding error, invalid input, signing failure, invalid signature."""


@dataclass(frozen=True)
class PublicKey:
    n: int
    e: int

    @property
    def modulus_len(self) -> int:
        return (self.n.bit_length() + 7) // 8

    def to_dict(self) -> dict[str, object]:
        return {"variant": VARIANT, "n": format(self.n, "x"), "e": self.e}

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> "PublicKey":
        if d.get("variant", VARIANT) != VARIANT:
            raise BlindSigError(f"unsupported variant {d.get('variant')!r}")
        return cls(int(str(d["n"]), 16), int(d["e"]))  # type: ignore[arg-type]

    def key_id(self) -> str:
        """sha256 of the modulus and exponent (big-endian bytes, length-prefixed), hex."""
        nb = i2osp(self.n, self.modulus_len)
        eb = i2osp(self.e, (self.e.bit_length() + 7) // 8)
        return hashlib.sha256(len(nb).to_bytes(4, "big") + nb + len(eb).to_bytes(4, "big") + eb).hexdigest()


@dataclass(frozen=True)
class PrivateKey:
    n: int
    e: int
    d: int
    p: int = 0
    q: int = 0

    @property
    def public(self) -> PublicKey:
        return PublicKey(self.n, self.e)

    def to_dict(self) -> dict[str, object]:
        return {"variant": VARIANT, "n": format(self.n, "x"), "e": self.e, "d": format(self.d, "x"),
                "p": format(self.p, "x"), "q": format(self.q, "x")}

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> "PrivateKey":
        h = lambda k: int(str(d.get(k) or "0"), 16)  # noqa: E731
        return cls(h("n"), int(d["e"]), h("d"), h("p"), h("q"))  # type: ignore[arg-type]


# --- integers and bytes (RFC 8017 4.1, 4.2) -------------------------------------------------------

def i2osp(x: int, length: int) -> bytes:
    if x < 0 or x >= 1 << (8 * length):
        raise BlindSigError("integer too large")
    return x.to_bytes(length, "big")


def os2ip(b: bytes) -> int:
    return int.from_bytes(b, "big")


# --- key generation -------------------------------------------------------------------------------

_SMALL_PRIMES = [p for p in range(3, 2000, 2) if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]


def _probably_prime(n: int, rounds: int = 40) -> bool:
    if n < 2:
        return False
    for p in _SMALL_PRIMES:
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits: int, e: int) -> int:
    while True:
        c = secrets.randbits(bits) | (1 << (bits - 1)) | (1 << (bits - 2)) | 1  # top two bits: n has 2*bits
        if math.gcd(c - 1, e) == 1 and _probably_prime(c):
            return c


def generate(bits: int = 2048, e: int = 65537) -> PrivateKey:
    """A fresh RSA key of ``bits`` bits (2048 fits one signature in a 512-byte memo; RFC 9474 asks >= 2048)."""
    if bits < 2048 and bits != 1024:  # 1024 only for fast tests
        raise BlindSigError("use at least 2048 bits")
    while True:
        p, q = _prime(bits // 2, e), _prime(bits // 2, e)
        if p == q:
            continue
        n = p * q
        if n.bit_length() != bits:
            continue
        d = pow(e, -1, (p - 1) * (q - 1) // math.gcd(p - 1, q - 1))
        return PrivateKey(n, e, d, p, q)


# --- EMSA-PSS (RFC 8017 9.1) with MGF1-SHA384 ------------------------------------------------------

def mgf1(seed: bytes, length: int) -> bytes:
    out = b""
    for c in range(-(-length // H_LEN)):
        out += HASH(seed + c.to_bytes(4, "big")).digest()
    return out[:length]


def emsa_pss_encode(msg: bytes, em_bits: int, salt: bytes) -> bytes:
    em_len = -(-em_bits // 8)
    m_hash = HASH(msg).digest()
    if em_len < H_LEN + len(salt) + 2:
        raise BlindSigError("encoding error")
    h = HASH(b"\x00" * 8 + m_hash + salt).digest()
    db = b"\x00" * (em_len - len(salt) - H_LEN - 2) + b"\x01" + salt
    masked = bytes(x ^ y for x, y in zip(db, mgf1(h, em_len - H_LEN - 1)))
    lead = 8 * em_len - em_bits
    masked = bytes([masked[0] & (0xFF >> lead)]) + masked[1:]
    return masked + h + b"\xbc"


def emsa_pss_verify(msg: bytes, em: bytes, em_bits: int, salt_len: int = SALT_LEN) -> bool:
    em_len = -(-em_bits // 8)
    if len(em) != em_len or em_len < H_LEN + salt_len + 2 or em[-1] != 0xBC:
        return False
    masked, h = em[:em_len - H_LEN - 1], em[em_len - H_LEN - 1:-1]
    lead = 8 * em_len - em_bits
    if masked[0] & ~(0xFF >> lead) & 0xFF:
        return False
    db = bytes(x ^ y for x, y in zip(masked, mgf1(h, em_len - H_LEN - 1)))
    db = bytes([db[0] & (0xFF >> lead)]) + db[1:]
    pad = em_len - H_LEN - salt_len - 2
    if db[:pad] != b"\x00" * pad or db[pad] != 1:
        return False
    salt = db[len(db) - salt_len:] if salt_len else b""
    return hmac.compare_digest(HASH(b"\x00" * 8 + HASH(msg).digest() + salt).digest(), h)


# --- the protocol (RFC 9474 section 4) ------------------------------------------------------------

def prepare(msg: bytes, prefix: bytes | None = None) -> bytes:
    """PrepareRandomize: 32 random bytes, then msg."""
    prefix = secrets.token_bytes(PREFIX_LEN) if prefix is None else prefix
    if len(prefix) != PREFIX_LEN:
        raise BlindSigError("the prefix must be 32 bytes")
    return prefix + msg


def blind(pk: PublicKey, input_msg: bytes, *, salt: bytes | None = None, r: int | None = None,
          salt_len: int = SALT_LEN) -> tuple[bytes, int]:
    """(blinded_msg, inv). ``salt`` and ``r`` are for test vectors only; normally both are random."""
    salt = secrets.token_bytes(salt_len) if salt is None else salt
    m = os2ip(emsa_pss_encode(input_msg, pk.n.bit_length() - 1, salt))
    if math.gcd(m, pk.n) != 1:
        raise BlindSigError("invalid input")
    while True:
        rr = r if r is not None else secrets.randbelow(pk.n - 1) + 1
        try:
            inv = pow(rr, -1, pk.n)
            break
        except ValueError:
            if r is not None:
                raise BlindSigError("blinding error") from None
    z = (m * pow(rr, pk.e, pk.n)) % pk.n
    return i2osp(z, pk.modulus_len), inv


def blind_sign(sk: PrivateKey, blinded_msg: bytes) -> bytes:
    if len(blinded_msg) != sk.public.modulus_len:
        raise BlindSigError("unexpected input size")
    m = os2ip(blinded_msg)
    if m >= sk.n:
        raise BlindSigError("message representative out of range")
    if sk.p and sk.q:  # CRT, then the RFC's check s^e == m
        dp, dq, qinv = sk.d % (sk.p - 1), sk.d % (sk.q - 1), pow(sk.q, -1, sk.p)
        s1, s2 = pow(m, dp, sk.p), pow(m, dq, sk.q)
        s = s2 + sk.q * ((qinv * (s1 - s2)) % sk.p)
    else:
        s = pow(m, sk.d, sk.n)
    if pow(s, sk.e, sk.n) != m:
        raise BlindSigError("signing failure")
    return i2osp(s, sk.public.modulus_len)


def finalize(pk: PublicKey, input_msg: bytes, blind_sig: bytes, inv: int, salt_len: int = SALT_LEN) -> bytes:
    if len(blind_sig) != pk.modulus_len:
        raise BlindSigError("unexpected input size")
    sig = i2osp((os2ip(blind_sig) * inv) % pk.n, pk.modulus_len)
    if not verify(pk, input_msg, sig, salt_len):
        raise BlindSigError("invalid signature")
    return sig


def verify(pk: PublicKey, input_msg: bytes, sig: bytes, salt_len: int = SALT_LEN) -> bool:
    """RSASSA-PSS-VERIFY (RFC 8017 8.1.2) over the prepared message."""
    if len(sig) != pk.modulus_len:
        return False
    s = os2ip(sig)
    if s >= pk.n:
        return False
    em_bits = pk.n.bit_length() - 1
    em = i2osp(pow(s, pk.e, pk.n), -(-em_bits // 8))
    return emsa_pss_verify(input_msg, em, em_bits, salt_len)
