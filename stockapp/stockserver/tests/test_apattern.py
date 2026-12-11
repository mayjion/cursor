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


def test_main_force_surge_needs_both_a_large_gain_and_real_inflow() -> None:
    from app.apattern.indicators import is_main_force_surge

    assert is_main_force_surge(0.10, 0.266, 0.0124)
    assert is_main_force_surge(0.10, 0.245, 0.0272)
    assert not is_main_force_surge(0.0227, 0.078, 0.0048)
    assert not is_main_force_surge(0.10, 0.15, 0.02)
    assert not is_main_force_surge(0.10, 0.25, 0.008)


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


def test_missed_after_close_run_is_due_immediately() -> None:
    from app.apattern.scheduler import day_matches, selection_is_due

    zone = ZoneInfo("Asia/Shanghai")
    monday_late = datetime(2026, 11, 23, 17, 24, tzinfo=zone)
    monday_early = datetime(2026, 11, 23, 15, 59, tzinfo=zone)
    saturday = datetime(2026, 11, 21, 17, 0, tzinfo=zone)
    assert day_matches("mon-fri", monday_late.weekday())
    assert not day_matches("mon-fri", saturday.weekday())
    assert selection_is_due(monday_late, "mon-fri", 16, 0, "")
    assert not selection_is_due(monday_early, "mon-fri", 16, 0, "")
    assert not selection_is_due(saturday, "mon-fri", 16, 0, "")
    assert not selection_is_due(monday_late, "mon-fri", 16, 0, "2026-11-23 16:01:00")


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
    assert "主力大涨: 0" in lines
    assert lines.index("短线右侧: 1") < lines.index("主力大涨: 0")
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


def test_industry_report_template_is_stable() -> None:
    from app.apattern.industry_report import FIELDS, render_report
    from app.apattern.messages import html_document
    from app.apattern.notify import mail_subject

    body = render_report(
        "2026-12-01",
        "2026-11-27",
        "2026-09-30",
        ["2026-03-31", "2026-06-30", "2026-09-30"],
        [
            {
                "board": "BK1036",
                "name": "芯片",
                "group": "科技",
                "etf": "512760",
                "price_state": "反弹",
                "earn_state": "扩张",
                "signal": "等价格企稳",
                "pe": 46.6,
                "ret_4w": 7.1,
                "ret_13w": -24.8,
                "ret_26w": -40.0,
                "week_std": 7.6,
                "off_high": -42.0,
                "off_low": 18.0,
                "low_weeks": 4,
                "up_share": 46.2,
                "rev_q1": 20.0,
                "rev_h1": 30.0,
                "rev_q3": 40.0,
                "profit_q1": 50.0,
                "profit_h1": 60.0,
                "profit_q3": 63.0,
                "breadth": 70.0,
                "profit_weighted": 63.0,
                "samples": 80,
            },
            {
                "board": "BK1277",
                "name": "白酒",
                "group": "消费",
                "etf": "",
                "price_state": "抬升",
                "earn_state": "收缩",
                "signal": "价格先行",
                "pe": None,
                "ret_4w": None,
                "samples": None,
            },
        ],
        earnings_cached=False,
    )
    lines = body.splitlines()
    assert lines[0] == "STOCKAPP_ETF v1"
    assert "date: 2026-12-01" in lines
    assert "price_asof: 2026-11-27" in lines
    assert "earnings_asof: 2026-09-30" in lines
    assert "rows: 2" in lines
    field_line = next(line for line in lines if line.startswith("fields:"))
    assert field_line == "fields: " + "|".join(FIELDS)
    data = [line for line in lines if line.startswith("BK")]
    assert data[0].startswith("BK1277|白酒|消费|")
    assert data[1].startswith("BK1036|芯片|科技|512760|")
    assert all(len(line.split("|")) == len(FIELDS) for line in data)
    assert data[0].split("|")[3] == ""
    assert data[0].split("|")[7] == ""
    window = lines[lines.index("STOCKAPP_ETF v1") : lines.index("END_STOCKAPP_ETF") + 1]
    assert all("仅供个人研究" not in line for line in window)
    assert lines[-1].startswith("仅供个人研究")
    assert mail_subject(body) == "每日推荐"
    picks = daily_report("2026-12-01", "2026-10", [])
    assert mail_subject(picks[1]) == "每日推荐"
    page = html_document([("ETF行业报告", body)])
    assert "<pre" in page
    assert "max-width:1080px" in page
    assert "BK1036|芯片|科技|512760|" in page


