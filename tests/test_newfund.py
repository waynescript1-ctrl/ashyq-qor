"""python -m tools newfund: a fund's config folder that the app loads, with no keys and no network."""

import json
import socket
from pathlib import Path

import pytest

from core.chain_mock import demo_address
from core.governance import load_proposal, proposal_digest
from core.memo import parse_memo
from tools import newfund as N
from tools.__main__ import main as tools_main

ROOT = Path(__file__).resolve().parent.parent
UFVK_TEST = (ROOT / "infra" / "fund.ufvk.txt").read_text(encoding="utf-8").strip()
EXAMPLES = ROOT / "infra" / "examples"


def _run(tmp_path, *args):
    out = tmp_path / "out"
    rc = tools_main(["newfund", "--out", str(out), *args])
    return rc, out


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("newfund must not open a network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.mark.parametrize("preset", list(N.PRESETS))
def test_each_preset_writes_a_fund_file_the_app_loads(tmp_path, preset):
    rc, out = _run(tmp_path, "--name", "Robotics club", "--preset", preset, "--goal", "2.5")
    assert rc == 0
    names = {p.name for p in out.iterdir()}
    assert names == {"fund.json", "README.md", "VIEWING_KEY.md"}  # no address, no key: no QR, no key file
    doc = json.loads((out / "fund.json").read_text(encoding="utf-8"))
    (c,) = doc["campaigns"]
    assert c["slug"] == "robotics-club" and c["address"] == "auto" and c["goal_zat"] == 250_000_000
    assert doc["proposals"] == []
    drafts = doc.get("drafts", [])
    assert (preset == "simple") == (drafts == [])

    from api.backend import Backend, Settings

    b = Backend(Settings(chain="mock", db_path=str(tmp_path / "f.sqlite")))
    b.chain.new_address = lambda: demo_address("auto")  # what a watch-only wallet answers to address 'auto'
    b.load_fund_file(out / "fund.json")
    assert b.store.get_campaign("robotics-club").goal_zat == 250_000_000
    # a published draft (what infra/live.py propose writes) loads too, and its text has a digest
    if drafts:
        pub = dict(drafts[0], deadline_height=4_000_000, created_at="2026-12-19T00:00:00+00:00")
        doc["proposals"] = [pub]
        (out / "fund.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        b.load_fund_file(out / "fund.json")
        got = b.store.get_proposal(1)
        assert got.quorum_bps == N.PRESETS[preset]["quorum_bps"]
        assert bool(got.milestones) is N.PRESETS[preset]["milestones"]
        assert len(proposal_digest(load_proposal(pub))) == 64
    readme = (out / "README.md").read_text(encoding="utf-8")
    memo = next(w.strip("`") for w in readme.split() if w.startswith("`AQ1|robotics-club|7KQ2M9XD|"))
    assert parse_memo(memo).kind == "donation"
    assert ("How to vote" in readme) is (preset != "simple")


def test_address_is_checked_offline_and_gives_a_qr_page(tmp_path):
    addr = demo_address("newfund")
    rc, out = _run(tmp_path, "--name", "Paws", "--address", addr, "--ufvk", UFVK_TEST, "--birthday", "3700000")
    assert rc == 0
    html = (out / "donate-qr.html").read_text(encoding="utf-8")
    assert "<svg" in html and addr in html and "no donor code" in html
    assert (out / "fund.ufvk.txt").read_text(encoding="utf-8").strip() == UFVK_TEST
    assert (out / "fund.birthday.txt").read_text(encoding="utf-8").strip() == "3700000"
    assert json.loads((out / "fund.json").read_text(encoding="utf-8"))["campaigns"][0]["address"] == addr


@pytest.mark.parametrize("args, why", [
    (["--address", "utest1qqqq"], "address"),                       # bad checksum
    (["--network", "main", "--address", "DEMO"], "address"),        # testnet address for a mainnet fund
    (["--network", "main", "--ufvk", UFVK_TEST], "testnet"),        # testnet key for a mainnet fund
    (["--ufvk", "secret-extended-key-test1qqqq"], "spending key"),  # a spending key is refused
    (["--ufvk", " ".join(["abandon"] * 24)], "seed phrase"),        # so is a seed phrase
    (["--slug", "Bad_Slug"], "slug"),
    (["--langs", "kk,de"], "languages"),
    (["--network", "regtest"], "network"),
])
def test_bad_answers_are_refused_and_nothing_is_written(tmp_path, capsys, args, why):
    args = [demo_address("newfund") if a == "DEMO" else a for a in args]
    rc, out = _run(tmp_path, "--name", "Paws", *args)
    assert rc == 1 and why in capsys.readouterr().err
    assert not out.exists()


def test_transparent_address_cannot_take_memos(tmp_path, capsys):
    from core.address import b58check_encode

    t_addr = b58check_encode(bytes.fromhex("1d25") + bytes(20))  # tm... testnet transparent
    rc, _ = _run(tmp_path, "--name", "Paws", "--address", t_addr)
    assert rc == 1 and "memo" in capsys.readouterr().err


def test_mainnet_readme_says_receive_only_and_untested(tmp_path):
    rc, out = _run(tmp_path, "--name", "Grants Q1", "--preset", "grants", "--network", "mainnet", "--langs", "en")
    assert rc == 0
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "mainnet" in readme and "receive-only" in readme and "--network main" in readme
    assert "## Как" not in readme and "(en)" in readme
    assert "uview1" in (out / "VIEWING_KEY.md").read_text(encoding="utf-8")


def test_non_latin_name_needs_a_slug_and_titles_follow_languages(tmp_path, capsys):
    rc, _ = _run(tmp_path, "--name", "Мейірім")
    assert rc == 1 and "slug" in capsys.readouterr().err
    rc, out = _run(tmp_path, "--name", "Мейірім", "--slug", "meyirim", "--title-ru", "Милосердие")
    assert rc == 0
    c = json.loads((out / "fund.json").read_text(encoding="utf-8"))["campaigns"][0]
    assert (c["title_kk"], c["title_ru"], c["title_en"]) == ("Мейірім", "Милосердие", "Мейірім")


def test_does_not_overwrite_without_force(tmp_path, capsys):
    assert _run(tmp_path, "--name", "Paws")[0] == 0
    assert _run(tmp_path, "--name", "Paws")[0] == 1 and "not empty" in capsys.readouterr().err
    assert _run(tmp_path, "--name", "Paws", "--force")[0] == 0


def test_interactive_answers(tmp_path):
    answers = iter(["Chess club", "", "ru,en", "club", "test", "auto", "0.5", ""])
    rc = N.main(["--interactive", "--out", str(tmp_path / "o")], read=lambda prompt: next(answers))
    assert rc == 0
    doc = json.loads((tmp_path / "o" / "fund.json").read_text(encoding="utf-8"))
    assert doc["campaigns"][0]["slug"] == "chess-club" and doc["drafts"][0]["quorum_bps"] == 5000


def test_without_a_terminal_and_without_flags_it_does_not_hang(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(""))
    assert N.main(["--out", str(tmp_path / "o")]) == 2
    assert "--name" in capsys.readouterr().err


@pytest.mark.parametrize("folder, args", [
    ("charity", ["--name", "Paws of Almaty", "--slug", "paws-almaty", "--preset", "simple", "--goal", "5",
                 "--title-kk", "Алматы мысықтары", "--title-ru", "Кошки Алматы"]),
    ("student-club", ["--name", "Robotics club", "--preset", "club", "--langs", "kk,ru,en"]),
    ("grant-round", ["--name", "Community grants Q1", "--slug", "grants-q1", "--preset", "grants", "--langs", "en"]),
])
def test_committed_examples_are_what_the_tool_writes(tmp_path, folder, args):
    rc, out = _run(tmp_path, *args)
    assert rc == 0
    want = EXAMPLES / folder
    assert sorted(p.name for p in want.iterdir()) == sorted(p.name for p in out.iterdir())
    for p in out.iterdir():
        assert (want / p.name).read_text(encoding="utf-8") == p.read_text(encoding="utf-8"), p.name
