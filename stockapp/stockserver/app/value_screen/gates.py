"""五关计算。只吃已经落在本地的年报和行情，不访问网络。"""
from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from app.value_screen.version import (
    BANK_CET1,
    BANK_NPL_JUMP,
    BANK_PB,
    BANK_PROVISION,
    BANK_ROE_FLOOR,
    BANK_ROE_MEDIAN,
    BOND_MAX_AGE_DAYS,
    CAPEX_DA,
    CASH_COVER,
    CASH_COVER_YEARS,
    CYCLICAL_DEBT_EBITDA,
    GOODWILL_RATIO,
    INTEREST_COVER,
    LEVERAGE_STEP,
    LOSS_YEARS,
    MARGIN_DROP,
    MIN_LISTED_YEARS,
    PREMIUM_MID,
    RECEIVABLE_GAP,
    INTERIM_PROFIT_DROP,
    REVENUE_SPIKE,
    ROE_MEDIAN,
    ROIC_FLOOR,
    ROIC_MEDIAN,
    TAX,
    UTILITY_PAYOUT,
    UTILITY_ROE_FLOOR,
    UTILITY_ROE_MEDIAN,
    match_template,
)

PASS = "通过"
FAIL = "不通过"
MISSING = "数据不足"
SKIP = "未计算"

BUCKET_VETO = "硬伤排除"
BUCKET_MISSING = "待观察"
BUCKET_CONFIRM = "待确认"
BUCKET_TRACK = "值得跟踪"
BUCKET_PRICE = "价格也过"
BUCKET_QUALITY = "质量未过"
BUCKET_MANUAL = "不自动评分"


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    return float(statistics.median(values))


def _gate(status: str, detail: str, **numbers: Any) -> dict[str, Any]:
    clean = {key: value for key, value in numbers.items() if value is not None}
    return {"status": status, "detail": detail, "numbers": clean}