def test_industry_states_match_the_inflection_rules() -> None:
    from datetime import date

    from app.apattern.industry_report import (
        classify_earnings,
        classify_price,
        classify_signal,
        last_complete_session,
        quarter_ends,
    )

    assert quarter_ends("2026-09-30") == ["2026-03-31", "2026-06-30", "2026-09-30"]
    assert quarter_ends("2026-12-31") == ["2026-06-30", "2026-09-30", "2026-12-31"]
    zone = ZoneInfo("Asia/Shanghai")
    assert last_complete_session(datetime(2026, 12, 1, 10, 36, tzinfo=zone)) == date(2026, 11, 27)
    assert last_complete_session(datetime(2026, 12, 4, 10, 0, tzinfo=zone)) == date(2026, 11, 27)
    assert last_complete_session(datetime(2026, 12, 4, 16, 0, tzinfo=zone)) == date(2026, 12, 4)

    assert classify_earnings([-10, -5, 1], [5, 4, 4], 20) == "拐头"
    assert classify_earnings([-10, -5, 1], [5, 6, 4], 20) == "未确认"
    assert classify_earnings([-20, -12, -6], [8, 6, 3], 20) == "收缩"
    assert classify_earnings([20, 18, 22], [1, 1, 1], 20) == "扩张"
    assert classify_earnings([20, 18, 12], [1, 1, 1], 20) == "扩张放缓"
    assert classify_earnings([5, 2, -4], [1, 1, 1], 20) == "收缩"
    assert classify_earnings([1, 2, 3], [1, 1, 1], 4) == "无数据"

    closes: list[float] = []
    price = 100.0
    for _ in range(24):
        price *= 0.985
        closes.append(price)
    for _ in range(16):
        price *= 1.006
        closes.append(price)
    state, _metrics = classify_price(closes)
    assert state == "定投"

    hot = [100.0] * 30
    price = 100.0
    for _ in range(4):
        price *= 1.05
        hot.append(price)
    assert classify_price(hot)[0] == "过热"

    weak = [100.0] * 30
    price = 100.0
    for _ in range(13):
        price *= 0.99
        weak.append(price)
    assert classify_price(weak)[0] == "走弱"

    assert classify_signal("定投", "拐头") == "共振定投"
    assert classify_signal("定投", "收缩") == "价格先行"
    assert classify_signal("下跌", "扩张") == "等价格企稳"
    assert classify_signal("过热", "扩张") == "过热"
    assert classify_signal("走弱", "收缩") == "走弱"


