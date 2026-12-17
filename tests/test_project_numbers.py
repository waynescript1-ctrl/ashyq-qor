"""The README tells the truth: its numbers are generated (tools/project_numbers.py) and checked here.

If one of these fails after you added a test, an attack or changed the page, regenerate:
    python -m tools numbers          (python -m tools numbers --bench to re-measure timings too)
"""

import json

import pytest

from tools import project_numbers as pn


@pytest.fixture(scope="module")
def ids():
    return pn.collect_test_ids()


def test_every_mark_in_the_documents_matches_numbers_json():
    bad = pn.check_marks()
    assert not bad, "\n".join(bad) + "\nregenerate: python -m tools numbers"


def test_numbers_json_matches_what_the_repository_counts_now(ids):
    bad = pn.check_counts(ids=ids)
    assert not bad, "\n".join(bad) + "\nregenerate: python -m tools numbers"


def test_readme_carries_the_headline_numbers():
    text = (pn.ROOT / "README.md").read_text(encoding="utf-8")
    for key in ("tests_passed", "redteam_total", "redteam_accepted", "audit_mock", "page_kb", "bench_sync_s"):
        assert f"<!--n:{key}-->" in text, key
    nums = pn.load()
    assert nums["redteam_accepted"]["text"] == "0"


def test_marks_are_rewritten_and_drift_is_reported(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text("We have <!--n:a-->1<!--/n--> and <!--n:b-->x<!--/n-->.\n", encoding="utf-8")
    (tmp_path / "docs" / "numbers.json").write_text(json.dumps({"a": {"text": "2", "source": "t"}}), encoding="utf-8")
    bad = pn.check_marks(tmp_path)
    assert len(bad) == 2 and "README.md:1 a" in bad[0] and "no value" in bad[1]
    assert pn.apply(tmp_path) == ["README.md"]
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "We have <!--n:a-->2<!--/n--> and <!--n:b-->x<!--/n-->.\n"


def test_bench_values_format():
    doc = {"machine": "Linux x86_64, cpu", "os": "Linux 6.8", "python": "3.12.7",
           "sync": {"rows": 20000, "first_s": 0.2345, "rows_per_s": 85321.0, "rescan_s": 0.21, "audit_s": 0.29},
           "tally": {"votes": 10000, "donors": 250, "cold_s": 9.61, "pbkdf2_ms": 31.2, "warm_s": 1.04,
                     "spam_votes": 10000, "spam_s": 0.171}}
    v = {k: t for k, (t, _src) in pn.bench_values(doc).items()}
    assert v["bench_rows"] == "20,000" and v["bench_rows_per_s"] == "85,000" and v["bench_sync_s"] == "0.23"
    assert v["bench_python"] == "3.12" and v["bench_tally_cold_s"] == "9.6" and v["bench_os"] == "Linux 6.8"


def test_the_tests_badge_follows_the_real_count(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "numbers.json").write_text(
        json.dumps({"tests_passed": {"text": "831", "source": "x"}}), encoding="utf-8")
    readme = tmp_path / "README.md"
    readme.write_text("![tests: 749 passed](https://img.shields.io/badge/tests-749%20passed-2ea44f)\n", encoding="utf-8")
    assert any("tests badge" in b for b in pn.check_marks(tmp_path))
    assert pn.apply(tmp_path) == ["README.md"]
    assert "tests: 831 passed" in readme.read_text(encoding="utf-8")
    assert "tests-831%20passed" in readme.read_text(encoding="utf-8")
    assert pn.check_marks(tmp_path) == []
