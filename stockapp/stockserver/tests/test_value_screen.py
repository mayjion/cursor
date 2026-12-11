"""价值五关：用固定年报，不访问网络。"""
from __future__ import annotations

from app.value_screen.gates import (
    BUCKET_CONFIRM,
    BUCKET_MISSING,
    BUCKET_PRICE,
    BUCKET_TRACK,
    BUCKET_VETO,
    evaluate,
)
from app.value_screen.version import match_template


def _year(index: int, **overrides: object) -> dict:
    row = {
        "revenue": 1e9 * (1 + index * 0.05),
        "deduct_np": 2e8,
        "parent_np": 2e8,
        "roe": 20.0,
        "gross_margin": 45.0,
        "net_margin": 20.0,
        "ocf": 2e8,
        "parent_equity": 1e9 + index * 2e8,
        "total_assets": 1.5e9 + index * 2e8,
        "cash": 1e8,
        "goodwill": 0.0,
        "receivables": 5e7 * (1 + index * 0.05),
        "interest_debt": 0.0,
        "interest_expense": 0.0,
        "total_profit": 2.5e8,
        "depreciation": 2e7,
        "capex": 1e7,
        "dividend": 5e7,
        "shares": 1e8,
        "bps": 10.0 + index * 2,
        "sale_ratio": 5.0,
        "opinion": "标准无保留意见",
    }
    row.update(overrides)
    return row


def _stock(**overrides: object) -> dict:
    years = {str(2018 + index): _year(index) for index in range(7)}
    stock = {
        "code": "600519",
        "name": "贵州茅台",
        "industry": "白酒",
        "list_date": "2001-08-27",
        "years": years,
    }
    stock.update(overrides)
    return stock


def _quote(**overrides: object) -> dict:
    quote = {"market_cap": 2e9, "pb": 0.8, "industry": "白酒"}
    quote.update(overrides)
    return quote


def test_industry_map_keeps_port_ahead_of_shipping() -> None:
    assert match_template("白酒Ⅱ") == "品牌消费"
    assert match_template("港口") == "特许重资产"
    assert match_template("航运") == "周期制造"
    assert match_template("证券Ⅱ") is None
    assert match_template("汽车零部件") == "品牌消费"
    assert match_template("半导体") == "高变化"
    assert match_template("通用设备") == "周期制造"
    assert match_template("环境治理") == "特许重资产"
    assert match_template("多元金融") is None
    assert match_template("综合Ⅱ") is None


