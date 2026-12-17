"""Printable campaign poster: python -m tools poster <slug>."""

import json
import xml.etree.ElementTree as ET

import pytest

from core.audit import ufvk_fingerprint
from core.chain_mock import DEMO_VIEWING_KEY
from tools import poster

SVG = "{http://www.w3.org/2000/svg}"


def render(tmp_path, *args):
    out = tmp_path / "p.svg"
    assert poster.main([*args, "--out", str(out)]) == 0
    return out.read_text(encoding="utf-8")


def test_demo_poster_is_a4_self_contained_and_says_demo(tmp_path, capsys):
    s = render(tmp_path, "baspana-almaty", "--url", "https://fund.example/")
    root = ET.fromstring(s)  # well-formed XML
    assert root.get("width") == "210mm" and root.get("height") == "297mm"
    text = " ".join(t.text or "" for t in root.iter(SVG + "text"))
    assert "Алматыдағы жануарлар" in text and "Корм для приюта" in text
    assert "ДЕМО" in text and "Testnet" in text
    fp = ufvk_fingerprint(DEMO_VIEWING_KEY)
    assert fp[:4] in text and fp[-4:] in text
    assert "https://fund.example/#/c/baspana-almaty" in text
    assert "http://" not in s.replace("http://www.w3.org", "") and "https://fonts" not in s  # nothing fetched
    assert "data:font/woff2;base64," in s
    assert "local address" not in capsys.readouterr().err


def test_poster_qr_decodes_to_the_campaign_page(tmp_path):
    from core.qr import _matrix

    url = poster.campaign_url("https://fund.example", "auyl-mektep")
    s = poster._qr(url, 0, 0, 80)
    assert f'viewBox="0 0 {len(_matrix(url, 4))}' in s and "QR: https://fund.example/#/c/auyl-mektep" in s


def test_fund_file_source_uses_the_published_key(tmp_path):
    (tmp_path / "fund.json").write_text(json.dumps({"campaigns": [
        {"slug": "auyl-mektep", "title_kk": "Ауыл мектебіне кітаптар", "title_ru": "Книги для сельской школы"}]}),
        encoding="utf-8")
    (tmp_path / "fund.ufvk.txt").write_text("uviewtest1abc def\n", encoding="ascii")
    (tmp_path / "fund.birthday.txt").write_text("4752783\n", encoding="ascii")
    s = render(tmp_path, "auyl-mektep", "--fund", str(tmp_path / "fund.json"), "--url", "https://fund.example")
    assert "ДЕМО" not in s and "4 752 783" in s and "--birthday 4752783" in s
    fp = ufvk_fingerprint("uviewtest1abc def")
    assert " ".join(fp[i:i + 4] for i in range(0, 32, 4)) in s
    assert "uviewtest1" not in s  # the fingerprint, not the key itself


def test_local_url_warns_and_bad_input_fails(tmp_path, capsys):
    render(tmp_path, "auyl-mektep")
    assert "local address" in capsys.readouterr().err
    for url, local in (("http://192.168.1.5:8000", True), ("http://localhost", True),
                       ("https://fund.example", False), ("http://8.8.8.8", False)):
        assert poster.is_local(url) is local
    with pytest.raises(SystemExit):
        poster.main(["no-such-campaign", "--out", str(tmp_path / "x.svg")])
    with pytest.raises(SystemExit):
        poster.main(["../etc", "--out", str(tmp_path / "x.svg")])


def test_titles_are_escaped(tmp_path):
    info = {"slug": "x", "title_kk": "<script>alert(1)</script> & co", "title_ru": "a", "network": "testnet",
            "demo": False, "fingerprint": "ab" * 32, "birthday": 1}
    s = poster.poster_svg(info, "https://fund.example/#/c/x", embed_font=False)
    ET.fromstring(s)
    assert "<script>" not in s and "&lt;script&gt;" in s
