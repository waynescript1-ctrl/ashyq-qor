"""#/ai "What is sent to the AI": the sample report's prompt, built by the same code as a real paid call
(core.paid_report.prompt_preview -> report_input + core.inference.build_prompt), offline, with no network; a scan
of the built prompt for addresses, viewing keys, memos, donor codes, vote keys and buyer codes; the price in ZEC
(tenge only with a dated rate in the repository); the page in kk / ru / en, hostile strings, the snapshot."""

from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

from core import inference as inf
from core import paid_report as pr
from tests.test_books_page import EVIL
from tests.test_security_web import BAD
from tools import paidreport as P

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
RUN = json.loads((ROOT / "docs" / "runs" / "live-round.audit.json").read_text(encoding="utf-8"))

# what must never be in a prompt: Zcash addresses of every kind, viewing keys, the AQ1 memo grammar
ADDRESS = re.compile(r"\b(?:u1|utest1|uregtest1|zs1|ztestsapling1|tex1|textest1)[0-9a-z]{20,}|\bt[13m][1-9A-HJ-NP-Za-km-z]{25,}")
UFVK = re.compile(r"\b(?:uview|uivk|zxview|zxivk)(?:test|regtest)?1?[0-9a-z]{20,}", re.I)
MEMO = re.compile(r"\bAQ1\b|AQ1\||\|(?:VOTE|PROP|OUT|RPT|VETO)\|")


def _secrets() -> dict[str, set[str]]:
    """Every private-ish value of the recorded run: whole memos, donor codes, vote keys, buyer codes, the
    free text of donors' memos, the fund's viewing keys. The fund's own receipt note on a payment out is public."""
    memos, donors, votes, buyers, notes = set(), set(), set(), set(), set()
    for r in RUN["rows"]:
        m = r.get("memo_raw") or ""
        memos.add(m)
        parts = m.split("|")
        if r["direction"] == "in" and len(parts) == 4:  # AQ1|campaign|donor code|note
            donors.add(parts[2])
            if parts[3].strip():
                notes.add(parts[3])
        if r["direction"] == "in" and len(parts) == 7 and parts[2] == "VOTE":
            donors.add(parts[4])
            votes.add(parts[6])
        p = pr.parse_paid_memo(m)
        if p:
            buyers.add(p["nonce"])
    keys = {f.read_text(encoding="utf-8").strip() for f in (ROOT / "infra").glob("*.ufvk.txt")}
    return {"memo": memos - {""}, "donor code": donors, "vote key": votes, "buyer code": buyers,
            "donor note": notes, "viewing key": {k for k in keys if k}}


def _scan(text: str) -> list[str]:
    found = [f"{k}: {v}" for k, vals in _secrets().items() for v in vals if v and v in text]
    for name, rx in (("address", ADDRESS), ("viewing key", UFVK), ("memo", MEMO), ("donor code", inf.DONOR_CODE),
                     ("vote key", inf.VOTE_KEY)):
        found += [f"{name}: {m.group(0)}" for m in rx.finditer(inf.TXID.sub(" ", text))]
    return found


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the prompt view opened a network connection")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture(scope="module")
def sample() -> dict:
    return P.ai_input()


def test_the_scan_catches_what_it_looks_for():
    s = _secrets()
    assert s["memo"] and s["donor code"] and s["vote key"] and s["buyer code"] and s["viewing key"]
    hostile = " ".join(["utest1" + "q" * 60, "tmXhn5vHGcz1yqAhBDhMMTCs2QK4Uv8Bxyz", "uviewtest1" + "a" * 60,
                        "AQ1|baspana-almaty|80BZDDPG|for the shelter", "AQ1 RPT auyl-mektep ru 4YE739S9HN",
                        "0.FKJDMDTAYDTNG2PQ", "80BZ-DDPG"])
    kinds = {x.split(":")[0] for x in _scan(hostile)}
    assert {"address", "viewing key", "memo", "donor code", "vote key", "buyer code", "donor note"} <= kinds


@pytest.mark.parametrize("lang", pr.LANGS)
def test_the_sample_prompt_holds_no_donor_data_address_key_or_memo(sample, lang):
    v = sample["by_lang"][lang]
    assert _scan(v["prompt"]) == [], _scan(v["prompt"])
    assert v["outbound_problem"] is None  # the check the real call runs before anything leaves the machine
    # the only memo text in it is the fund's own receipt note on its payment out, which the audit already shows
    outs = [r["memo_raw"].split("|")[-1] for r in RUN["rows"] if r["direction"] == "out" and "|OUT|" in r["memo_raw"]]
    assert any(o in v["input_text"] for o in outs)