def test_early_track_template_and_stage_rules() -> None:
    from app.apattern.early_report import FIELDS, classify_signal, classify_stage, render_report, report_slots
    from app.apattern.messages import html_document
    from app.apattern.notify import mail_subject

    assert report_slots("2026-09-30") == (["2023-12-31", "2024-12-31", "2025-12-31"], "2026-09-30")
    assert classify_stage(11.2, 122.6, 60.3, 178.1) == "已爆发"
    assert classify_stage(62.0, 67.7, 58.8, 21.3) == "已爆发"
    assert classify_stage(-37.8, 59.2, 49.9, 33.4) == "已爆发"
    assert classify_stage(-20.1, 8.8, 47.3, 45.3) == "已高增"
    assert classify_stage(-7.9, 22.9, 39.4, 61.1) == "已高增"
    assert classify_stage(2.3, 15.0, 13.1, 75.5) == "刚加速"
    assert classify_stage(-18.5, 23.8, 2.7, 36.4) == "刚加速"
    assert classify_stage(14.6, 2.8, 11.0, 21.6) == "拐点"
    assert classify_stage(-14.1, -5.0, 14.3, 21.4) == "拐点"
    assert classify_stage(-1.6, 2.2, 9.2, 17.6) == "拐点"
    assert classify_stage(-12.9, 3.1, 24.9, 28.0) == "拐点"
    assert classify_stage(10.4, -0.2, 3.8, 2.6) == "前夜"
    assert classify_stage(12.8, 20.1, 16.3, 12.6) == "前夜"
    assert classify_stage(29.8, 22.5, 14.9, -1.8) == "低迷"
    assert classify_stage(6.3, 14.6, 11.4, -27.3) == "低迷"
    assert classify_signal("前夜", "横盘") == "仍在前夜"
    assert classify_signal("前夜", "抬升") == "价格先行"
    assert classify_signal("刚加速", "过热") == "增速已起"
    assert classify_signal("已爆发", "抬升") == "已离开前夜"

    body = render_report(
        "2026-12-01",
        "2026-11-27",
        ["2023-12-31", "2024-12-31", "2025-12-31"],
        "2026-09-30",
        [
            {
                "theme": "封装材料",
                "role": "跟踪",
                "code": "688020",
                "name": "方邦股份",
                "stage": "前夜",
                "signal": "仍在前夜",
                "price_state": "横盘",
                "rev_y1": 10.4,
                "rev_y2": -0.2,
                "rev_y3": 3.8,
                "rev_latest": 2.6,
                "income_yi": 2.8,
                "ret_4w": 1.0,
                "ret_13w": -2.0,
                "ret_26w": 4.0,
                "week_std": 3.0,
                "note": "载板铜箔",
            },
            {
                "theme": "光组件",
                "role": "对照",
                "code": "300308",
                "name": "中际旭创",
                "stage": "已爆发",
                "signal": "已离开前夜",
                "price_state": "抬升",
                "rev_y1": 11.2,
                "rev_y2": 122.6,
                "rev_y3": 60.3,
                "rev_latest": 178.1,
                "income_yi": 695.5,
                "ret_4w": None,
                "note": "光模块整机",
            },
        ],
        earnings_cached=True,
    )
    lines = body.splitlines()
    assert lines[0] == "STOCKAPP_EARLY v1"
    assert "annual_reports: 2023-12-31,2024-12-31,2025-12-31" in lines
    assert "latest_report: 2026-09-30" in lines
    assert "missing: 氧化镓没有单独上市收入主体" in lines
    assert "fields: " + "|".join(FIELDS) in lines
    data = lines[lines.index("fields: " + "|".join(FIELDS)) + 1 : lines.index("END_STOCKAPP_EARLY")]
    assert data[0].startswith("光组件|对照|300308|中际旭创|已爆发|")
    assert data[1].startswith("封装材料|跟踪|688020|方邦股份|前夜|")
    assert all(len(line.split("|")) == len(FIELDS) for line in data)
    window = lines[lines.index("STOCKAPP_EARLY v1") : lines.index("END_STOCKAPP_EARLY") + 1]
    assert all("仅供个人研究" not in line for line in window)
    assert mail_subject(body) == "每日推荐"
    page = html_document([("前夜赛道报告", body)])
    assert "<pre" in page
    assert "max-width:1080px" in page
    assert "688020|方邦股份|" in page


def _value_company(**overrides: object) -> object:
    from app.apattern.value_report import Company

    hist = tuple(float(i) for i in range(1, 101))
    fields = dict(
        code="300001",
        name="测试股份",
        industry="消费电子",
        years=8,
        floor=15.0,
        rev_y=20.0,
        profit_y=18.0,
        pe=35.0,
        pb=4.0,
        pe_hist=hist,
        pb_hist=hist,
        span_days=1200,
        median_profit=35.0,
    )
    fields.update(overrides)
    return Company(**fields)


