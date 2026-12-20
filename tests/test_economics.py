"""python -m tools economics: price vs AI cost per paid report at the dated rate, from the public books only."""

import json

import pytest

from tools import economics as E


def test_unit_economics_on_a_small_book():
    orders = [{"calls": 1, "ai_cost_cents": 0.5}, {"calls": 1, "ai_cost_cents": 1.5},
              {"calls": 0, "ai_cost_cents": 0}]  # a template-only order called no model: not in the mean
    u = E.unit_economics(orders, 100_000, kzt_per_zec=300_000, usd_per_zec=600)  # 500 KZT per USD
    assert u["price_kzt"] == 300.0 and u["price_cents"] == 60.0 and u["model_orders"] == 2
    assert (u["ai_mean_cents"], u["ai_max_cents"]) == (1.0, 1.5)
    assert (u["ai_mean_kzt"], u["ai_max_kzt"]) == (5.0, 7.5)
    assert (u["margin_mean_kzt"], u["margin_worst_kzt"]) == (295.0, 292.5)
    assert u["breakeven_usd_per_zec"] == 15.0  # 1.5 cents / 0.001 ZEC
    empty = E.unit_economics([], 100_000, 300_000, 600)
    assert empty["ai_mean_cents"] == 0 and empty["margin_worst_kzt"] == 300.0


def test_break_even_reports():
    assert E.break_even_reports(5000, 309.32) == 17
    assert E.break_even_reports(0, 10) == 0
    assert E.break_even_reports(100, 0) is None and E.break_even_reports(100, -1) is None
    with pytest.raises(ValueError):
        E.break_even_reports(-1, 10)


def test_committed_numbers_follow_from_the_books_and_the_dated_rate(capsys):
    rate = E.load_rate()
    assert rate["date"] == "2026-12-20" and rate["kzt_per_zec"] == 313296 and rate["usd_per_zec"] == 672.9
    assert E.main(["--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["unit"]["price_kzt"] == 313.3 and d["unit"]["model_orders"] == 9
    assert d["unit"]["ai_max_cents"] == 0.8533 and d["break_even_reports"] == {"5000.0": 17, "20000.0": 65}
    run = (E.ROOT / "docs" / "runs" / "unit-economics-2026-12-20.txt").read_text(encoding="utf-8")
    assert "313.3 KZT" in run and "needs 17 reports a month" in run and "no outside demand is assumed" in run


def test_rate_file_must_hold_both_prices(tmp_path):
    f = tmp_path / "r.json"
    for bad in ({"kzt_per_zec": 1}, {"kzt_per_zec": 1, "usd_per_zec": True}, {"kzt_per_zec": -1, "usd_per_zec": 1}):
        f.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError):
            E.load_rate(f)
