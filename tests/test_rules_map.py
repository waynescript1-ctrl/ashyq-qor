"""docs/RULES_MAP.md: one row per rule the core enforces, the attack it stops, the test that proves it, and where it
fired on testnet. The last two tests keep the map honest: every rule the code can emit has a row, and every test a
row names exists. The first tests cover the rules no other file attacked directly."""

import ast
import re
from pathlib import Path

from core import audit as A
from core import ballot, disputes, draw, frost_auth, governance as G, votekey
from core.governance import FINALITY_DEPTH, key_levels, proposal_digest, tally_all
from core.memo import anchor_memo, spend_memo, vote_memo
from core.models import LedgerTx, Proposal

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "docs" / "RULES_MAP.md"
ZEC = 100_000_000
SLUG = "rules-map"
H0 = 1000
DL = H0 + 50
TIP = DL + 100
SEED = "0123456789ABCDEF"
CODE = votekey.donor_code_for_seed(SEED)


def tx(n, direction, amount, memo, height):
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height, confirmations=TIP - height + 1,
                    seen_at="2026-12-20T00:00:00+00:00")


def prop(pid=1):
    return Proposal(id=pid, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                    recipient="r", deadline_height=DL, created_at="")


def approved(p):
    return [tx(1, "in", ZEC, f"AQ1|{SLUG}|{CODE}|", H0),
            tx(2, "out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1),
            tx(3, "in", 10_000, vote_memo(SLUG, p.id, CODE, "yes", 0, votekey.key_at(SEED, 0)), H0 + 10)]


# --- rules no other test file attacks directly -----------------------------------------------------------------


def test_spend_receipt_naming_another_campaign_is_flagged_not_counted():
    """Attack: a payout booked under this proposal's number but another campaign's slug, to borrow its approval."""
    p = prop()
    paid = DL + FINALITY_DEPTH + 1
    r = tally_all([p], approved(p) + [tx(9, "out", ZEC // 2, spend_memo("other-fund", "invoice", proposal_id=1), paid)],
                  TIP)[1]
    assert r.status == "approved" and r.spends[0]["flag"] == "wrong_campaign"
    assert r.spent_zat == 0 and "wrong_campaign" in r.flags


def test_vote_for_a_proposal_that_does_not_exist_counts_nowhere_and_burns_its_key():
    """Attack: a vote names a proposal id the fund never published, hoping it is later bound to a real one."""
    p = prop()
    ghost = tx(9, "in", 10_000, vote_memo(SLUG, 9, CODE, "no", 1, votekey.key_at(SEED, 1)), H0 + 11)
    before = tally_all([p], approved(p), TIP)[1]
    after = tally_all([p], approved(p) + [ghost], TIP)[1]
    assert (after.status, after.yes_zat, after.no_zat) == (before.status, before.yes_zat, before.no_zat)
    assert all(v.txid != ghost.txid for v in after.votes)
    assert key_levels(approved(p) + [ghost])[CODE] == 1  # level 1 is spent: a copy cannot become a vote later


def test_the_same_row_read_twice_fails_the_audit():
    """Attack: a reader (or a buggy export) lists one donation twice so the fund looks bigger."""
    p = prop()
    rows = approved(p)
    a = A.audit(rows + [rows[0]], [SLUG], [p], TIP)
    line = {name: ok for name, ok, _ in a.checks}
    assert line["rows are unique (txid, direction)"] is False and not a.ok
    assert A.audit(rows, [SLUG], [p], TIP).ok


def test_a_tampered_tally_or_total_fails_the_audit_self_checks(monkeypatch):
    """Attack: a broken or dishonest counter adds weight or a second vote of one code, or books money that the rows
    do not hold. The audit recomputes each sum from the rows and the counted votes, so every such line fails."""
    p = prop()
    rows = approved(p)

    def bad_tally(*a, **kw):
        res = tally_all(*a, **kw)
        r = res[1]
        r.votes.append(r.votes[0])  # the same code counted twice
        r.yes_zat += 1
        return res

    def bad_totals(rows_, slug=None):
        t = real_totals(rows_, slug)
        t.balance_zat += 1 if slug is None else 0
        t.raised_zat += 1 if slug is not None else 0
        return t

    real_totals = A.totals
    monkeypatch.setattr(A, "tally_all", bad_tally)
    monkeypatch.setattr(A, "totals", bad_totals)
    line = {name: ok for name, ok, _ in A.audit(rows, [SLUG], [p], TIP).checks}
    assert line["P1 tally = sum of counted votes"] is False
    assert line["P1 one counted vote per donor code"] is False
    assert line["fund raised = campaigns + unassigned"] is False
    assert line["balance = raised - spent"] is False


# --- the map --------------------------------------------------------------------------------------------------


def _res(tok: str, mod) -> str:
    return tok.strip('"') if tok.startswith('"') else getattr(mod, tok)


def rules_in_code() -> set[str]:
    """Every status, flag and audit line the core emits to stop something, as ``kind:name``."""
    ids = {f"vote:{k}" for k in G.WHY_NOT}
    ids |= {f"ballot:{k}" for k in ballot.WHY}
    ids |= {f"dispute:{k}" for k in disputes.WHY}
    ids |= {f"review:{k}" for k in draw.WHY}
    ids |= {f"frost:{k}" for k in frost_auth.WHY}
    src = (ROOT / "core" / "governance.py").read_text(encoding="utf-8")
    ids |= {f"spend:{_res(t, G)}" for t in re.findall(r'entry\["flag"\] = ([A-Z_]+|"[a-z_]+")', src)}
    ids |= {f"spend:{f}" for f in disputes.HOLD_FLAGS}
    for mod, path in ((G, "governance.py"), (disputes, "disputes.py")):
        s = (ROOT / "core" / path).read_text(encoding="utf-8")
        ids |= {f"proposal:{_res(t, mod)}" for t in re.findall(r'r\.flags\.append\(([A-Z_]+|"[a-z_]+")\)', s)}
        ids |= {f"proposal:{_res(t, mod)}" for t in re.findall(r'\br\.status = ([A-Z_]+|"[a-z_]+")', s)}
    asrc = (ROOT / "core" / "audit.py").read_text(encoding="utf-8")
    ids |= {f"audit:{n}" for n in re.findall(r'check\(f?"(?:P\{pid\} )?([^"{]+)"', asrc)}
    return ids


def test_frost_reasons_are_the_texts_the_check_gives():
    """Each FROST row names a reason core/frost_auth.py really writes (the WHY texts are found in its source)."""
    src = (ROOT / "core" / "frost_auth.py").read_text(encoding="utf-8").split("WHY = {", 1)[1].split("\n}\n", 1)[1]
    for k, text in frost_auth.WHY.items():
        assert text in src, k


def map_rows() -> dict[str, str]:
    rows = {}
    for line in MAP.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\| `([a-z]+:[^`]+)` \|", line)
        if m:
            assert m.group(1) not in rows, f"two rows for {m.group(1)}"
            rows[m.group(1)] = line
    return rows


def test_every_rule_in_the_code_has_a_row():
    code, rows = rules_in_code(), map_rows()
    assert len(code) >= 70
    assert not code - set(rows), sorted(code - set(rows))
    assert not set(rows) - code, sorted(set(rows) - code)  # no row for a rule that is gone


def test_every_row_names_tests_that_exist_and_a_live_column():
    seen: dict[str, set[str]] = {}
    for rid, line in map_rows().items():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        assert len(cells) == 5, rid
        refs = re.findall(r"`(tests/[\w/]+\.py)::(\w+)`", cells[3])
        assert refs, f"{rid}: no test"
        for path, name in refs:
            if path not in seen:
                tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
                seen[path] = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            assert name in seen[path], f"{rid}: {path}::{name} does not exist"
        live = cells[4]
        assert live == "offline only" or re.search(r"\[[A-Z_0-9]+\.md\]\(\w+\.md\)", live), f"{rid}: {live}"
