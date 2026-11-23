from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.apattern.calendar_util import last_complete_month, quiet_until
from app.apattern.indicators import (
    is_approaching_cross,
    is_golden_cross,
    is_pure_right_trend,
    is_right_side_bounce,
    is_short_right_trend,
    macd_frame,
    percentile,
)
from app.apattern.messages import daily_report, position_message
from app.apattern.rules import (
    MACD_FAST,
    MACD_SIGNAL,
    MACD_SLOW,
    PositionState,
    add_months,
    evaluate_month,
    paper_fill_add,
    replay,
    stop_price,
)
from app.apattern.sources import parse_eastmoney_kline


def test_macd_uses_documented_ewm_parameters() -> None:
    closes = [float(i) for i in range(1, 80)]
    months = [add_months("2010-01", i) for i in range(len(closes))]
    frame = macd_frame(months, closes)
    series = pd.Series(closes, dtype="float64")
    dif = series.ewm(span=MACD_FAST, adjust=False, min_periods=MACD_FAST).mean() - series.ewm(
        span=MACD_SLOW, adjust=False, min_periods=MACD_SLOW
    ).mean()
    dea = dif.ewm(span=MACD_SIGNAL, adjust=False, min_periods=MACD_SIGNAL).mean()
    assert frame["dif"].isna().iloc[24]
    assert frame["dif"].notna().iloc[25]
    pd.testing.assert_series_equal(frame["dif"], dif, check_names=False)
    pd.testing.assert_series_equal(frame["dea"], dea, check_names=False)


def test_golden_cross_requires_dif_below_zero() -> None:
    assert is_golden_cross(-0.2, -0.1, -0.05, -0.1)
    assert not is_golden_cross(-0.2, -0.1, 0.2, 0.1)
    assert not is_golden_cross(-0.05, -0.1, -0.02, -0.08)


def test_approaching_cross_needs_a_halved_gap_below_zero() -> None:
    assert is_approaching_cross(-0.20, -0.05, -0.12, -0.08)
    assert not is_approaching_cross(-0.20, -0.05, -0.02, -0.08)
    assert not is_approaching_cross(0.10, 0.20, 0.12, 0.18)


def test_right_side_percentile_is_wider_than_the_watch_list() -> None:
    from app.apattern.indicators import passes_percentile, passes_right_percentile

    assert passes_percentile(20)
    assert not passes_percentile(50)
    assert passes_right_percentile(50)
    assert not passes_right_percentile(50.1)


def test_pure_right_trend_needs_rising_averages_close_to_the_line() -> None:
    closes = [100 * (1.0018**i) for i in range(80)]
    assert is_pure_right_trend(closes)
    assert not is_pure_right_trend(list(reversed(closes)))
    extended = closes[:-1] + [closes[-1] * 1.08]
    assert not is_pure_right_trend(extended)


def test_short_right_trend_needs_a_volume_breakout() -> None:
    closes = [10.0] * 40 + [10.3, 10.8, 11.2, 11.8, 12.4]
    quiet = [100.0] * 40
    heavy = quiet + [400.0, 500.0, 450.0, 480.0, 520.0]
    assert is_short_right_trend(closes, heavy)
    assert not is_short_right_trend(closes, quiet + [100.0] * 5)
    assert not is_pure_right_trend(closes)


def test_right_side_bounce_requires_a_fresh_turn_near_the_low() -> None:
    base = [10.0] * 11
    assert is_right_side_bounce(11.5, 10.0, base + [11.5])
    assert not is_right_side_bounce(9.6, 10.0, base + [9.6])
    assert not is_right_side_bounce(13.0, 12.0, [10.0] + [13.0] * 11)


def test_recent_months_and_small_cap() -> None:
    from app.apattern.rules import cap_is_small, recent_months
    from app.apattern.sources import cap_yi_from_raw, parse_tencent_month
    from app.apattern.pipeline import choose_bars

    assert recent_months("2026-10", 3) == ["2026-08", "2026-09", "2026-10"]
    assert cap_is_small(49.9)
    assert not cap_is_small(50)
    assert not cap_is_small(None)
    assert cap_yi_from_raw(5_000_000_000) == pytest.approx(50)
    assert cap_yi_from_raw(18253.82) == pytest.approx(18253.82)
    bars = parse_tencent_month(
        "600519",
        [["2026-09-30", "10", "11", "12", "9", "100"], ["2026-08-31", "9", "10", "11", "8", "90"]],
        "2026-09-01",
        "tencent",
    )
    assert [bar["month"] for bar in bars] == ["2026-09"]
    assert bars[0]["close"] == 11
    short = [{"month": "2026-01", "open": 1, "high": 2, "low": 1, "close": 1.5, "adjust_flag": "qfq"}]
    longer = short + [{"month": "2026-02", "open": 1, "high": 2, "low": 1, "close": 1.6, "adjust_flag": "qfq"}]
    assert choose_bars([[], short, longer]) == longer


