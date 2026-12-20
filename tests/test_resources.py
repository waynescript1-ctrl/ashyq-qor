"""python -m tools resources: every Category IV resource maps to tests, run files and txids that exist."""

from tools import resources as R


def test_the_committed_mapping_holds():
    assert R.problems() == []
    ids = {r["id"] for r in R.RESOURCES}
    assert {"portal", "agora", "59256", "59310", "konclave", "cvc", "tracker", "frost", "testnet"} <= ids


def test_missing_evidence_is_reported(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_here():\n    pass\n", encoding="utf-8")
    rec = tmp_path / "tx.json"
    rec.write_text('{"rows": [{"txid": "' + "a" * 64 + '", "found": true}, {"txid": "' + "b" * 64
                   + '", "found": false}]}', encoding="utf-8")
    good = {"id": "g", "url": "u", "asks": "a", "answer": "b", "not": "c",
            "tests": ["tests/test_x.py::test_here"], "runs": [], "txids": ["a" * 64]}
    assert R.problems([good], tmp_path, rec) == []
    bad = good | {"id": "b", "tests": ["tests/test_x.py::test_gone", "tests/test_y.py::test_a", "nope"],
                  "runs": ["docs/runs/none.txt"], "txids": ["b" * 64], "not": ""}
    p = R.problems([bad], tmp_path, rec)
    assert "b: missing test tests/test_x.py::test_gone" in p and "b: missing file tests/test_y.py" in p
    assert "b: not a test id: nope" in p and "b: missing run docs/runs/none.txt" in p and "b: no not" in p
    assert any("not found on chain" in x for x in p)
    assert R.problems([good | {"tests": []}], tmp_path, rec) == ["g: no test"]


def test_forum_thread_questions_have_a_test_that_answers_them():
    by = {r["id"]: r for r in R.RESOURCES}
    assert any("test_representation.py::test_head_count" in t for t in by["59310"]["tests"])
    assert any("quorum" in t for t in by["59310"]["tests"]) and any("splitting" in t for t in by["59310"]["tests"])
    assert any("over" in t or "spend_flags" in t for t in by["59256"]["tests"])


def test_cli(capsys):
    assert R.main([]) == 0
    out = capsys.readouterr().out
    assert "PASS: 10 resources" in out and "forum.zcashcommunity.com/t/59310" in out
