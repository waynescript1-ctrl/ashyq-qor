"""The page under a campaign's vote rule: abstain counts, conflict flags, delegated weight and the
"delegate my vote" helper are shown, every string from the API stays inert, and a campaign without a rule
renders no trace of them."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

P = "<img src=x onerror=alert(1)>"
A = '"><svg onload=alert(2)>'
BAD = ("<img src=x", "<svg onload", "onmouseover='alert", 'onmouseover="alert')


def _payload(rule: dict | None, hostile: bool = True):
    s = (lambda x: x) if hostile else (lambda x: "ok")
    prop = {
        "proposal": {"id": 1, "campaign_slug": "c", "title_kk": s(P), "title_ru": s(P), "title_en": s(P),
                     "amount_zat": 7, "recipient": s(A), "deadline_height": 10, "created_at": "",
                     "digest": "0" * 64},
        "status": "open", "blocks_left": 3, "tip_height": 7, "yes_zat": 4, "no_zat": 1, "yes_voters": 1,
        "no_voters": 1, "eligible_zat": 9, "quorum_zat": 0, "spent_zat": 0, "flags": [], "anchor": None,
        "spends": [], "milestones": [], "finalized": False,
        "votes": [{"txid": s(A), "donor_code": s(P), "choice": "abstain", "level": 1, "block_height": 1,
                   "weight_zat": 3, "status": "counted", "proposal_id": 1, "delegated_zat": 2, "delegators": 1},
                  {"txid": "b" * 64, "donor_code": "CCCCCCCC", "choice": "yes", "level": 0, "block_height": 1,
                   "weight_zat": 4, "status": "conflict", "proposal_id": 1, "conflict": True}],
    }
    camp = {"slug": "c", "title_kk": "t", "title_ru": "t", "title_en": "t", "address": s(A), "goal_zat": 100,
            "created_at": ""}
    tx = {"txid": "d" * 64, "campaign_slug": "c", "direction": "in", "amount_zat": 10_000,
          "memo_raw": "AQ1|c|DELEG|" + s(P), "donor_code": s(P), "note": s(P), "block_height": 1,
          "confirmations": 1, "seen_at": "", "kind": "deleg"}
    gift = dict(tx, txid="e" * 64, kind="donation", memo_raw="AQ1|c|AAAAAAAA|", amount_zat=5, note="gift")
    d = {"campaign": camp, "raised_zat": 5, "spent_zat": 0, "balance_zat": 5, "pending_in_zat": 0,
         "pending_out_zat": 0, "votes_zat": 0, "in": [tx, gift], "out": [], "proposals": [prop],
         "viewing_key": "uview", "viewing_key_birthday": 1, "tip_height": 7}
    if rule is not None:
        d["vote_rule"] = rule
        prop.update(vote_rule=rule, abstain_zat=3, abstain_voters=1,
                    conflicts={"conflicted_codes": 1, "excluded": True, "yes_zat": 4, "no_zat": 0, "abstain_zat": 0,
                               "voters": 1},
                    delegation={"delegated_zat": 2, "entries": [{"from": s(P), "to": s(A), "weight_zat": 2,
                                                                 "status": "used"}]})
    return d


def _render(tmp_path, payload, lang="en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps({"/api/meta": {"zec_kzt": None, "network": "testnet"}, "/api/campaigns/c": payload}),
                 encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), "#/c/c", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def _i18n(lang: str) -> dict[str, str]:
    from tools.i18n_check import parse_web_i18n

    return parse_web_i18n((WEB / "i18n.js").read_text(encoding="utf-8"))[lang]


@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_rule_parts_render_inert_in_every_language(tmp_path, lang):
    page = _render(tmp_path, _payload({"abstain": True, "exclude_conflicted": True, "delegation": True}), lang)
    for bad in BAD:
        assert bad not in page, bad
    T = _i18n(lang)
    assert T["dg_title"] in page and 'id="deleg-form"' in page  # the helper, with its plain warnings
    for k in ("dg_w_what", "dg_w_override", "dg_w_one_level", "dg_w_key", "dg_w_public", "dg_w_deadline"):
        assert T[k] in page, k
    assert re.sub(r"\{\w+\}.*", "", T["p_delegated"]) in page  # delegated weight on the card
    assert T["vs_conflict"] in page  # the conflicted vote says why it does not count
    assert re.sub(r"\{\w+\}.*", "", T["p_conflicts_excluded"]) in page
    assert re.sub(r"\{\w+\}.*", "", T["p_abstain"]) in page  # the third count
    assert T["dg_give"] in page and T["dg_revoke"] in page
    assert re.sub(r"\{\w+\}.*", "", T["delegs_sum"]) in page  # the DELEG row is not listed as a donation
    assert 'for="dg-seed"' in page and 'for="dg-to"' in page  # every input has a label


def test_without_a_rule_nothing_of_it_appears(tmp_path):
    payload = _payload(None, hostile=False)
    payload["in"] = [x for x in payload["in"] if x["kind"] != "deleg"]
    page = _render(tmp_path, payload)
    T = _i18n("en")
    for k in ("dg_title", "dg_w_what", "vote_abstain_hint"):
        assert T[k] not in page
    assert "deleg-form" not in page and "data-choice=\"abstain\"" not in page
    assert re.sub(r"\{\w+\}.*", "", T["p_delegated"]) not in page


def test_delegation_off_but_abstain_on_hides_the_helper(tmp_path):
    page = _render(tmp_path, _payload({"abstain": True}, hostile=False))
    assert "deleg-form" not in page


def test_app_builds_no_memo_itself_and_sends_the_seed_nowhere():
    """The delegate link, like a vote link, comes from the API; the page sends one revealed key, never the seed."""
    js = (WEB / "app.js").read_text(encoding="utf-8")
    body = js[js.index("async function submitDeleg"):js.index("async function chooseVote")]
    assert "DELEG" not in body  # the memo is built by core.memo on the server
    sent = re.findall(r"postJson\([^)]*\{([^}]*)\}", body)
    assert sent and all("seed" not in s for s in sent)
