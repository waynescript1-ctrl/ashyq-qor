"""Bech32 / Bech32m encoding (BIP-173, BIP-350).

Adapted from the reference implementation by Pieter Wuille
(https://github.com/sipa/bech32/tree/master/ref/python), MIT License,
Copyright (c) 2017, 2020 Pieter Wuille.

Differences from the reference: no 90-character limit by default (ZIP 316
Unified Addresses are longer), and a small typed API.
"""

from __future__ import annotations

from enum import Enum

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_CHARSET_MAP = {c: i for i, c in enumerate(CHARSET)}
_BECH32M_CONST = 0x2BC830A3


class Encoding(Enum):
    BECH32 = 1
    BECH32M = 2


class Bech32Error(ValueError):
    pass


def _polymod(values: list[int]) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((top >> i) & 1) else 0
    return chk


def _hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _create_checksum(hrp: str, data: list[int], enc: Encoding) -> list[int]:
    const = 1 if enc is Encoding.BECH32 else _BECH32M_CONST
    values = _hrp_expand(hrp) + data
    polymod = _polymod(values + [0] * 6) ^ const
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def convertbits(data: bytes | list[int], frombits: int, tobits: int, pad: bool = True) -> list[int]:
    acc = 0
    bits = 0
    ret: list[int] = []
    maxv = (1 << tobits) - 1
    max_acc = (1 << (frombits + tobits - 1)) - 1
    for value in data:
        if value < 0 or (value >> frombits):
            raise Bech32Error("invalid value for bit conversion")
        acc = ((acc << frombits) | value) & max_acc
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad:
        if bits:
            ret.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise Bech32Error("invalid padding")
    return ret


def encode(hrp: str, payload: bytes, enc: Encoding) -> str:
    data = convertbits(payload, 8, 5)
    combined = data + _create_checksum(hrp, data, enc)
    return hrp + "1" + "".join(CHARSET[d] for d in combined)


def decode(bech: str, max_length: int | None = None) -> tuple[str, bytes, Encoding]:
    """Decode a Bech32/Bech32m string. Returns (hrp, payload bytes, encoding)."""
    if any(ord(x) < 33 or ord(x) > 126 for x in bech):
        raise Bech32Error("invalid character")
    if bech.lower() != bech and bech.upper() != bech:
        raise Bech32Error("mixed case")
    if max_length is not None and len(bech) > max_length:
        raise Bech32Error("too long")
    bech = bech.lower()
    pos = bech.rfind("1")
    if pos < 1 or pos + 7 > len(bech):
        raise Bech32Error("missing separator or checksum")
    hrp = bech[:pos]
    try:
        data = [_CHARSET_MAP[x] for x in bech[pos + 1 :]]
    except KeyError:
        raise Bech32Error("invalid data character") from None
    const = _polymod(_hrp_expand(hrp) + data)
    if const == 1:
        enc = Encoding.BECH32
    elif const == _BECH32M_CONST:
        enc = Encoding.BECH32M
    else:
        raise Bech32Error("checksum mismatch")
    payload = bytes(convertbits(data[:-6], 5, 8, pad=False))
    return hrp, payload, enc
