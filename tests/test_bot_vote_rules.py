"""The bot under a campaign's vote rule: an abstain button only where the rule counts abstain, the abstain
count, conflicts and delegated weight in the proposal text; DELEG rows are never announced as donations."""

import asyncio
import re

from bot_support import Harness

from bot.notifier import Notifier
from core.chain_mock import DEMO_VOTERS, demo_voter_code
from core.governance import VoteRule
from core.memo import parse_memo
from core.models import LedgerTx


def run(coro):
    return asyncio.run(coro)


def buttons(h):
    return [d for row in h.sent[-1].buttons for _, d in row]


def test_without_a_rule_there_is_no_abstain_button_and_abstain_is_refused():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        await h.chat.press("props:baspana-almaty")
        assert "vote:2:abstain" not in buttons(h) and "abstain" not in h.last_text()
        await h.chat.press("vote:2:abstain")  # an old or forged button
        await h.chat.say(DEMO_VOTERS["dana"])
        assert "does not count abstain" in h.last_text()

    run(go())


def test_with_the_rule_abstain_is_offered_counted_and_the_memo_says_abstain():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        h.backend.vote_rules = {"baspana-almaty": VoteRule(abstain=True, delegation=True)}
        await h.chat.press("props:baspana-almaty")
        assert "vote:2:abstain" in buttons(h)
        assert "abstain 0 ZEC (0): never part of the majority" in h.last_text()
        await h.chat.press("vote:2:abstain")
        assert "Abstain" in h.last_text()
        h.clear()
        await h.chat.say(DEMO_VOTERS["dana"])
        memo = re.search(r"Memo: <code>([^<]+)</code>", h.last_text()).group(1)
        pm = parse_memo(memo)
        assert (pm.kind, pm.choice, pm.donor_code) == ("vote", "abstain", demo_voter_code("dana"))

    run(go())


def test_proposal_text_shows_conflicts_and_delegated_weight_escaped():
    from bot.handlers import proposal_text

    p = {"proposal": {"id": 1, "title_en": "<b>x</b>", "amount_zat": 1, "recipient": "<i>r</i>",
                      "deadline_height": 5},
         "status": "open", "blocks_left": 1, "yes_zat": 1, "no_zat": 0, "yes_voters": 1, "no_voters": 0,
         "abstain_zat": 2, "abstain_voters": 1,
         "conflicts": {"conflicted_codes": 2, "excluded": True}, "delegation": {"delegated_zat": 300_000_000}}
    text = proposal_text(p, "en")
    assert "&lt;b&gt;x" in text and "&lt;i&gt;r" in text
    assert "Codes with a declared conflict of interest: 2; their votes do not count" in text
    assert "Weight handed over through delegates: 3 ZEC" in text
    plain = proposal_text({k: v for k, v in p.items() if k not in ("abstain_zat", "conflicts", "delegation")}, "en")
    assert "conflict" not in plain and "delegates" not in plain and "abstain" not in plain


def test_a_deleg_row_is_not_announced_as_a_donation():
    h = Harness()
    tx = LedgerTx(txid="a" * 64, campaign_slug="c", direction="in", amount_zat=10_000, memo_raw="", donor_code="AAAAAAAA",
                  note="", block_height=5, confirmations=3, seen_at="", kind="deleg")
    n = Notifier(h.bot, h.store, h.backend)
    h.store.add_watch("AAAAAAAA", 1001)
    assert run(n.on_tx(tx)) is False
    from dataclasses import replace

    assert run(n.on_tx(replace(tx, kind="donation"))) is True  # the same row as a donation is announced
