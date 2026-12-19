"""The Zcash governance resources are used or compared in the docs, with links, and stated correctly."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIT = (ROOT / "docs" / "GOVERNANCE_FIT.md").read_text(encoding="utf-8")
VOTEZ = (ROOT / "docs" / "COMPARE_VOTEZ.md").read_text(encoding="utf-8")


def test_the_wrong_tally_auditor_sentence_is_gone():
    assert "no separate tally-auditor" not in FIT
    assert "https://tally.valargroup.org/" in FIT and "verify-tally" in FIT
    assert "python -m tools cvc-check" in FIT and "runs/cvc-check-2026-12-19.txt" in FIT


def test_governance_portal_is_described():
    assert "https://governance.shieldedlabs.net/" in FIT
    assert "Shielded Labs" in FIT


def test_forum_threads_each_get_a_paragraph_with_answered_and_not():
    for tid in ("59256", "59310"):
        i = FIT.index(f"https://forum.zcashcommunity.com/t/{tid}")
        end = FIT.find("\n\n", i)
        para = FIT[i:end if end > 0 else len(FIT)]
        assert "What we answer" in para and "What we do not answer" in para
    assert "weight_cap_zat" in FIT and "one member, one vote" in FIT


def test_tracker_github_and_konclave_are_linked():
    assert "https://github.com/oolu4236/zcash-grant-tracker" in FIT and "zcg_replay/CROSSREF.md" in FIT
    assert "https://github.com/ZcashCommunityGrants/zcashcommunitygrants" in FIT
    assert "issues/486" in FIT and "Konclave" in FIT


def test_agora_compared_from_its_readme_at_a_commit():
    i = VOTEZ.index("## Zcash Agora, side by side")
    sec = VOTEZ[i:]
    assert "`aabe775`" in sec and "https://github.com/nikkolasg/zcash-agora" in sec
    for row in ("**Who counts**", "**Ballots**", "**Verification**"):
        assert row in sec
    assert "COMPARE_VOTEZ.md#zcash-agora-side-by-side" in FIT
