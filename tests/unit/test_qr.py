import pytest

from core.qr import qr_png, qr_png_bytes, qr_svg

URI = "zcash:ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez?amount=1"


def test_png_bytes_and_file(tmp_path):
    data = qr_png_bytes(URI)
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    p = qr_png(URI, tmp_path / "sub" / "x.png")
    assert p.read_bytes() == data


def test_png_decodes_back_if_decoder_available(tmp_path):
    pyzbar = pytest.importorskip("pyzbar.pyzbar")
    from PIL import Image

    p = qr_png(URI, tmp_path / "x.png")
    assert pyzbar.decode(Image.open(p))[0].data.decode() == URI


def test_svg():
    svg = qr_svg(URI, title="A <b> & c")
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "<title>A &lt;b&gt; &amp; c</title>" in svg
    assert 'viewBox="0 0 ' in svg and "M" in svg
    assert qr_svg(URI) == qr_svg(URI)


def test_empty_data_rejected():
    with pytest.raises(ValueError):
        qr_svg("")
    with pytest.raises(ValueError):
        qr_png_bytes("")