def test_value_rank_uses_buffett_margin() -> None:
    from app.apattern.messages import html_document
    from app.apattern.notify import mail_subject
    from app.apattern.value_report import (
        FIELDS,
        classify_company,
        durable_record,
        render_report,
        select_buys,
        session_key,
    )

    assert session_key(datetime(2026, 12, 2, 9, 30)) == "2026-12-01"
    assert session_key(datetime(2026, 12, 2, 16, 0)) == "2026-12-02"
    assert session_key(datetime(2026, 12, 5, 10, 0)) == "2026-12-04"
    durable = {
        "net": {str(year): 100 + year for year in range(2018, 2026)},
        "roe": {str(year): 16 for year in range(2018, 2026)},
    }
    assert len(durable_record(durable)) == 8
    broken = {
        "net": {str(year): 100 + year for year in range(2018, 2026)},
        "roe": {str(year): 16 for year in range(2018, 2026)},
    }
    broken["net"]["2024"] = -1
    assert len(durable_record(broken)) == 1

    cheap = _value_company(code="300001", pe=35.0, median_profit=35.0)
    fair = _value_company(code="300002", pe=50.0, median_profit=50.0, years=7, floor=12.0)
    paid = _value_company(code="300003", pe=80.0, median_profit=20.0)
    expensive = _value_company(code="300004", pe=51.0, median_profit=80.0)
    base = _value_company(code="300005", rev_y=20.0, profit_y=300.0, pe=8.0, median_profit=15.0)
    cycle = _value_company(code="600547", industry="贵金属", pe=10.0, median_profit=30.0)
    bank = _value_company(code="600901", name="江苏金租", industry="多元金融", pb=1.2, pe=8.0, median_profit=12.0)
    short = _value_company(code="688001", span_days=400, pe_hist=tuple(float(i) for i in range(1, 50)))
    missing = _value_company(code="300009", pe=None, pe_hist=())
    tagged = _value_company(code="600001", name="*ST测试", pe=10.0, median_profit=30.0)

    assert classify_company(cheap).klass == "偏低" and classify_company(cheap).buy
    assert classify_company(fair).klass == "合理" and classify_company(fair).buy
    assert classify_company(paid).klass == "偏高" and not classify_company(paid).buy
    assert classify_company(expensive).klass == "偏高"
    assert classify_company(base).klass == "基数"
    assert classify_company(cycle).klass == "周期"
    assert classify_company(_value_company(industry="航海装备Ⅱ", pe=17.0, median_profit=30.0)).klass == "周期"
    assert classify_company(_value_company(rev_y=51.0, profit_y=154.9, pe=12.0, median_profit=20.0)).klass == "基数"
    assert classify_company(bank).klass == "偏低" and classify_company(bank).buy
    assert classify_company(short).klass == "样本短"
    assert classify_company(missing).klass == "无估值"
    assert classify_company(tagged).klass == "ST"
    slow = _value_company(profit_y=2.0, rev_y=3.0, pe=20.0)
    assert classify_company(slow, 1.8).klass == "偏低"
    assert classify_company(_value_company(pe=30.0), 1.8).klass == "合理"
    assert not classify_company(_value_company(pe=40.0), 1.8).buy
    assert classify_company(_value_company(roe_median=10.0, floor=9.0)).klass == "质量"
    assert classify_company(_value_company(debt=75.0, debt_median=70.0)).klass == "质量"
    assert classify_company(_value_company(cash_cover=0.4)).klass == "质量"
    assert classify_company(_value_company(profit_up=False)).klass == "质量"
    assert classify_company(_value_company(industry="银行Ⅱ", pb=0.8, roe_median=11.0, floor=9.0, debt=92.0)).klass == "偏低"
    assert classify_company(_value_company(industry="银行Ⅱ", pb=1.8, roe_median=11.0, floor=9.0)).klass == "合理"
    assert classify_company(_value_company(industry="银行Ⅱ", pb=2.4, roe_median=11.0, floor=9.0)).klass == "偏高"
    assert classify_company(_value_company(industry="银行Ⅱ", pb=0.6, roe_median=9.0, floor=7.0)).klass == "质量"

    ranked = select_buys(
        [(company, classify_company(company)) for company in (fair, cheap, paid, bank)],
    )
    assert [company.code for company, _verdict in ranked] == ["600901", "300001", "300002"]

    body = render_report(
        "2026-12-02",
        "2026-12-01",
        "2025",
        1.57,
        "2026-12-01",
        4,
        [(company, classify_company(company)) for company in (fair, cheap, paid, cycle)],
        growth_cached=True,
    )
    lines = body.splitlines()
    assert lines[0] == "STOCKAPP_VALUE v1"
    assert "price_asof: 2026-12-01" in lines
    assert "annual_through: 2025" in lines
    assert "universe: 4" in lines
    assert "eligible: 2" in lines
    assert "rows: 2" in lines
    assert "bond_10y: 1.57" in lines
    assert "class_count: 偏低=1,合理=1,偏高=1,质量=0,周期=1,基数=0,样本短=0,无估值=0,ST=0" in lines
    assert "fields: " + "|".join(FIELDS) in lines
    data = lines[lines.index("fields: " + "|".join(FIELDS)) + 1 : lines.index("END_STOCKAPP_VALUE")]
    assert data[0].startswith("1|300001|测试股份|消费电子|8|")
    assert data[1].startswith("2|300002|测试股份|消费电子|7|")
    assert all(len(line.split("|")) == len(FIELDS) for line in data)
    assert data[0].split("|")[12] == "偏低"
    window = lines[lines.index("STOCKAPP_VALUE v1") : lines.index("END_STOCKAPP_VALUE") + 1]
    assert all("仅供个人研究" not in line for line in window)
    assert lines[-1].startswith("仅供个人研究")
    assert mail_subject(body) == "每日推荐"
    page = html_document([("每日推荐", body)])
    assert "max-width:1080px" in page
    assert "300001|测试股份|" in page