def test_percentile_is_share_of_prior_closes_at_or_below_price() -> None:
    closes = [float(i) for i in range(1, 37)]
    assert percentile(7, closes) == pytest.approx(7 / 36 * 100)
    assert percentile(7, closes) <= 20
    assert percentile(8, closes) > 20
    assert percentile(0.5, closes) == 0
    assert percentile(7, closes[:35]) is None


def test_state_machine_add_stop_and_expiry() -> None:
    state = PositionState(entry_price=100, entry_month="2026-01")
    assert evaluate_month(state, "2026-01", 95) == []
    assert evaluate_month(state, "2026-06", 93) == []
    added = evaluate_month(state, "2026-02", 90)
    assert added[0].kind == "add"
    assert added[0].threshold == pytest.approx(92.5)
    assert "止损" not in added[0].note

    gap = evaluate_month(state, "2026-02", 70)
    assert [item.kind for item in gap] == ["add"]
    assert "止损" in gap[0].note

    state.status = "pending_add"
    assert evaluate_month(state, "2026-03", 80) == []
    paper_fill_add(state)
    assert state.quality == "low"
    stopped = evaluate_month(state, "2026-03", 80)
    assert stopped[0].kind == "stop"
    assert stopped[0].threshold == pytest.approx(stop_price(100))
    assert evaluate_month(state, "2026-03", 82) == []

    expiry_state = PositionState(entry_price=100, entry_month="2026-01")
    assert evaluate_month(expiry_state, "2026-12", 50)[0].kind == "expiry"


def test_replay_high_quality_holds_twelve_months() -> None:
    bars = [(add_months("2026-01", i), 110.0) for i in range(12)]
    result = replay(bars, "2026-01", 100)
    assert result["reason"] == "expiry"
    assert result["added"] is False
    assert result["position_return"] == pytest.approx(0.1)


def test_last_complete_month_and_quiet_hours() -> None:
    zone = ZoneInfo("Asia/Shanghai")
    ordinary = datetime(2026, 11, 17, 18, 0, tzinfo=zone)
    assert last_complete_month(ordinary, None) == "2026-10"
    month_end = datetime(2026, 11, 30, 18, 0, tzinfo=zone)
    assert last_complete_month(month_end, ["2026-11-30", "2026-12-01"]) == "2026-11"
    morning = datetime(2026, 11, 30, 10, 0, tzinfo=zone)
    assert last_complete_month(morning, ["2026-11-30", "2026-12-01"]) == "2026-10"

    late = datetime(2026, 11, 17, 23, 30, tzinfo=zone)
    until = quiet_until(late, "23:00-07:30")
    assert until is not None and until.day == 18 and until.hour == 7
    noon = datetime(2026, 11, 17, 12, 0, tzinfo=zone)
    assert quiet_until(noon, "23:00-07:30") is None
    early = datetime(2026, 11, 17, 7, 0, tzinfo=zone)
    until = quiet_until(early, "23:00-07:30")
    assert until is not None and until.day == 17 and until.hour == 7


def test_eastmoney_kline_field_order() -> None:
    bars = parse_eastmoney_kline("600436", ["2026-10-31,10,11,12,9,1000,1"], "eastmoney")
    assert bars[0]["open"] == 10
    assert bars[0]["close"] == 11
    assert bars[0]["high"] == 12
    assert bars[0]["low"] == 9
    assert bars[0]["month"] == "2026-10"
    assert bars[0]["adjust_flag"] == "qfq"


def test_add_message_mentions_rule_prices() -> None:
    from app.apattern.messages import html_document

    title, body = position_message(
        "add",
        {"code": "600436", "name": "片仔癀", "entry_date": "2026-11-03", "entry_price": 100, "quality": "high", "qty_ratio": 0.5},
        90,
        92.5,
        "月收盘跌破质量线",
    )
    assert title.startswith("可以补仓")
    assert "片仔癀" in title
    assert "0.925" in body
    assert "81.81" in body
    page = html_document([(title, body)])
    assert "你要做的事" in page
    assert "92.50 元" in page


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("APATTERN_DB", str(tmp_path / "apattern.db"))
    monkeypatch.setenv("APATTERN_NO_SCHEDULER", "1")
    from app.apattern import store

    store.init_db()
    return store