@pytest.mark.parametrize("lang", pr.LANGS)
def test_the_view_is_the_real_prompt(sample, lang):
    v = sample["by_lang"][lang]
    assert v["prompt"] == inf.build_prompt(v["input_text"], lang)
    assert v["prompt"] == inf.PROMPT[lang].format(facts="\n".join(v["facts"]), retry="", text=v["input_text"])
    assert v["instruction"] == inf.PROMPT[lang] and v["retry_instruction"] == inf.RETRY[lang]
    assert v["model"] == inf.OVERPAY_MODEL and v["authorization_cents"] == inf.OVERPAY_MAX_CENTS
    assert sample["campaign"] == "baspana-almaty" and sample["chain"] == "replay"
    assert "4761185" in v["prompt"] and v["as_of_height"] == 4761185


def test_a_real_report_sends_exactly_the_previewed_prompt(no_network, tmp_path):
    """report_maker (the paid call) and prompt_preview share report_input: the fake model gets the very prompt."""
    sent: list[str] = []

    def call(prompt: str):
        sent.append(prompt)
        return "nothing useful", {"charged_cents": 0.1, "authorized_cents": 5}

    explain = lambda slug, lang: {"sentences": ["A: 1.5 ZEC raised, donations: 3.", "Balance 1.5 ZEC."],  # noqa: E731
                                  "as_of_height": 4761185}
    ai = inf.Backend("overpay", call, "fake order API", remote=True)
    out = pr.report_maker(explain, ai, env={"INFERENCE_DATA_DIR": str(tmp_path)},
                          may_retry=lambda spent: False)("x", "en")
    view = pr.prompt_preview(explain, "x", "en")
    assert sent[0] == view["prompt"] and out["source"] == "template"
    assert view["input_text"] == "A: 1.5 ZEC raised, donations: 3. Balance 1.5 ZEC."


