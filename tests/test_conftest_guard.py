"""The real-files guard in conftest compares content, not mtime: a live service that rewrites its book
unchanged (``paidreport serve`` does every 20 s) must not fail whichever test is running at that moment."""

from __future__ import annotations

import os

from conftest import _snapshot


def test_an_unchanged_rewrite_is_not_a_change(tmp_path):
    book = tmp_path / "secrets" / "paid_reports.main.json"
    book.parent.mkdir()
    book.write_text('{"orders": {}}', encoding="utf-8")
    before = _snapshot((tmp_path / "secrets",), tmp_path)
    tmp = book.with_name(".paid-x")
    tmp.write_text('{"orders": {}}', encoding="utf-8")  # the service's atomic save, mid-write
    assert _snapshot((tmp_path / "secrets",), tmp_path) == before
    os.replace(tmp, book)
    st = book.stat()
    os.utime(book, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert _snapshot((tmp_path / "secrets",), tmp_path) == before


def test_a_changed_or_new_file_is_a_change(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "a.json").write_text("1", encoding="utf-8")
    before = _snapshot((d,), tmp_path)
    (d / "a.json").write_text("2", encoding="utf-8")  # same size, other bytes
    os.utime(d / "a.json", ns=(0, (d / "a.json").stat().st_mtime_ns + 1_000_000_000))
    assert _snapshot((d,), tmp_path) != before
    (d / "a.json").write_text("1", encoding="utf-8")
    (d / "b.json").write_text("{}", encoding="utf-8")
    assert _snapshot((d,), tmp_path) != before