def _bar(month: str, close: float) -> dict:
    return {
        "month": month,
        "trade_date": f"{month}-28",
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "volume": 1,
        "adjust_flag": "qfq",
        "source": "test",
        "is_complete": 1,
    }


def test_dedupe_and_mark_are_idempotent(db) -> None:
    from app.apattern import positions
    from app.apattern.scanner import decide_status

    db.insert_signal(
        {
            "code": "000001",
            "name": "平安银行",
            "cross_month": "2026-01",
            "dif": -0.1,
            "dea": -0.2,
            "signal_close": 10,
            "entry_month": "2026-02",
            "status": "confirmed",
            "theoretical_entry": 10,
            "pct_rank": 10,
        }
    )
    assert decide_status("000001", "2026-10", True, 10) == "deduped"
    assert decide_status("000001", "2027-01", False, None) == "awaiting_entry"

    db.upsert_month_bars("000001", [_bar("2026-01", 100), _bar("2026-02", 90)])
    db.set_complete_until("2026-02")
    position_id = positions.open_manual("000001", "2026-01-05", 100, "平安银行")
    first = positions.mark_month("2026-02")
    assert [item["kind"] for item in first] == ["add"]
    assert positions.mark_month("2026-02") == []
    assert db.get_position(position_id)["status"] == "pending_add"

    positions.fill(position_id, "add", 92.5, "2026-02-27")
    db.upsert_month_bars("000001", [_bar("2026-03", 80)])
    db.set_complete_until("2026-03")
    stopped = positions.mark_month("2026-03")
    assert stopped[0]["kind"] == "stop"
    assert positions.mark_month("2026-03") == []


def test_scan_persists_a_real_macd_cross(db) -> None:
    from app.apattern.rules import add_months
    from app.apattern.scanner import scan_market

    closes = [80 - i * 0.6 for i in range(70)] + [38 + i * 1.2 for i in range(1, 25)]
    months = [add_months("2010-01", i) for i in range(len(closes))]
    db.upsert_stocks([{"code": "600000", "name": "测试", "status": "listed"}])
    db.upsert_month_bars("600000", [_bar(month, close) for month, close in zip(months, closes)])
    db.set_complete_until(months[-1])
    scan_market("2015-11", "test", True)
    saved = db.get_signal("600000", "2015-11")
    assert saved is not None
    assert saved["dif"] <= 0
    assert saved["status"] in {"confirmed", "rejected_pct", "awaiting_entry"}


def test_position_does_not_use_price_from_before_entry(db) -> None:
    from fastapi.testclient import TestClient

    from app.apattern import positions
    from app.apattern.web import app

    db.upsert_stocks([{"code": "600436", "name": "片仔癀", "status": "listed"}])
    db.upsert_month_bars("600436", [_bar("2026-10", 128.59)])
    db.set_complete_until("2026-10")
    positions.open_manual("600436", "2026-11-03", 130.5, "片仔癀")
    with TestClient(app) as client:
        page = client.get("/")
    assert page.status_code == 200
    assert "130.50" in page.text
    assert "-1.5%" not in page.text


def test_daily_report_uses_the_fixed_pick_template() -> None:
    from app.apattern.messages import html_document

    title, body = daily_report(
        "2026-11-19",
        "2026-10",
        [{"name": "亨通光电", "code": "600487"}, {"name": "重复", "code": "600487"}, {"name": "没代码", "code": ""}],
        pure=[{"name": "牧原股份", "code": "002714"}, {"name": "迈瑞医疗", "code": "300760"}],
        shorts=[{"name": "常山北明", "code": "000158"}],
    )
    lines = body.splitlines()
    assert title == "每日推荐 2026-11-19"
    assert lines[:3] == ["STOCKAPP_PICKS v1", "date: 2026-11-19", "month: 2026-10"]
    assert "可以买一半: 1" in lines
    assert "600487|亨通光电" in lines
    assert lines.index("纯右侧: 2") < lines.index("002714|牧原股份") < lines.index("300760|迈瑞医疗")
    assert "短线右侧: 1" in lines
    assert "000158|常山北明" in lines
    assert "END_STOCKAPP_PICKS" in lines
    page = html_document([(title, body)])
    assert "<pre" in page
    assert "002714|牧原股份" in page


def test_home_page_renders(db) -> None:
    from fastapi.testclient import TestClient

    from app.apattern.web import app

    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "A形态监控" in page.text
        assert "测试推送" in page.text
        exported = client.get("/export/signals.csv")
        assert exported.status_code == 200
        assert "代码" in exported.text