def test_preview_is_pure(no_network, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    explain = lambda slug, lang: {"sentences": ["Spent 0 ZEC."], "as_of_height": 1}  # noqa: E731
    pr.prompt_preview(explain, "x", "ru")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(KeyError):
        pr.prompt_preview(lambda s, l: None, "missing", "en")


def test_a_template_with_a_viewing_key_is_flagged_before_it_could_go():
    key = "uviewtest1" + "a" * 80
    v = pr.prompt_preview(lambda s, l: {"sentences": [f"Import {key}."], "as_of_height": 1}, "x", "en")
    assert v["outbound_problem"] == "text holds a viewing key" and _scan(v["prompt"])


def test_the_dated_tenge_rate_of_the_repository_is_used_and_checked(sample, tmp_path):
    assert sample["kzt_rate"] == P.dated_kzt_rate() and sample["kzt_rate"]["date"] == "2026-12-20"
    f = tmp_path / "rate.json"
    f.write_text(json.dumps({"kzt_per_zec": 250000, "date": "2026-12-19", "source": "a public exchange page"}),
                 encoding="utf-8")
    assert P.dated_kzt_rate(f) == {"kzt_per_zec": 250000.0, "date": "2026-12-19", "source": "a public exchange page"}
    for bad in ({"kzt_per_zec": 250000}, {"kzt_per_zec": -1, "date": "2026-12-19"}, {"kzt_per_zec": True, "date": "2026-12-19"},
                {"kzt_per_zec": 1, "date": EVIL}, [1]):
        f.write_text(json.dumps(bad), encoding="utf-8")
        assert P.dated_kzt_rate(f) is None, bad


def test_cli_prints_the_prompt(capsys):
    assert P.main(["prompt", "--lang", "kk"]) == 0
    out = capsys.readouterr().out
    assert inf.PROMPT["kk"].split("{facts}")[0] in out and "not sent: donor_codes, addresses" in out
    assert P.main(["prompt", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert set(d["by_lang"]) == set(pr.LANGS) and d["format"] == P.AI_INPUT_FORMAT


def test_the_books_export_carries_it_and_the_snapshot_freezes_it(tmp_path):
    from tools import snapshot

    d = P.load_public()
    assert d["ai_input"]["by_lang"]["en"]["prompt"] == P.ai_input()["by_lang"]["en"]["prompt"]
    data = snapshot.build(tmp_path / "s", "replay")
    frozen = json.loads(data[snapshot.BOOKS_KEY]["body"])
    assert set(frozen["ai_input"]["by_lang"]) == set(pr.LANGS)
    assert _scan(json.dumps(frozen["ai_input"], ensure_ascii=False)) == []


def _render(tmp_path: Path, ledger: dict | None, lang: str = "en") -> str:
    from tests.test_books_page import _snapshot_payload

    p = _snapshot_payload()
    if ledger is not None:
        p["/api/paid-reports/ledger"] = ledger
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(p), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f), "#/ai", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


@needs_node
def test_page_in_english(tmp_path):
    page = _render(tmp_path, P.load_public())
    assert '<h2 id="ai-sent-h">What is sent to the AI</h2>' in page
    assert "No donor data, addresses, viewing keys or donors&#39; memos are sent" in page or \
        "No donor data, addresses, viewing keys or donors' memos are sent" in page
    assert "Food for an animal shelter in Almaty" in page and "counted to block 4,761,185" in page
    assert "Rewrite this text in simpler English for a non-technical donor." in page
    assert "<code>- 4761185 (block height)</code>" in page
    assert "Price: 0.001 ZEC" in page and "≈ 313 ₸ at the rate recorded on 2026-12-20" in page
    assert "<code>python -m tools paidreport prompt --lang en</code>" in page and "openai/gpt-5-mini" in page
    assert page.count('tabindex="0"><code>') == 3  # each prompt block can be scrolled from the keyboard
    assert _scan(page.split('id="ai-sent-h"')[1]) == []


@needs_node
@pytest.mark.parametrize("lang,head,instr", [("ru", "Что отправляется ИИ", "Перескажи этот текст проще"),
                                             ("kk", "ЖИ-ге не жіберіледі", "Осы мәтінді техникадан алыс")])
def test_page_in_russian_and_kazakh(tmp_path, lang, head, instr):
    page = _render(tmp_path, P.load_public(), lang)
    assert head in page and instr in page and f'lang="{lang}"' in page
    assert f"<code>python -m tools paidreport prompt --lang {lang}</code>" in page
    for english in ("What is sent to the AI", "No donor data", "The public input", "No dated ZEC-to-tenge rate"):
        assert english not in page, english


@needs_node
def test_page_shows_tenge_only_with_a_dated_rate(tmp_path):
    d = P.load_public()
    d["ai_input"]["kzt_rate"] = {"kzt_per_zec": 250000, "date": "2026-12-19", "source": "a public exchange page"}
    page = _render(tmp_path, d)
    assert "≈ 250 ₸ at the rate recorded on 2026-12-19 (a public exchange page)" in page
    d["ai_input"]["kzt_rate"] = {"kzt_per_zec": 250000, "date": EVIL}
    page = _render(tmp_path, d)
    assert "₸" not in page and "No dated ZEC-to-tenge rate" in page


@needs_node
def test_page_without_the_view_says_so(tmp_path):
    page = _render(tmp_path, None)
    assert "What is sent to the AI" in page and "python -m tools paidreport prompt --lang en" in page
    assert "No donor data" in page


@needs_node
def test_page_escapes_hostile_strings(tmp_path):
    d = P.load_public()
    a = d["ai_input"]
    a["titles"] = {"en": EVIL}
    a["campaign"] = EVIL
    a["price_zat"] = EVIL
    a["kzt_rate"] = {"kzt_per_zec": 1, "date": "2026-12-19", "source": EVIL}
    v = a["by_lang"]["en"]
    v.update(lang=EVIL, instruction=EVIL, input_text=EVIL, prompt=EVIL, facts=[EVIL, EVIL], model=EVIL,
             retry_instruction=EVIL, as_of_height=EVIL, authorization_cents=EVIL)
    page = _render(tmp_path, d)
    assert "&lt;img src=x" in page and 'id="ai-sent-h"' in page
    for bad in BAD + ("<svg onload", "<img", 'onmouseover="alert'):
        assert bad not in page, bad
    assert 'lang="en"' in page  # an unknown language falls back to the page's own
