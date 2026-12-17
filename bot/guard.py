"""Secret guard: a donor who pastes a wallet secret into the chat gets it deleted and a warning.

People paste the wrong thing. A bot that asks for a "key" (the 16-character vote key) will
sooner or later receive a 24-word seed phrase, a spending key or a viewing key of someone's
own wallet. :func:`detect` recognises:

* ``spending``: a BIP-39 seed phrase (12 or more consecutive words of the English BIP-39
  list, numbered, comma- or line-separated as wallets show them), a Sapling extended spending
  key (``secret-extended-key-...``), a unified spending key (``usk...`` / ``uskey...``) or a
  transparent private key in WIF form;
* ``viewing``: a unified or Sapling full / incoming viewing key (``uview...``, ``uivk...``,
  ``zxview...``), unless it is the fund's own published key;
* ``token``: a Telegram bot token.

Nothing here logs, stores or returns the secret itself: :class:`Finding` carries only the
kind and a fixed label. The vote key the bot asks for (16 Crockford characters) and donor
codes never match. Same rule as in the owner's earlier anti-scam bot: clean before anything
is stored, never log what was removed.

Word list: ``bot/bip39_english.txt`` is the BIP-39 English list from bitcoin/bips
(sha256 2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

WORDLIST = Path(__file__).resolve().parent / "bip39_english.txt"
SEED_MIN_WORDS = 12

_SPENDING = [
    ("Sapling spending key", re.compile(r"secret-extended-key-(?:main|test|regtest)1[0-9a-z]{20,}", re.I)),
    ("unified spending key", re.compile(r"(?<![0-9a-z])usk(?:ey)?(?:test|regtest)?1[02-9ac-hj-np-z]{40,}", re.I)),
    # WIF: 5 + 50 base58 (uncompressed) or K/L + 51 (compressed) on main net, 9 / c on test net
    ("transparent private key", re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])(?:[5][1-9A-HJ-NP-Za-km-z]{50}|[KLc][1-9A-HJ-NP-Za-km-z]{51})"
                                           r"(?![1-9A-HJ-NP-Za-km-z])")),
]
_VIEWING = re.compile(r"(?<![0-9a-z])(?:uview|uivk|zxviews|zxviewtestsapling|zxviewregtestsapling)"
                      r"(?:test|regtest)?1[02-9ac-hj-np-z]{40,}", re.I)
_TOKEN = re.compile(r"(?<![0-9])\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")
_CONTINUATION = re.compile(r"(?:\s+[02-9ac-hj-np-z]+(?![^\s]))*", re.I)


@dataclass(frozen=True)
class Finding:
    kind: str  # spending | viewing | token
    label: str  # what it looked like (fixed text, never the secret)


@lru_cache(maxsize=1)
def bip39_words() -> frozenset[str]:
    return frozenset(w.strip() for w in WORDLIST.read_text(encoding="ascii").split() if w.strip())


def looks_like_seed(text: str) -> bool:
    """12+ consecutive BIP-39 words; numbers, commas, dots and line breaks between them are ignored."""
    words = bip39_words()
    run = best = 0
    for tok in re.split(r"[^A-Za-z]+", text):
        if not tok:
            continue
        if tok.lower() in words:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best >= SEED_MIN_WORDS


def _squash(text: str) -> str:
    return "".join(text.split())


def detect(text: str | None, public_keys: frozenset[str] | set[str] = frozenset()) -> Finding | None:
    """What kind of secret ``text`` contains, or None. ``public_keys``: viewing keys that are public
    on purpose (the fund's own UFVK), compared without whitespace."""
    if not text:
        return None
    for label, rx in _SPENDING:
        if rx.search(text):
            return Finding("spending", label)
    if looks_like_seed(text):
        return Finding("spending", "seed phrase")
    if _TOKEN.search(text):
        return Finding("token", "bot token")
    public = {_squash(k).lower() for k in public_keys if k}
    for m in _VIEWING.finditer(text):
        # a key pasted with line breaks continues in the next whitespace-separated pieces
        key, forms = m.group(0).lower(), [m.group(0).lower()]
        for piece in _CONTINUATION.match(text, m.end()).group(0).split():
            key += piece.lower()
            forms.append(key)
        if not public.intersection(forms):
            return Finding("viewing", "viewing key")
    return None
