from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.apattern.calendar_util import last_complete_month, quiet_until
from app.apattern.indicators import is_golden_cross, macd_frame, percentile
from app.apattern.messages import position_message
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
