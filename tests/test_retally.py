"""tools/retally.py: a separate recount of the club vote of live run 6 agrees with docs/club/live.json, imports no
project code, and says FAIL when a vote, a due or the published file is changed."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path

from tools import retally as R

ROOT = Path(__file__).resolve().parent.parent
EXPORT = json.loads(R.EXPORT.read_text(encoding="utf-8"))
FUND = json.loads(R.FUND.read_text(encoding="utf-8"))
PUB = json.loads(R.PUBLISHED.read_text(encoding="utf-8"))


def _rehash(doc: dict) -> dict:
    doc["rows_sha256"] = R.rows_digest(doc["rows"])
    return doc


def _lines(export: dict, pub: dict = PUB) -> dict[str, bool]:
    return {n: ok for n, ok, _ in R.compare(R.recount(export, FUND), pub)}


def test_imports_no_project_code():
    tree = ast.parse((ROOT / "tools" / "retally.py").read_text(encoding="utf-8"))
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any(m.split(".")[0] in ("core", "tools", "api", "bot") or m.startswith(".") or m == "" for m in mods), mods


def test_live_run_6_matches_the_published_tally(capsys):
    assert R.main([]) == 0
    out = capsys.readouterr().out
    assert "RETALLY PASS" in out and "FAIL" not in out
    r = R.run()
    assert r["ok"] and r["passed"] == r["checks"] >= 25
    by = {p["id"]: p for p in r["recount"]["proposals"]}
    assert (by[7]["yes_zat"], by[8]["no_zat"], by[9]["status"]) == (400000, 100000, "rejected")
    assert r["recount"]["funded"]["ids"] == [7]


def test_vote_key_from_its_definition_matches_the_chain():
    # the first counted vote of P7 reveals level 0 of member A's key chain
    v = next(r for r in EXPORT["rows"] if "|VOTE|P7|TKZQ5YYG|" in r["memo_raw"])
    m = R.read_memo(v["memo_raw"])
    assert R.key_ok(m["key"], m["level"], "TKZQ5YYG")
    assert not R.key_ok(m["key"], m["level"] + 1, "TKZQ5YYG")
    assert not R.key_ok(m["key"], m["level"], "M72ZQCFN")


def _swap_choice(doc: dict, needle: str, new: str) -> dict:
    for r in doc["rows"]:
        if needle in r["memo_raw"]:
            parts = r["memo_raw"].split("|")
            parts[5] = new  # AQ1|slug|VOTE|P<id>|code|choice|key
            r["memo_raw"] = "|".join(parts)
            return doc
    raise AssertionError(needle)


def test_a_changed_vote_with_a_fixed_up_hash_is_a_fail(capsys, tmp_path):
    # member D's "no" on P9 turned into "yes", and the export's rows_sha256 recomputed to hide it: the key still
    # verifies (it does not bind the choice), so only the comparison with the published tally can catch it
    bad = _rehash(_swap_choice(copy.deepcopy(EXPORT), "|VOTE|P9|JFCWQ5GZ|", "yes"))
    lines = _lines(bad)
    assert lines["export rows"] is True
    assert lines["P9 yes_zat"] is False and lines["P9 no_zat"] is False and lines["P9 yes_heads"] is False
    f = tmp_path / "export.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    assert R.main(["--export", str(f)]) == 1
    assert "RETALLY FAIL" in capsys.readouterr().out


def test_a_changed_vote_without_the_hash_fails_on_the_rows():
    bad = _swap_choice(copy.deepcopy(EXPORT), "|VOTE|P8|JFCWQ5GZ|", "yes")
    lines = _lines(bad)
    assert lines["export rows"] is False and lines["P8 yes_zat"] is False


def test_a_forged_vote_key_does_not_count():
    # a vote that claims member B but carries someone else's key: recounted without it, B's yes on P7 is gone
    bad = copy.deepcopy(EXPORT)
    for r in bad["rows"]:
        if "|VOTE|P7|M72ZQCFN|" in r["memo_raw"]:
            r["memo_raw"] = r["memo_raw"].rsplit("|", 1)[0] + "|0.0000000000000000"
    lines = _lines(_rehash(bad))
    assert lines["P7 yes_zat"] is False and lines["P7 yes_heads"] is False


def test_a_changed_published_number_is_a_fail():
    pub = copy.deepcopy(PUB)
    next(p for p in pub["proposals"] if p["id"] == 8)["no_zat"] = 0
    assert _lines(EXPORT, pub)["P8 no_zat"] is False
    pub = copy.deepcopy(PUB)
    pub["allocation"]["funded"] = [7, 8]
    assert _lines(EXPORT, pub)["budget split (weighted)"] is False


def test_extra_dues_change_the_budget():
    bad = copy.deepcopy(EXPORT)
    row = next(r for r in bad["rows"] if r["memo_raw"].startswith("AQ1|klub-r6|TKZQ5YYG|"))
    bad["rows"].append(dict(row, txid=hashlib.sha256(b"extra").hexdigest(), amount_zat=100000))
    lines = _lines(_rehash(bad))
    assert lines["dues raised"] is False and lines["budget"] is False


def test_unreadable_input_is_a_fail(tmp_path, capsys):
    assert R.main(["--export", str(tmp_path / "missing.json")]) == 1
    assert "RETALLY FAIL" in capsys.readouterr().out
