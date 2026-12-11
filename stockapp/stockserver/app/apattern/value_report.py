"""估值排名。APP 只解析 STOCKAPP_VALUE 与 END_STOCKAPP_VALUE 之间的行。

先按巴菲特的生意标准筛：连续多年利润为正、净资产收益率高而稳、利润有现金流、负债保守。
再要求价格相对自身历史和十年期国债都留有安全边际。邮件里只放适合买入的前 20 名。
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from app.apattern import store
from app.apattern.config import ROOT
from app.apattern.rules import DISCLAIMER

log = logging.getLogger("apattern")

REPORT_VERSION = "v1"
BUY_LIMIT = 20
MIN_STREAK = 7
HISTORY_YEARS = 5
MIN_SPAN_DAYS = 365 * 3 - 30
MIN_POINTS = 100
MIN_CASH_POINTS = 5
MIN_DEBT_POINTS = 5
CHEAP_PCT = 35.0
FAIR_PCT = 50.0
CHEAP_SPREAD = 3.0
FAIR_SPREAD = 1.5
ROE_MEDIAN = 15.0
ROE_FLOOR = 12.0
FIN_ROE_MEDIAN = 10.0
FIN_ROE_FLOOR = 8.0
MAX_DEBT = 60.0
MIN_CASH_COVER = 0.8
FIN_CHEAP_PB = 1.5
FIN_FAIR_PB = 2.0
GROWTH_CACHE_DAYS = 6
CACHE_DIR = ROOT / "data" / "cache"
GROWTH_CACHE = CACHE_DIR / "value_growth.json"
SEED_GROWTH = "/tmp/annual_growth.json"

FIELDS = (
    "rank",
    "code",
    "name",
    "industry",
    "years",
    "floor",
    "pe",
    "pe_pct",
    "pb",
    "pb_pct",
    "peg",
    "spread",
    "klass",
    "rev_y",
    "profit_y",
    "note",
)
CLASSES = ("偏低", "合理", "偏高", "质量", "周期", "基数", "样本短", "无估值", "ST")
FINANCIAL = frozenset({"银行", "证券", "保险", "多元金融"})
CYCLICAL = frozenset(
    {
        "贵金属",
        "工业金属",
        "小金属",
        "能源金属",
        "煤炭开采",
        "焦炭加工",
        "油气开采",
        "油服工程",
        "航运港口",
        "船舶制造",
        "普钢",
        "特钢",
        "冶钢原料",
    }
)

_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
_VALUE_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_BOND_URL = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-currency/SddsIntrRateGovYldHis"


@dataclass(frozen=True)
class Company:
    code: str
    name: str
    industry: str
    years: int
    floor: float
    rev_y: float
    profit_y: float
    pe: float | None
    pb: float | None
    pe_hist: tuple[float, ...]
    pb_hist: tuple[float, ...]
    span_days: int
    median_profit: float | None
    roe_median: float | None = 18.0
    debt: float | None = 30.0
    debt_median: float | None = 30.0
    cash_cover: float | None = 1.1
    profit_up: bool = True


@dataclass(frozen=True)
class YearPoint:
    year: int
    roe: float
    net: float
    revenue_yoy: float | None
    profit_yoy: float | None
    eps: float | None
    ocf: float | None
    debt: float | None


@dataclass(frozen=True)
class Verdict:
    klass: str
    buy: bool
    pe_pct: float | None
    pb_pct: float | None
    peg: float | None
    note: str


def session_key(now: datetime) -> str:
    """最近一个已经收盘的交易日。当天 16:00 之前用上一个工作日。"""
    day = now.date()
    if day.weekday() < 5 and (now.hour, now.minute) >= (16, 0):
        return day.isoformat()
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def durable_record(item: dict[str, Any]) -> list[YearPoint]:
    """从最新年报往回数。当年利润为正且有净资产收益率才算。亏损或断档就停下。"""
    nets = item.get("net") or {}
    roes = item.get("roe") or {}
    years = {int(year) for year in nets} | {int(year) for year in roes}
    if not years:
        return []
    record: list[YearPoint] = []
    for year in range(max(years), min(years) - 1, -1):
        key = str(year)
        net = _float_or_none(nets.get(key))
        roe = _float_or_none(roes.get(key))
        if net is None or net <= 0 or roe is None:
            break
        record.append(
            YearPoint(
                year=year,
                roe=roe,
                net=net,
                revenue_yoy=_float_or_none((item.get("rev") or {}).get(key)),
                profit_yoy=_float_or_none((item.get("profit") or {}).get(key)),
                eps=_float_or_none((item.get("eps") or {}).get(key)),
                ocf=_float_or_none((item.get("ocf") or {}).get(key)),
                debt=_float_or_none((item.get("debt") or {}).get(key)),
            )
        )
    record.reverse()
    return record


def _is_financial(industry: str) -> bool:
    return any(name in industry for name in FINANCIAL)


def quality_gap(company: Company) -> str | None:
    """生意不够好就说明原因。金融股不拿资产负债率和经营现金流做门槛。"""
    financial = _is_financial(company.industry)
    median_bar = FIN_ROE_MEDIAN if financial else ROE_MEDIAN
    floor_bar = FIN_ROE_FLOOR if financial else ROE_FLOOR
    if company.years < MIN_STREAK:
        return f"连续盈利且有净资产收益率不足{MIN_STREAK}年"
    if company.roe_median is None or company.roe_median < median_bar:
        return f"净资产收益率中位数低于{median_bar:.0f}"
    if company.floor < floor_bar:
        return f"最弱一年净资产收益率低于{floor_bar:.0f}"
    if not company.profit_up:
        return "窗口末年利润没有高于起点"
    if financial:
        return None
    if company.cash_cover is None or company.cash_cover < MIN_CASH_COVER:
        return "经营现金流盖不住利润"
    if (
        company.debt is None
        or company.debt_median is None
        or company.debt > MAX_DEBT
        or company.debt_median > MAX_DEBT
    ):
        return "资产负债率高于60"
    return None


def trailing_percentile(values: tuple[float, ...], current: float | None) -> float | None:
    """当前值在自身历史里的位置。越低越便宜。"""
    if current is None or current <= 0 or not values:
        return None
    hit = sum(1 for value in values if value <= current)
    return hit / len(values) * 100


def classify_company(company: Company, bond_10y: float | None = None) -> Verdict:
    """先看生意质量，再看相对自身历史和国债的安全边际。金融股改看市净率。"""
    peg = _peg(company.pe, company.median_profit)
    pe_pct = trailing_percentile(company.pe_hist, company.pe)
    pb_pct = trailing_percentile(company.pb_hist, company.pb)
    if _is_st(company.name):
        return Verdict("ST", False, pe_pct, pb_pct, peg, "名称含ST，不进入买入名单")
    if _base_effect(company.rev_y, company.profit_y):
        return Verdict("基数", False, pe_pct, pb_pct, peg, "最新一年利润同比超过100，低市盈率可能来自基数")
    if _cyclical(company.industry):
        return Verdict("周期", False, pe_pct, pb_pct, peg, "周期股盈利高点的低市盈率不是便宜")
    gap = quality_gap(company)
    if gap:
        return Verdict("质量", False, pe_pct, pb_pct, peg, gap)
    if _is_financial(company.industry):
        return _classify_financial(company, pe_pct, pb_pct, peg)
    if company.pe is None or company.pe <= 0:
        return Verdict("无估值", False, pe_pct, pb_pct, peg, "没有可用的滚动市盈率")
    if _sample_short(company.span_days, company.pe_hist):
        return Verdict("样本短", False, pe_pct, pb_pct, peg, "估值历史不足三年，不用分位判断")
    if pe_pct is None:
        return Verdict("无估值", False, pe_pct, pb_pct, peg, "没有可用的滚动市盈率")
    spread = _earnings_spread(company.pe, bond_10y)
    if pe_pct <= CHEAP_PCT and _spread_ok(spread, bond_10y, CHEAP_SPREAD):
        return Verdict("偏低", True, pe_pct, pb_pct, peg, "市盈率分位低于35，盈利收益率至少比十年期国债高3个百分点")
    if pe_pct <= FAIR_PCT and _spread_ok(spread, bond_10y, FAIR_SPREAD):
        return Verdict("合理", True, pe_pct, pb_pct, peg, "市盈率不高于自身中位，盈利收益率至少比十年期国债高1.5个百分点")
    return Verdict("偏高", False, pe_pct, pb_pct, peg, "相对自身历史或国债没有足够安全边际")


def select_buys(items: list[tuple[Company, Verdict]], limit: int = BUY_LIMIT) -> list[tuple[Company, Verdict]]:
    """偏低排在合理前面。同一档按分位、净资产收益率、连续年数、负债率、最弱一年排。"""
    buys = [(company, verdict) for company, verdict in items if verdict.buy]

    def sort_key(item: tuple[Company, Verdict]) -> tuple[Any, ...]:
        company, verdict = item
        percentile = verdict.pb_pct if _is_financial(company.industry) else verdict.pe_pct
        roe = company.roe_median if company.roe_median is not None else 0.0
        debt = 0.0 if _is_financial(company.industry) or company.debt is None else company.debt
        peg = verdict.peg if verdict.peg is not None else 99.0
        return (
            0 if verdict.klass == "偏低" else 1,
            999.0 if percentile is None else percentile,
            -roe,
            -company.years,
            debt,
            -company.floor,
            peg,
            company.code,
        )

    buys.sort(key=sort_key)
    return buys[:limit]


def render_report(
    day: str,
    price_asof: str,
    annual_through: str,
    bond_10y: float | None,
    bond_asof: str,
    universe: int,
    items: list[tuple[Company, Verdict]],
    *,
    growth_cached: bool,
) -> str:
    counts = {name: 0 for name in CLASSES}
    for _company, verdict in items:
        counts[verdict.klass] = counts.get(verdict.klass, 0) + 1
    picked = select_buys(items)
    eligible = sum(1 for _company, verdict in items if verdict.buy)
    lines = [
        f"STOCKAPP_VALUE {REPORT_VERSION}",
        f"date: {day}",
        f"price_asof: {price_asof}",
        f"annual_through: {annual_through}",
        f"universe: {universe}",
        f"eligible: {eligible}",
        f"rows: {len(picked)}",
        f"buy_limit: {BUY_LIMIT}",
        f"bond_10y: {_num(bond_10y, 2)}",
        f"bond_asof: {bond_asof}",
        "pe_window: 5y",
        "peg: 滚动市盈率除以窗口内归母净利同比的中位数，只参与排序",
        "spread: 盈利收益率减十年期国债收益率，单位是百分点。非金融股买入至少高1.5个百分点，偏低至少高3个百分点",
        "buy_rule: 巴菲特口径。连续至少7个会计年度利润为正，净资产收益率中位数不低于15且最弱一年不低于12，窗口末年利润高于起点。非金融还要经营现金流中位数至少盖住八成利润，资产负债率中位数和最新一年都不高于60。金融股改为净资产收益率中位数不低于10、最弱一年不低于8，不看现金流和负债率。非金融的滚动市盈率要不高于自身近五年中位数，且盈利收益率至少比十年期国债高1.5个百分点；分位低于35且利差至少3个百分点算偏低。金融股改看市净率分位，偏低还要市净率不超过1.5，合理不超过2。周期、基数失真、样本不足三年、没有市盈率的不买入",
        "rank_by: 先偏低后合理，再按估值分位从低到高，其次净资产收益率、连续年数、负债率、最弱一年、PEG",
        f"class_count: {','.join(f'{name}={counts[name]}' for name in CLASSES)}",
        f"growth_cached: {1 if growth_cached else 0}",
        "unit: floor 为窗口内最低净资产收益率；pe_pct、pb_pct、rev_y、profit_y 为百分数；spread 为百分点；pe、pb、peg 为倍数",
        f"fields: {'|'.join(FIELDS)}",
    ]
    for rank, (company, verdict) in enumerate(picked, 1):
        lines.append(_row_line(rank, company, verdict, bond_10y))
    lines.extend(["END_STOCKAPP_VALUE", "", DISCLAIMER])
    return "\n".join(lines)


def compose(now: datetime | None = None) -> str:
    """拉年报连续性和近五年估值，拼出邮件正文。不发送。"""
    store.init_db()
    moment = now or store.today_shanghai()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=store.today_shanghai().tzinfo)
    growth, growth_cached, annual_through = load_growth(moment)
    listed = _listed_names()
    universe = _universe(growth, listed)
    quotes, price_asof = load_quotes(moment, [company_code for company_code, _item in universe])
    bond_10y, bond_asof = load_bond_yield()
    items: list[tuple[Company, Verdict]] = []
    for code, item in universe:
        company = _company(code, listed.get(code) or item.get("name") or code, item, quotes.get(code))
        items.append((company, classify_company(company, bond_10y)))
    return render_report(
        moment.strftime("%Y-%m-%d"),
        price_asof,
        annual_through,
        bond_10y,
        bond_asof,
        len(universe),
        items,
        growth_cached=growth_cached,
    )


def load_growth(now: datetime) -> tuple[dict[str, Any], bool, str]:
    cached = _read_growth_cache() or _seed_growth()
    payload = (cached or {}).get("payload") or {}
    if cached and _fresh(cached.get("saved_at"), now, GROWTH_CACHE_DAYS) and _payload_current(payload):
        return payload, True, _latest_year(payload)
    try:
        payload = fetch_growth()
    except Exception as exc:  # noqa: BLE001
        log.warning("年报增速更新失败，沿用缓存：%s", exc)
        payload = (cached or {}).get("payload") or {}
        if not payload:
            raise
        return payload, True, _latest_year(payload)
    _write_json(GROWTH_CACHE, {"saved_at": now.strftime("%Y-%m-%d %H:%M:%S"), "payload": payload})
    return payload, False, _latest_year(payload)


def load_quotes(now: datetime, codes: list[str]) -> tuple[dict[str, dict[str, Any]], str]:
    key = session_key(now)
    path = CACHE_DIR / f"value_quotes_{key}.json"
    cached = _read_json(path)
    if cached and cached.get("quotes"):
        return cached["quotes"], str(cached.get("price_asof") or key)
    start = (now.date() - timedelta(days=365 * HISTORY_YEARS + 20)).isoformat()
    quotes: dict[str, dict[str, Any]] = {}
    failures = 0
    with httpx.Client(headers=_HEADERS, timeout=30, follow_redirects=True) as client:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(_fetch_quote, client, code, start): code for code in codes}
            for future in futures:
                code = futures[future]
                try:
                    quote = future.result()
                except Exception as exc:  # noqa: BLE001
                    log.warning("估值拉取失败 %s：%s", code, exc)
                    failures += 1
                    continue
                if not quote or not quote.get("asof"):
                    failures += 1
                    continue
                quotes[code] = quote
    if codes and failures > len(codes) * 0.2:
        raise RuntimeError(f"估值接口失败 {failures}/{len(codes)} 家")
    price_asof = max((str(item.get("asof") or "") for item in quotes.values()), default=key)
    _write_json(path, {"price_asof": price_asof, "quotes": quotes})
    log.info("估值行情 %s 家，失败 %s，价格日 %s", len(quotes), failures, price_asof)
    return quotes, price_asof


def load_bond_yield() -> tuple[float | None, str]:
    try:
        response = httpx.get(
            _BOND_URL,
            params={"lang": "CN"},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.chinamoney.com.cn/"},
            timeout=20,
        )
        response.raise_for_status()
        records = response.json().get("records") or []
    except Exception as exc:  # noqa: BLE001
        log.warning("十年期国债收益率拉取失败：%s", exc)
        return None, ""
    for record in records:
        value = _float_or_none(record.get("tenRate"))
        if value is not None and value > 0:
            return value, str(record.get("dateString") or "")
    return None, ""


def fetch_growth() -> dict[str, Any]:
    """东财年报：增速、净资产收益率、利润、每股现金流，以及资产负债率。"""
    payload: dict[str, Any] = {}
    this_year = date.today().year
    with httpx.Client(headers=_HEADERS, timeout=40, follow_redirects=True) as client:
        for year in range(this_year - 10, this_year):
            _fill_growth_year(client, payload, year)
            _fill_debt_year(client, payload, year)
    return payload


def _classify_financial(
    company: Company,
    pe_pct: float | None,
    pb_pct: float | None,
    peg: float | None,
) -> Verdict:
    if company.pb is None or company.pb <= 0:
        return Verdict("无估值", False, pe_pct, pb_pct, peg, "金融股没有可用的市净率")
    if _sample_short(company.span_days, company.pb_hist):
        return Verdict("样本短", False, pe_pct, pb_pct, peg, "金融股估值历史不足三年")
    if pb_pct is None:
        return Verdict("无估值", False, pe_pct, pb_pct, peg, "金融股没有可用的市净率")
    if pb_pct <= CHEAP_PCT and company.pb <= FIN_CHEAP_PB:
        return Verdict("偏低", True, pe_pct, pb_pct, peg, "金融股，市净率分位低于35且不超过1.5倍")
    if pb_pct <= FAIR_PCT and company.pb <= FIN_FAIR_PB:
        return Verdict("合理", True, pe_pct, pb_pct, peg, "金融股，市净率不高于自身中位且不超过2倍")
    return Verdict("偏高", False, pe_pct, pb_pct, peg, "金融股，市净率相对自身历史或账面已经不便宜")


def _company(code: str, name: str, item: dict[str, Any], quote: dict[str, Any] | None) -> Company:
    stats = _record_stats(item)
    quote = quote or {}
    points = quote.get("points") or []
    dates = [date.fromisoformat(point[0]) for point in points if point and point[0]]
    span = (dates[-1] - dates[0]).days if len(dates) >= 2 else 0
    pe_hist = tuple(float(point[1]) for point in points if _positive(point[1] if len(point) > 1 else None))
    pb_hist = tuple(float(point[2]) for point in points if len(point) > 2 and _positive(point[2]))
    return Company(
        code=code,
        name=str(name or code),
        industry=str(quote.get("industry") or item.get("industry") or ""),
        years=int(stats["years"]),
        floor=float(stats["floor"]),
        rev_y=float(stats["rev_y"]),
        profit_y=float(stats["profit_y"]),
        pe=_float_or_none(quote.get("pe")),
        pb=_float_or_none(quote.get("pb")),
        pe_hist=pe_hist,
        pb_hist=pb_hist,
        span_days=span,
        median_profit=stats["median_profit"],
        roe_median=stats["roe_median"],
        debt=stats["debt"],
        debt_median=stats["debt_median"],
        cash_cover=stats["cash_cover"],
        profit_up=bool(stats["profit_up"]),
    )


def _universe(growth: dict[str, Any], listed: dict[str, str]) -> list[tuple[str, dict[str, Any]]]:
    rows: list[tuple[str, dict[str, Any]]] = []
    for code, item in growth.items():
        if code not in listed or code[0] in {"2", "9"}:
            continue
        name = listed.get(code) or item.get("name") or code
        industry = str(item.get("industry") or "")
        if _is_st(str(name)) or _cyclical(industry):
            continue
        company = _company(code, str(name), item, {"industry": industry})
        if quality_gap(company):
            continue
        rows.append((code, item))
    rows.sort(key=lambda item: item[0])
    return rows


def _fetch_quote(client: httpx.Client, code: str, start: str) -> dict[str, Any] | None:
    rows: list[dict[str, Any]] = []
    page = 1
    pages = 1
    while page <= pages and page <= 3:
        try:
            result = _report_page(
                client,
                "RPT_VALUEANALYSIS_DET",
                "TRADE_DATE,PE_TTM,PB_MRQ,BOARD_NAME",
                f"(SECURITY_CODE=\"{code}\")(TRADE_DATE>='{start}')",
                page,
                1500,
                "TRADE_DATE",
                desc=True,
            )
        except Exception:
            if page == 1 and not rows:
                time.sleep(0.4)
                result = _report_page(
                    client,
                    "RPT_VALUEANALYSIS_DET",
                    "TRADE_DATE,PE_TTM,PB_MRQ,BOARD_NAME",
                    f"(SECURITY_CODE=\"{code}\")(TRADE_DATE>='{start}')",
                    page,
                    1500,
                    "TRADE_DATE",
                    desc=True,
                )
            else:
                raise
        pages = int(result.get("pages") or 1)
        rows.extend(result.get("data") or [])
        page += 1
    if not rows:
        return {"industry": "", "asof": "", "pe": None, "pb": None, "points": []}
    by_day: dict[str, list[Any]] = {}
    industry = ""
    for row in rows:
        day = str(row.get("TRADE_DATE") or "")[:10]
        if not day:
            continue
        if day not in by_day:
            by_day[day] = [_float_or_none(row.get("PE_TTM")), _float_or_none(row.get("PB_MRQ"))]
        if not industry and row.get("BOARD_NAME"):
            industry = str(row["BOARD_NAME"])
    days = sorted(by_day)
    latest = by_day[days[-1]]
    return {
        "industry": industry,
        "asof": days[-1],
        "pe": latest[0],
        "pb": latest[1],
        "points": [[day, by_day[day][0], by_day[day][1]] for day in days],
    }


def _report_page(
    client: httpx.Client,
    report: str,
    columns: str,
    filt: str,
    page: int,
    page_size: int,
    sort: str,
    *,
    desc: bool = False,
) -> dict[str, Any]:
    response = client.get(
        _VALUE_URL,
        params={
            "reportName": report,
            "columns": columns,
            "filter": filt,
            "pageNumber": page,
            "pageSize": page_size,
            "sortColumns": sort,
            "sortTypes": -1 if desc else 1,
            "source": "WEB",
            "client": "WEB",
        },
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(str(body.get("message") or report))
    return body.get("result") or {}


def _row_line(rank: int, company: Company, verdict: Verdict, bond_10y: float | None) -> str:
    spread = None
    if company.pe is not None and company.pe > 0 and bond_10y is not None:
        spread = 100 / company.pe - bond_10y
    cells = [
        str(rank),
        company.code,
        _text(company.name),
        _text(company.industry),
        str(company.years),
        _num(company.floor, 1),
        _num(company.pe, 1),
        _num(verdict.pe_pct, 1),
        _num(company.pb, 2),
        _num(verdict.pb_pct, 1),
        _num(verdict.peg, 2),
        _num(spread, 2),
        verdict.klass,
        _num(company.rev_y, 1),
        _num(company.profit_y, 1),
        _text(verdict.note),
    ]
    return "|".join(cells)


def _fill_growth_year(client: httpx.Client, payload: dict[str, Any], year: int) -> None:
    page = 1
    pages = 1
    columns = "SECURITY_CODE,SECURITY_NAME_ABBR,BOARD_NAME,YSTZ,SJLTZ,WEIGHTAVG_ROE,PARENT_NETPROFIT,BASIC_EPS,MGJYXJJE"
    while page <= pages:
        result = _report_page(
            client,
            "RPT_LICO_FN_CPD",
            columns,
            f"(REPORTDATE='{year}-12-31')",
            page,
            500,
            "SECURITY_CODE",
        )
        pages = int(result.get("pages") or 1)
        for row in result.get("data") or []:
            code = str(row.get("SECURITY_CODE") or "")
            if len(code) != 6 or not code.isdigit() or code[0] in {"2", "9"}:
                continue
            item = payload.setdefault(code, _empty_growth(row.get("SECURITY_NAME_ABBR") or code))
            item["name"] = row.get("SECURITY_NAME_ABBR") or item["name"]
            if row.get("BOARD_NAME"):
                item["industry"] = str(row["BOARD_NAME"])
            _put_year(item, "rev", year, row.get("YSTZ"), 2)
            _put_year(item, "profit", year, row.get("SJLTZ"), 2)
            _put_year(item, "roe", year, row.get("WEIGHTAVG_ROE"), 2)
            _put_year(item, "net", year, row.get("PARENT_NETPROFIT"), 2)
            _put_year(item, "eps", year, row.get("BASIC_EPS"), 4)
            _put_year(item, "ocf", year, row.get("MGJYXJJE"), 4)
        page += 1


def _fill_debt_year(client: httpx.Client, payload: dict[str, Any], year: int) -> None:
    page = 1
    pages = 1
    while page <= pages:
        result = _report_page(
            client,
            "RPT_DMSK_FN_BALANCE",
            "SECURITY_CODE,DEBT_ASSET_RATIO",
            f"(REPORT_DATE='{year}-12-31')",
            page,
            500,
            "SECURITY_CODE",
        )
        pages = int(result.get("pages") or 1)
        for row in result.get("data") or []:
            code = str(row.get("SECURITY_CODE") or "")
            item = payload.get(code)
            if item is None:
                continue
            _put_year(item, "debt", year, row.get("DEBT_ASSET_RATIO"), 2)
        page += 1


def _empty_growth(name: Any) -> dict[str, Any]:
    return {
        "name": name,
        "industry": "",
        "rev": {},
        "profit": {},
        "roe": {},
        "net": {},
        "eps": {},
        "ocf": {},
        "debt": {},
    }


def _put_year(item: dict[str, Any], key: str, year: int, value: Any, digits: int) -> None:
    number = _float_or_none(value)
    if number is not None:
        item[key][str(year)] = round(number, digits)


def _record_stats(item: dict[str, Any]) -> dict[str, Any]:
    record = durable_record(item)
    empty: dict[str, Any] = {
        "years": 0,
        "floor": 0.0,
        "rev_y": 0.0,
        "profit_y": 0.0,
        "median_profit": None,
        "roe_median": None,
        "debt": None,
        "debt_median": None,
        "cash_cover": None,
        "profit_up": False,
    }
    if not record:
        return empty
    covers = [point.ocf / point.eps for point in record if point.eps is not None and point.eps > 0 and point.ocf is not None]
    debts = [point.debt for point in record if point.debt is not None]
    profit_yoys = [point.profit_yoy for point in record if point.profit_yoy is not None]
    latest = record[-1]
    return {
        "years": len(record),
        "floor": min(point.roe for point in record),
        "rev_y": 0.0 if latest.revenue_yoy is None else latest.revenue_yoy,
        "profit_y": 0.0 if latest.profit_yoy is None else latest.profit_yoy,
        "median_profit": statistics.median(profit_yoys) if profit_yoys else None,
        "roe_median": statistics.median(point.roe for point in record),
        "debt": latest.debt,
        "debt_median": statistics.median(debts) if len(debts) >= MIN_DEBT_POINTS else None,
        "cash_cover": statistics.median(covers) if len(covers) >= MIN_CASH_POINTS else None,
        "profit_up": latest.net > record[0].net,
    }


def _earnings_spread(pe: float | None, bond_10y: float | None) -> float | None:
    if pe is None or pe <= 0 or bond_10y is None:
        return None
    return 100 / pe - bond_10y


def _spread_ok(spread: float | None, bond_10y: float | None, hurdle: float) -> bool:
    """国债收益率缺失时无法比较利差，退回只看自身分位。"""
    if bond_10y is None:
        return True
    return spread is not None and spread >= hurdle


def _payload_current(payload: dict[str, Any]) -> bool:
    sample = next(iter(payload.values()), None)
    return isinstance(sample, dict) and "roe" in sample and "debt" in sample


def _peg(pe: float | None, median_profit: float | None) -> float | None:
    if pe is None or pe <= 0 or median_profit is None or median_profit <= 0:
        return None
    return pe / median_profit


def _cyclical(industry: str) -> bool:
    if industry in CYCLICAL:
        return True
    return any(word in industry for word in ("贵金属", "工业金属", "小金属", "能源金属", "煤炭", "油气", "船舶", "航海", "航运", "普钢", "钢铁", "油服", "焦炭"))


def _base_effect(revenue: float, profit: float) -> bool:
    del revenue
    return profit >= 100


def _sample_short(span_days: int, values: tuple[float, ...]) -> bool:
    return span_days < MIN_SPAN_DAYS or len(values) < MIN_POINTS


def _is_st(name: str) -> bool:
    text = name.upper().replace(" ", "")
    return text.startswith("*ST") or text.startswith("ST")


def _positive(value: Any) -> bool:
    number = _float_or_none(value)
    return number is not None and number > 0


def _listed_names() -> dict[str, str]:
    with store.connect() as conn:
        rows = conn.execute("SELECT code, name FROM stocks WHERE status='listed'")
        return {str(row["code"]): str(row["name"] or row["code"]) for row in rows}


def _latest_year(payload: dict[str, Any]) -> str:
    years = [int(year) for item in payload.values() for year in (item.get("rev") or {})]
    return str(max(years)) if years else ""


def _read_growth_cache() -> dict[str, Any] | None:
    return _read_json(GROWTH_CACHE)


def _seed_growth() -> dict[str, Any] | None:
    seeded = _read_json_path(SEED_GROWTH)
    if not seeded or "payload" in seeded:
        return seeded
    wrapped = {"saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "payload": seeded}
    _write_json(GROWTH_CACHE, wrapped)
    return wrapped


def _fresh(stamp: Any, now: datetime, days: int) -> bool:
    if not stamp:
        return False
    try:
        saved = datetime.strptime(str(stamp), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return now.replace(tzinfo=None) - saved < timedelta(days=days)


def _read_json(path: Any) -> dict[str, Any] | None:
    return _read_json_path(str(path))


def _read_json_path(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Any, payload: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def _float_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number


def _num(value: float | None, digits: int) -> str:
    if value is None:
        return ""
    return f"{value:.{digits}f}"


def _text(value: str) -> str:
    return value.replace("|", " ").replace("\r", " ").replace("\n", " ").strip()