def _years(stock: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    raw = stock.get("years") or {}
    out: list[tuple[int, dict[str, Any]]] = []
    for key, row in raw.items():
        try:
            year = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(row, dict):
            out.append((year, row))
    out.sort(key=lambda item: item[0])
    return out


def _window(rows: list[tuple[int, dict[str, Any]]], count: int) -> list[tuple[int, dict[str, Any]]]:
    if len(rows) < count:
        return []
    return rows[-count:]


def _series(rows: list[tuple[int, dict[str, Any]]], key: str) -> list[float] | None:
    values: list[float] = []
    for _year, row in rows:
        number = _num(row.get(key))
        if number is None:
            return None
        values.append(number)
    return values


def _bad_opinion(text: Any) -> str | None:
    """返回 missing / fail / None（通过）。"""
    if text is None or str(text).strip() == "":
        return "missing"
    opinion = str(text).strip()
    if "无法表示" in opinion or "否定意见" in opinion or "强调" in opinion:
        return "fail"
    if "标准无保留" in opinion:
        return None
    if "保留意见" in opinion:
        return "fail"
    return "fail"


def _complete_years(list_date: str, latest_year: int) -> int | None:
    if not list_date or len(list_date) < 10:
        return None
    try:
        year = int(list_date[:4])
        month_day = list_date[5:10]
    except ValueError:
        return None
    start = year if month_day == "01-01" else year + 1
    return latest_year - start + 1


def _yoy(new: float, old: float) -> float | None:
    if old == 0:
        return None
    return new / old - 1.0


def _roic(row: dict[str, Any], prev: dict[str, Any]) -> float | None:
    equity = _num(row.get("parent_equity"))
    prev_equity = _num(prev.get("parent_equity"))
    debt = _num(row.get("interest_debt"))
    prev_debt = _num(prev.get("interest_debt"))
    cash = _num(row.get("cash"))
    prev_cash = _num(prev.get("cash"))
    revenue = _num(row.get("revenue"))
    prev_revenue = _num(prev.get("revenue"))
    deduct = _num(row.get("deduct_np"))
    interest = _num(row.get("interest_expense"))
    if interest is None and debt == 0:
        interest = 0.0
    if None in (equity, prev_equity, debt, prev_debt, cash, prev_cash, revenue, prev_revenue, deduct, interest):
        return None

    def invested(eq: float, db: float, cs: float, rev: float) -> float:
        return db + eq - max(0.0, cs - rev * 0.05)

    end = invested(equity, debt, cash, revenue)  # type: ignore[arg-type]
    begin = invested(prev_equity, prev_debt, prev_cash, prev_revenue)  # type: ignore[arg-type]
    if end <= 0 or begin <= 0:
        return None
    nopat = deduct + interest * (1.0 - TAX)  # type: ignore[operator]
    return nopat / ((begin + end) / 2.0)


def _multiplier(row: dict[str, Any], prev: dict[str, Any]) -> float | None:
    assets = _num(row.get("total_assets"))
    prev_assets = _num(prev.get("total_assets"))
    equity = _num(row.get("parent_equity"))
    prev_equity = _num(prev.get("parent_equity"))
    if None in (assets, prev_assets, equity, prev_equity):
        return None
    avg_equity = (equity + prev_equity) / 2.0  # type: ignore[operator]
    if avg_equity <= 0:
        return None
    return ((assets + prev_assets) / 2.0) / avg_equity  # type: ignore[operator]


def _owner_earnings(row: dict[str, Any]) -> tuple[float | None, bool]:
    """业主盈余。资本开支低于折旧时，按折旧扣减，少花的钱不算自由现金。"""
    deduct = _num(row.get("deduct_np"))
    da = _num(row.get("depreciation"))
    capex = _num(row.get("capex"))
    if None in (deduct, da, capex):
        return None, False
    floored = capex < da  # type: ignore[operator]
    maintenance = da if floored else capex
    return deduct + da - maintenance, floored  # type: ignore[operator]


def gate_veto(stock: dict[str, Any], rows: list[tuple[int, dict[str, Any]]]) -> dict[str, Any]:
    name = str(stock.get("name") or "")
    if "ST" in name.upper():
        return _gate(FAIL, "名称含 ST")
    if len(rows) < MIN_LISTED_YEARS:
        return _gate(MISSING, "完整年报不足 5 份")
    latest_year, latest = rows[-1]
    listed = _complete_years(str(stock.get("list_date") or ""), latest_year)
    if listed is not None and listed < MIN_LISTED_YEARS:
        return _gate(FAIL, f"上市不满 {MIN_LISTED_YEARS} 个完整会计年度", listed_years=listed)
    opinion = _bad_opinion(latest.get("opinion"))
    if opinion == "missing":
        return _gate(MISSING, "最新年报没有审计意见")
    if opinion == "fail":
        return _gate(FAIL, f"审计意见非标：{latest.get('opinion')}")

    last5 = _window(rows, 5)
    deducts = _series(last5, "deduct_np")
    if deducts is None:
        return _gate(MISSING, "近 5 年扣非净利润不齐")
    losses = sum(1 for item in deducts if item < 0)
    if losses >= LOSS_YEARS:
        return _gate(FAIL, f"近 5 年扣非净利润 {losses} 年为负", loss_years=losses)

    equity = _num(latest.get("parent_equity"))
    if equity is None:
        return _gate(MISSING, "缺归属母公司股东权益")
    if equity <= 0:
        return _gate(FAIL, "净资产不为正")
    goodwill = _num(latest.get("goodwill"))
    if goodwill is None:
        return _gate(MISSING, "缺商誉")
    ratio = goodwill / equity
    if ratio > GOODWILL_RATIO:
        return _gate(FAIL, "商誉占净资产超过 40%", goodwill_ratio=round(ratio, 4))

    if len(rows) < 4:
        return _gate(MISSING, "应收与营收同比缺年份")
    recv_fail = 0
    for index in (len(rows) - 1, len(rows) - 2):
        year_row = rows[index][1]
        prev_row = rows[index - 1][1]
        revenue = _num(year_row.get("revenue"))
        prev_revenue = _num(prev_row.get("revenue"))
        recv = _num(year_row.get("receivables"))
        prev_recv = _num(prev_row.get("receivables"))
        if None in (revenue, prev_revenue, recv, prev_recv):
            return _gate(MISSING, "应收或营收缺数，无法判断增速")
        rev_yoy = _yoy(revenue, prev_revenue)  # type: ignore[arg-type]
        recv_yoy = _yoy(recv, prev_recv)  # type: ignore[arg-type]
        if rev_yoy is None or recv_yoy is None:
            return _gate(MISSING, "营收或应收基数为 0")
        if recv_yoy - rev_yoy >= RECEIVABLE_GAP:
            recv_fail += 1
    if recv_fail == 2:
        return _gate(FAIL, "应收增速连续两年比营收快 10 个百分点以上")
    return _gate(PASS, "一票否决未命中", goodwill_ratio=round(ratio, 4))


def expected_interim(asof: str) -> str:
    """筛选日应当已经披露的最新一期累计报告。"""
    day = date.fromisoformat(asof[:10])
    if (day.month, day.day) >= (10, 31):
        return f"{day.year}-09-30"
    if (day.month, day.day) >= (8, 31):
        return f"{day.year}-06-30"
    if (day.month, day.day) >= (4, 30):
        return f"{day.year}-03-31"
    return f"{day.year - 1}-09-30"


def _shift_period(period: str, years: int) -> str:
    return f"{int(period[:4]) - years}{period[4:]}"


def _interim_row(interim: dict[str, Any] | None, period: str) -> dict[str, Any]:
    if not interim:
        return {}
    row = interim.get(period)
    return row if isinstance(row, dict) else {}


def _consecutive_revenue_drop(interim: dict[str, Any], asof: str) -> dict[str, Any] | None:
    period = expected_interim(asof)
    latest = _num(_interim_row(interim, period).get("revenue"))
    prev = _num(_interim_row(interim, _shift_period(period, 1)).get("revenue"))
    older = _num(_interim_row(interim, _shift_period(period, 2)).get("revenue"))
    if None in (latest, prev, older) or prev <= 0 or older <= 0:  # type: ignore[operator]
        return None
    if latest < prev and prev < older:  # type: ignore[operator]
        return _gate(
            FAIL,
            f"{period} 累计营收已连续两期同比下滑",
            interim_period=period,
            interim_revenue=latest,
        )
    return None


def gate_business(
    rows: list[tuple[int, dict[str, Any]]],
    interim: dict[str, Any] | None = None,
    asof: str = "",
) -> dict[str, Any]:
    last5 = _window(rows, 5)
    if len(last5) < 5:
        return _gate(MISSING, "生意稳定性需要 5 年年报")
    revenues = _series(last5, "revenue")
    if revenues is None:
        return _gate(MISSING, "5 年营收不齐")
    if revenues[-1] > max(revenues[:-1]) * REVENUE_SPIKE:
        return _gate(FAIL, "最近一年营收高于其余四年最大值的 1.5 倍")

    def stable(key: str) -> str | None:
        values = _series(last5, key)
        if values is None:
            return "missing"
        recent = _median(values[-2:])
        prior = _median(values[:3])
        if recent is None or prior is None:
            return "missing"
        if prior - recent > MARGIN_DROP:
            return "drop"
        return "ok"

    gross = stable("gross_margin")
    net = stable("net_margin")
    if gross == "missing" and net == "missing":
        return _gate(MISSING, "毛利率和净利率都不齐")
    if gross == "drop" and net == "drop":
        return _gate(FAIL, "毛利率和净利率的近 2 年中枢都比再前 3 年低超过 5 个百分点")
    if gross == "drop" and net == "missing":
        return _gate(FAIL, "毛利率中枢明显下滑，且没有净利率可对照")
    if net == "drop" and gross == "missing":
        return _gate(FAIL, "净利率中枢明显下滑，且没有毛利率可对照")
    if interim is not None and asof:
        dropped = _consecutive_revenue_drop(interim, asof)
        if dropped is not None:
            return dropped
    return _gate(PASS, "利润率中枢没有两边同时下滑，收入也不是单年冲出来的")


def _moat(rows: list[tuple[int, dict[str, Any]]]) -> list[str]:
    last5 = _window(rows, 5)
    tags: list[str] = []
    margins = _series(last5, "gross_margin") if len(last5) == 5 else None
    if margins and min(margins) >= 30 and max(margins) - min(margins) <= 8:
        tags.append("品牌")
    sales = _series(last5, "sale_ratio") if len(last5) == 5 else None
    if margins and sales and _median(margins) is not None and _median(sales) is not None:
        if _median(margins) >= 15 and _median(sales) <= 8:  # type: ignore[operator]
            tags.append("成本")
    revenues = _series(last5, "revenue") if len(last5) == 5 else None
    if revenues and revenues[-1] >= 1e10 and min(revenues) >= (_median(revenues) or 0) * 0.7:
        tags.append("规模")
    return tags


def _roe_median_floor(rows: list[tuple[int, dict[str, Any]]], count: int, median_line: float, floor_line: float) -> dict[str, Any] | None:
    last = _window(rows, count)
    roes = _series(last, "roe")
    if roes is None:
        return _gate(MISSING, f"近 {count} 年 ROE 不齐")
    med = _median(roes)
    floor = min(roes)
    if med is None or med < median_line or floor < floor_line:
        return _gate(FAIL, f"ROE 中位数 {med}，最低 {floor}", roe_median=med, roe_floor=floor)
    return None


def _cash_quality(rows: list[tuple[int, dict[str, Any]]], count: int, need: int) -> dict[str, Any] | None:
    last = _window(rows, count)
    if len(last) < count:
        return _gate(MISSING, "现金流含金量年份不足")
    hits = 0
    for _year, row in last:
        ocf = _num(row.get("ocf"))
        deduct = _num(row.get("deduct_np"))
        if ocf is None or deduct is None:
            return _gate(MISSING, "经营现金流或扣非净利润缺年")
        if deduct > 0 and ocf / deduct >= CASH_COVER:
            hits += 1
    if hits < need:
        return _gate(FAIL, f"现金流盖住扣非利润的年份只有 {hits}", cash_years=hits)
    return None


def _solvency(rows: list[tuple[int, dict[str, Any]]]) -> dict[str, Any] | None:
    last = _window(rows, 5)
    if len(last) < 5:
        return _gate(MISSING, "偿债需要 5 年")
    for index, (_year, row) in enumerate(last):
        if index == 0:
            continue
        prev = last[index - 1][1]
        debt = _num(row.get("interest_debt"))
        prev_debt = _num(prev.get("interest_debt"))
        interest = _num(row.get("interest_expense"))
        profit = _num(row.get("total_profit"))
        if None in (debt, prev_debt):
            return _gate(MISSING, "有息负债缺年")
        if debt == 0 and (interest is None or interest == 0):
            continue
        if interest is None or interest <= 0 or profit is None:
            if debt > prev_debt:  # type: ignore[operator]
                return _gate(MISSING, "有息负债上升但利息费用无法计算保障倍数")
            continue
        cover = (profit + interest) / interest
        if cover < INTEREST_COVER and debt > prev_debt:  # type: ignore[operator]
            return _gate(FAIL, "利息保障低于 2 且有息负债上升", interest_cover=round(cover, 2))
    return None


def _leverage_rising(rows: list[tuple[int, dict[str, Any]]]) -> bool | None:
    last = _window(rows, 6)
    if len(last) < 6:
        return None
    multipliers: list[float] = []
    for index in range(1, len(last)):
        value = _multiplier(last[index][1], last[index - 1][1])
        if value is None:
            return None
        multipliers.append(value)
    if multipliers[-1] - multipliers[0] > LEVERAGE_STEP:
        return True
    for i in range(2, len(multipliers)):
        span = multipliers[i] - multipliers[i - 2]
        if multipliers[i] > multipliers[i - 1] > multipliers[i - 2] and span > LEVERAGE_STEP:
            return True
    return False


def gate_quality(template: str | None, rows: list[tuple[int, dict[str, Any]]]) -> dict[str, Any]:
    if template in {None, "高变化", "保险"}:
        if template == "保险":
            return _gate(MISSING, "数据源没有内含价值，保险模板为数据不足")
        if template == "高变化":
            return _gate(FAIL, "高变化模板不自动评分")
        return _gate(MISSING, "行业未映射")
    if template == "银行":
        failed = _roe_median_floor(rows, 5, BANK_ROE_MEDIAN, BANK_ROE_FLOOR)
        if failed:
            return failed
        last = _window(rows, 2)
        npls = _series(last, "npl")
        if npls is None:
            return _gate(MISSING, "缺不良率")
        if npls[-1] - npls[0] >= BANK_NPL_JUMP:
            return _gate(FAIL, "不良率跳升", npl=npls[-1], prev_npl=npls[0])
        if npls[-1] > npls[0]:
            return _gate(FAIL, "不良率上升", npl=npls[-1], prev_npl=npls[0])
        cover = _num(last[-1][1].get("provision_cover"))
        cet1 = _num(last[-1][1].get("cet1"))
        if cover is None or cet1 is None:
            return _gate(MISSING, "缺拨备覆盖率或核心一级资本充足率")
        if cover < BANK_PROVISION or cet1 < BANK_CET1:
            return _gate(FAIL, "拨备覆盖或资本充足率不够", provision_cover=cover, cet1=cet1)
        return _gate(PASS, "银行质量线通过", npl=npls[-1], provision_cover=cover, cet1=cet1)
    if template == "地产链":
        last = _window(rows, 2)
        if len(last) < 2:
            return _gate(MISSING, "地产链需要连续两年")
        cur, prev = last[-1][1], last[-2][1]
        cash_ratio = _num(cur.get("cash_short_debt"))
        prev_ratio = _num(prev.get("cash_short_debt"))
        contract = _num(cur.get("contract_liab"))
        prev_contract = _num(prev.get("contract_liab"))
        net_debt = _num(cur.get("net_debt_ratio"))
        prev_net = _num(prev.get("net_debt_ratio"))
        if None in (cash_ratio, prev_ratio, contract, prev_contract, net_debt, prev_net):
            return _gate(MISSING, "缺现金短债比、合同负债或净负债率")
        if cash_ratio < 1 and cash_ratio < prev_ratio:  # type: ignore[operator]
            return _gate(FAIL, "现金短债比低于 1 且继续下降")
        if contract < prev_contract and net_debt > prev_net:  # type: ignore[operator]
            return _gate(FAIL, "合同负债下降同时净负债率上升")
        return _gate(PASS, "地产链排雷未命中")
    if template == "周期制造":
        last = _window(rows, 7)
        if len(last) < 7:
            return _gate(MISSING, "周期制造需要 7 个完整会计年度")
        deducts = _series(last, "deduct_np")
        if deducts is None:
            return _gate(MISSING, "7 年扣非净利润或 EBITDA 不齐")
        center = _median(deducts)
        if center is None or center <= 0:
            return _gate(FAIL, "7 年扣非净利润中位数不为正", center_profit=center)
        ebitdas = _series(last, "ebitda")
        ocf = _series(last, "ocf")
        if ebitdas is None or ocf is None:
            if ocf is not None and sum(deducts) > 0 and sum(ocf) / sum(deducts) < CASH_COVER:
                return _gate(FAIL, "7 年经营现金流合计盖不住扣非净利润的 80%")
            if ebitdas is None:
                return _gate(MISSING, "7 年扣非净利润或 EBITDA 不齐")
            return _gate(MISSING, "周期股现金流含金量无法计算")
        debt = _num(last[-1][1].get("interest_debt"))
        ebitda_med = _median(ebitdas)
        if debt is None or ebitda_med is None or ebitda_med <= 0:
            return _gate(MISSING, "有息负债或 EBITDA 中位数无法计算")
        if debt / ebitda_med > CYCLICAL_DEBT_EBITDA:
            return _gate(FAIL, "有息负债超过 7 年 EBITDA 中位数的 4 倍", debt_to_ebitda=round(debt / ebitda_med, 2))
        if sum(deducts) <= 0:
            return _gate(MISSING, "周期股现金流含金量无法计算")
        if sum(ocf) / sum(deducts) < CASH_COVER:
            return _gate(FAIL, "7 年经营现金流合计盖不住扣非净利润的 80%")
        return _gate(PASS, "周期制造用 7 年中枢，不用近 5 年高 ROE", center_profit=center)
    if template == "特许重资产":
        failed = _roe_median_floor(rows, 5, UTILITY_ROE_MEDIAN, UTILITY_ROE_FLOOR)
        if failed:
            return failed
        last = _window(rows, 5)
        dividends = _series(last, "dividend")
        profits = _series(last, "parent_np")
        if dividends is None or profits is None:
            return _gate(MISSING, "特许重资产需要 5 年分红和利润")
        if any(item <= 0 for item in dividends):
            return _gate(FAIL, "未连续 5 年现金分红")
        total_profit = sum(profits)
        if total_profit <= 0 or sum(dividends) / total_profit >= UTILITY_PAYOUT:
            return _gate(FAIL, "5 年分红支付率不低于 80% 或利润不为正")
        cash = _cash_quality(rows, 5, CASH_COVER_YEARS)
        if cash:
            return cash
        debt = _solvency(rows)
        if debt:
            return debt
        return _gate(PASS, "特许重资产 ROE 中枢可接受，且连续分红")

    # 品牌消费、医药消费
    last6 = _window(rows, 6)
    if len(last6) < 6:
        return _gate(MISSING, "ROIC 需要 6 年以便计算 5 个平均投入资本")
    roics: list[float] = []
    for index in range(1, len(last6)):
        value = _roic(last6[index][1], last6[index - 1][1])
        if value is None:
            return _gate(MISSING, "ROIC 缺投入资本或扣非净利润")
        roics.append(value * 100.0)
    med = _median(roics)
    floor = min(roics)
    if med is None or med < ROIC_MEDIAN or floor < ROIC_FLOOR:
        return _gate(FAIL, f"ROIC 中位数 {med:.1f}%，最低 {floor:.1f}%", roic_median=round(med or 0, 2), roic_floor=round(floor, 2))
    rising = _leverage_rising(rows)
    if rising is None:
        return _gate(MISSING, "权益乘数无法计算")
    if not rising:
        roes = _series(_window(rows, 5), "roe")
        if roes is None:
            return _gate(MISSING, "近 5 年 ROE 不齐")
        med_roe = _median(roes)
        if med_roe is None or med_roe < ROE_MEDIAN:
            return _gate(FAIL, f"ROE 中位数 {med_roe}", roe_median=med_roe)
    cash = _cash_quality(rows, 5, CASH_COVER_YEARS)
    if cash:
        return cash
    debt = _solvency(rows)
    if debt:
        return debt
    if template == "医药消费":
        ratios = _series(_window(rows, 5), "rd_ratio")
        if ratios is None:
            return _gate(MISSING, "医药消费缺研发费用率")
        if max(ratios) - min(ratios) > 3:
            return _gate(FAIL, "研发费用率 5 年波动超过 3 个百分点")
        caps = _series(_window(rows, 5), "rd_cap_ratio")
        if caps is None:
            return _gate(MISSING, "医药消费缺研发资本化比例")
        if caps[-1] - _median(caps[:-1]) >= 15:  # type: ignore[operator]
            return _gate(FAIL, "研发资本化比例突然抬高")
    detail = "工商类 ROIC、现金流和偿债通过"
    if rising:
        detail = "权益乘数趋势抬升，ROE 作废，只认 ROIC。" + detail
    return _gate(PASS, detail, roic_median=round(med, 2), roic_floor=round(floor, 2))


def gate_capital(rows: list[tuple[int, dict[str, Any]]]) -> dict[str, Any]:
    if len(rows) < 6:
        return _gate(MISSING, "资本配置需要 5 年窗口和更早一年的每股净资产")
    window = rows[-5:]
    begin = rows[-6][1]
    end = window[-1][1]
    begin_bps = _num(begin.get("bps"))
    end_bps = _num(end.get("bps"))
    shares = _num(end.get("shares"))
    if None in (begin_bps, end_bps, shares) or shares <= 0:  # type: ignore[operator]
        return _gate(MISSING, "缺每股净资产或期末股本")
    profits = _series(window, "parent_np")
    dividends = _series(window, "dividend")
    ocfs = _series(window, "ocf")
    if profits is None or dividends is None or ocfs is None:
        return _gate(MISSING, "5 年利润、分红或经营现金流不齐")
    retained = sum(profit - dividend for profit, dividend in zip(profits, dividends))
    overpay = 0
    for profit, dividend, ocf in zip(profits, dividends, ocfs):
        if dividend > profit and ocf < dividend:
            overpay += 1
    if overpay >= 3:
        return _gate(FAIL, "至少 3 年分红超过利润且经营现金流盖不住")
    if retained <= 0:
        if sum(dividends) <= sum(ocfs):
            return _gate(PASS, "利润已分掉，经营现金流覆盖分红", retained=retained)
        return _gate(FAIL, "留存收益不为正，且分红超过经营现金流")
    per_share = retained / shares  # type: ignore[operator]
    if per_share == 0:
        return _gate(MISSING, "每股留存为 0")
    score = (end_bps - begin_bps) / per_share  # type: ignore[operator]
    if score < 1:
        return _gate(FAIL, "账面价值增加没有盖过每股留存收益", book_retention=round(score, 3))
    return _gate(PASS, "留存收益转化为账面价值", book_retention=round(score, 3), retained=round(retained, 2))


def gate_price(
    template: str | None,
    rows: list[tuple[int, dict[str, Any]]],
    quote: dict[str, Any],
    bond: float | None,
    bond_date: str,
    asof: str,
) -> dict[str, Any]:
    if template in {"高变化", None}:
        return _gate(SKIP, "不自动定价")
    if template in {"周期制造", "地产链"}:
        extra: dict[str, Any] = {}
        if template == "周期制造":
            last = _window(rows, 7)
            deducts = _series(last, "deduct_np") if len(last) == 7 else None
            mcap = _num(quote.get("market_cap"))
            center = _median(deducts or [])
            if deducts and mcap and mcap > 0 and center is not None:
                extra["center_yield"] = round(center / mcap * 100, 2)
        return _gate(FAIL, "第一版不给价格通过", **extra)
    if bond is None or not bond_date:
        return _gate(MISSING, "没有十年期国债收益率")
    try:
        from datetime import date

        age = (date.fromisoformat(asof) - date.fromisoformat(bond_date[:10])).days
    except ValueError:
        return _gate(MISSING, "国债收益率日期无法解析")
    if age > BOND_MAX_AGE_DAYS:
        return _gate(MISSING, "国债收益率早于筛选日超过 7 天")
    if template == "银行":
        pb = _num(quote.get("pb"))
        last = _window(rows, 2)
        npls = _series(last, "npl") if len(last) == 2 else None
        if pb is None or npls is None:
            return _gate(MISSING, "银行价格关缺市净率或不良率")
        if npls[-1] > npls[0]:
            return _gate(FAIL, "不良在恶化，市净率不进入价格通过", pb=pb, npl=npls[-1])
        if pb < BANK_PB:
            return _gate(PASS, "ROE 已过质量线且市净率低于 1", pb=pb, npl=npls[-1])
        return _gate(FAIL, "市净率不低于 1", pb=pb)
    if template == "保险":
        return _gate(MISSING, "没有内含价值")

    mcap = _num(quote.get("market_cap"))
    if mcap is None or mcap <= 0:
        return _gate(MISSING, "缺筛选日总市值")
    last3 = _window(rows, 3)
    if len(last3) < 3:
        return _gate(MISSING, "业主盈余需要最近 3 年")
    owners = [_owner_earnings(row) for _year, row in last3]
    label = "业主盈余收益率"
    floored = any(flag for _amount, flag in owners)
    if any(amount is None for amount, _flag in owners):
        ocfs = _series(last3, "ocf")
        if ocfs is None:
            return _gate(MISSING, "资本开支和经营现金流都无法形成收益率")
        center = _median(ocfs)
        latest = ocfs[-1] if ocfs else None
        label = "现金流收益率（近似）"
        floored = False
    else:
        amounts = [amount for amount, _flag in owners if amount is not None]
        center = _median(amounts)
        latest = owners[-1][0]
    if center is None or latest is None:
        return _gate(MISSING, "收益率分子无法计算")
    yield_pct = center / mcap * 100.0
    latest_yield = latest / mcap * 100.0
    if template == "特许重资产":
        expanding = True
        for _year, row in last3:
            capex = _num(row.get("capex"))
            da = _num(row.get("depreciation"))
            if capex is None or da is None or da <= 0 or capex / da <= CAPEX_DA:
                expanding = False
                break
        if expanding:
            return _gate(
                FAIL,
                "近 3 年资本开支持续高于折旧摊销的 1.5 倍，第一版不给价格通过",
                yield_pct=round(yield_pct, 2),
                maintenance_floor=floored,
            )
    hurdle = bond + PREMIUM_MID
    extra = {"maintenance_floor": True} if floored else {}
    numbers = {
        "yield_pct": round(yield_pct, 2),
        "latest_yield_pct": round(latest_yield, 2),
        "hurdle": round(hurdle, 2),
        "label": label,
        **extra,
    }
    if yield_pct >= hurdle and latest_yield >= hurdle:
        return _gate(PASS, f"{label}的三年中位数和最新一年都高于国债加 6 个百分点", **numbers)
    if yield_pct >= hurdle:
        return _gate(FAIL, f"最新一年{label}未到国债加 6 个百分点", **numbers)
    return _gate(FAIL, f"{label}未到国债加 6 个百分点", **numbers)


def _guard_interim_price(gate: dict[str, Any], interim: dict[str, Any] | None, asof: str) -> dict[str, Any]:
    """年报价格通过之后，再用最新一期累计扣非利润挡住已经变坏的盈利。"""
    if interim is None or gate.get("status") != PASS:
        return gate
    period = expected_interim(asof)
    latest = _num(_interim_row(interim, period).get("deduct_np"))
    prior = _num(_interim_row(interim, _shift_period(period, 1)).get("deduct_np"))
    if latest is None or prior is None or prior == 0:
        return _gate(MISSING, f"缺少 {period} 累计扣非净利润，不能用上一年利润通过", interim_period=period)
    if prior > 0:
        change = latest / prior - 1.0
    else:
        change = -1.0 if latest < prior else 0.0
    if change <= -INTERIM_PROFIT_DROP:
        return _gate(
            FAIL,
            f"{period} 累计扣非净利润同比下降超过 30%",
            interim_period=period,
            interim_change_pct=round(change * 100, 1),
        )
    numbers = dict(gate.get("numbers") or {})
    numbers["interim_period"] = period
    numbers["interim_change_pct"] = round(change * 100, 1)
    return {**gate, "numbers": numbers}


def assign_bucket(template: str | None, circle: set[str], gates: dict[str, dict[str, Any]]) -> str:
    """现有数据已经否决的，不因为另一项缺数而改成待观察。"""
    veto = gates["veto"]["status"]
    if veto == FAIL:
        return BUCKET_VETO
    if template is None or template not in circle:
        return BUCKET_MISSING if veto == MISSING else BUCKET_CONFIRM
    if template == "高变化":
        return BUCKET_MISSING if veto == MISSING else BUCKET_MANUAL
    for key in ("business", "quality", "capital"):
        if gates[key]["status"] == FAIL:
            return BUCKET_QUALITY
    if veto == MISSING or any(gates[key]["status"] == MISSING for key in ("business", "quality", "capital")):
        return BUCKET_MISSING
    price = gates["price"]["status"]
    if price == PASS:
        return BUCKET_PRICE
    if price == MISSING:
        return BUCKET_MISSING
    return BUCKET_TRACK


def evaluate(
    stock: dict[str, Any],
    quote: dict[str, Any] | None,
    bond: float | None,
    bond_date: str,
    asof: str,
    circle: set[str],
    interim: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = _years(stock)
    industry = str(stock.get("industry") or (quote or {}).get("industry") or "")
    template = match_template(industry)
    gates = {
        "veto": gate_veto(stock, rows),
        "business": gate_business(rows, interim, asof),
        "quality": gate_quality(template, rows),
        "capital": gate_capital(rows),
        "price": _guard_interim_price(
            gate_price(template, rows, quote or {}, bond, bond_date, asof),
            interim,
            asof,
        ),
    }
    bucket = assign_bucket(template, circle, gates)
    return {
        "code": str(stock.get("code") or ""),
        "name": str(stock.get("name") or ""),
        "industry": industry,
        "template": template,
        "bucket": bucket,
        "moat": _moat(rows),
        "gates": gates,
    }