def test_price_passes_when_owner_earnings_clear_the_bond() -> None:
    row = evaluate(_stock(), _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert row["bucket"] == BUCKET_PRICE
    assert row["gates"]["capital"]["status"] == "通过"
    assert row["gates"]["price"]["numbers"]["yield_pct"] >= 8


def test_empty_circle_stops_at_confirm() -> None:
    row = evaluate(_stock(), _quote(), 2.0, "2026-12-10", "2026-12-10", set())
    assert row["bucket"] == BUCKET_CONFIRM
    assert row["gates"]["veto"]["status"] == "通过"


def test_st_and_goodwill_are_vetoes() -> None:
    st = evaluate(_stock(name="*ST茅台"), _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert st["bucket"] == BUCKET_VETO
    rich = _stock()
    rich["years"]["2024"]["goodwill"] = rich["years"]["2024"]["parent_equity"] * 0.5
    goodwill = evaluate(rich, _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert goodwill["bucket"] == BUCKET_VETO


def test_missing_audit_is_not_a_pass() -> None:
    stock = _stock()
    stock["years"]["2024"]["opinion"] = None
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert row["bucket"] == BUCKET_MISSING


def test_underspent_capex_does_not_inflate_the_yield() -> None:
    row = evaluate(_stock(), _quote(market_cap=2.55e9), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    price = row["gates"]["price"]
    assert price["status"] == "不通过"
    assert price["numbers"]["maintenance_floor"] is True
    assert price["numbers"]["yield_pct"] < 8


def test_small_leverage_wiggle_does_not_void_roe() -> None:
    stock = _stock()
    for index, row in enumerate(stock["years"].values()):
        row["roe"] = 14.0
        row["parent_equity"] = 1e9
        row["total_assets"] = 1e9 * (1.20 + index * 0.01)
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert row["bucket"] == "质量未过"
    assert "ROE" in row["gates"]["quality"]["detail"]


def test_latest_year_yield_must_clear_the_hurdle() -> None:
    stock = _stock()
    stock["years"]["2024"]["capex"] = 1.5e8
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    price = row["gates"]["price"]
    assert row["bucket"] == BUCKET_TRACK
    assert price["status"] == "不通过"
    assert price["numbers"]["yield_pct"] >= 8
    assert price["numbers"]["latest_yield_pct"] < 8


def test_interim_profit_drop_blocks_a_price_pass() -> None:
    interim = {
        "2026-09-30": {"revenue": 100.0, "deduct_np": 50.0},
        "2025-09-30": {"revenue": 100.0, "deduct_np": 100.0},
        "2024-09-30": {"revenue": 100.0, "deduct_np": 100.0},
    }
    row = evaluate(_stock(), _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"}, interim)
    assert row["bucket"] == BUCKET_TRACK
    assert row["gates"]["price"]["status"] == "不通过"
    assert row["gates"]["price"]["numbers"]["interim_change_pct"] <= -30


def test_missing_interim_cannot_pass_on_last_year() -> None:
    row = evaluate(_stock(), _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"}, {})
    assert row["gates"]["price"]["status"] == "数据不足"
    assert row["bucket"] == BUCKET_MISSING


def test_consecutive_interim_revenue_decline_fails_business() -> None:
    interim = {
        "2026-09-30": {"revenue": 80.0, "deduct_np": 20.0},
        "2025-09-30": {"revenue": 90.0, "deduct_np": 20.0},
        "2024-09-30": {"revenue": 100.0, "deduct_np": 20.0},
    }
    row = evaluate(_stock(), _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"}, interim)
    assert row["gates"]["business"]["status"] == "不通过"
    assert row["bucket"] == "质量未过"


def test_cheap_earnings_still_track_when_below_hurdle() -> None:
    row = evaluate(_stock(), _quote(market_cap=2e10), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert row["bucket"] == BUCKET_TRACK
    assert row["gates"]["price"]["status"] == "不通过"


def test_cyclical_does_not_get_a_price_pass() -> None:
    stock = _stock(industry="普钢")
    for index, row in enumerate(stock["years"].values()):
        row["ebitda"] = 3e8
        row["deduct_np"] = 1e8 + index
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"周期制造"})
    assert row["bucket"] == BUCKET_TRACK
    assert row["gates"]["price"]["status"] == "不通过"


def test_known_failure_beats_missing_audit() -> None:
    stock = _stock()
    stock["years"]["2024"]["opinion"] = None
    for row in stock["years"].values():
        row["roe"] = 1.0
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"品牌消费"})
    assert row["gates"]["veto"]["status"] == "数据不足"
    assert row["bucket"] == "质量未过"


def test_cyclical_negative_center_fails_without_ebitda() -> None:
    stock = _stock(industry="普钢")
    for year, row in stock["years"].items():
        row["deduct_np"] = -1e8 if int(year) <= 2021 else 1e6
    row = evaluate(stock, _quote(), 2.0, "2026-12-10", "2026-12-10", {"周期制造"})
    assert row["gates"]["veto"]["status"] == "通过"
    assert row["gates"]["quality"]["status"] == "不通过"
    assert row["bucket"] == "质量未过"


def test_push_keeps_price_passes_and_caps_at_twenty() -> None:
    from app.value_screen.pipeline import select_push

    rows = []
    rows.append({"code": "000001", "bucket": "价格也过", "gates": {"price": {"numbers": {"yield_pct": 7.6}}}})
    for index in range(25):
        rows.append(
            {
                "code": f"{index + 2:06d}",
                "bucket": "值得跟踪",
                "gates": {"price": {"numbers": {"yield_pct": 20 - index * 0.1, "center_yield": 50}}},
            }
        )
    rows.append(
        {
            "code": "600000",
            "bucket": "值得跟踪",
            "gates": {"price": {"numbers": {"center_yield": 30}}},
        }
    )
    picked = select_push(rows)
    assert len(picked) == 20
    assert picked[0]["code"] == "000001"
    assert picked[1]["code"] == "000002"
    assert all(row["code"] != "600000" for row in picked)
