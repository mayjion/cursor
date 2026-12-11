"""从东财补本地库。已完成的报告期不再整表重下，最近一个会计年度每次都刷新。"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from app.value_screen import store

log = logging.getLogger("value_screen")

_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
_PAGE = 500

_REPORTS: dict[str, dict[str, str]] = {
    "balance": {
        "report": "RPT_F10_FINANCE_GBALANCE",
        "columns": (
            "SECURITY_CODE,REPORT_DATE,GOODWILL,OPINION_TYPE,TOTAL_PARENT_EQUITY,TOTAL_ASSETS,"
            "MONETARYFUNDS,NOTE_ACCOUNTS_RECE,ACCOUNTS_RECE,SHARE_CAPITAL,SHORT_LOAN,LONG_LOAN,"
            "BOND_PAYABLE,SHORT_BOND_PAYABLE,BORROW_FUND,CONTRACT_LIAB"
        ),
    },
    "income": {
        "report": "RPT_F10_FINANCE_GINCOME",
        "columns": (
            "SECURITY_CODE,REPORT_DATE,DEDUCT_PARENT_NETPROFIT,PARENT_NETPROFIT,FE_INTEREST_EXPENSE,"
            "RESEARCH_EXPENSE,SALE_EXPENSE,TOTAL_PROFIT,OPERATE_INCOME,TOTAL_OPERATE_INCOME"
        ),
    },
    "cashflow": {
        "report": "RPT_F10_FINANCE_GCASHFLOW",
        "columns": (
            "SECURITY_CODE,REPORT_DATE,NETCASH_OPERATE,CONSTRUCT_LONG_ASSET,FA_IR_DEPR,"
            "IA_AMORTIZE,LPE_AMORTIZE,USERIGHT_ASSET_AMORTIZE"
        ),
    },
    "indicator": {
        "report": "RPT_LICO_FN_CPD",
        "columns": "SECURITY_CODE,REPORTDATE,BOARD_NAME,SECURITY_NAME_ABBR,XSMLL,WEIGHTAVG_ROE,BPS,SECURITY_TYPE",
        "date_field": "REPORTDATE",
    },
    "main": {
        "report": "RPT_F10_FINANCE_MAINFINADATA",
        "columns": "SECURITY_CODE,REPORT_DATE,XSJLL,NONPERLOAN,FIRST_ADEQUACY_RATIO",
    },
}


def session_date(now: datetime | None = None) -> str:
    """最近一个已经收盘的交易日。当天 16:00 之前用上一个工作日。"""
    moment = now or datetime.now()
    day = moment.date()
    if day.weekday() < 5 and (moment.hour, moment.minute) >= (16, 0):
        return day.isoformat()
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def _year_span(today: date | None = None) -> list[int]:
    year = (today or date.today()).year
    # 当年年报多数还没出，从去年往前取 9 年，覆盖 7 年窗口和期初净资产。
    return list(range(year - 9, year))


def _is_a(code: str, security_type: Any = None) -> bool:
    text = str(code or "").zfill(6)
    if len(text) != 6 or not text.isdigit() or text[0] in {"2", "9"}:
        return False
    if security_type not in (None, "", "A股") and "A股" not in str(security_type):
        return False
    return True


def _f(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _put(row: dict[str, Any], key: str, value: Any) -> None:
    number = _f(value)
    if number is not None:
        row[key] = number


def _sum_present(values: list[float | None]) -> float | None:
    if all(item is None for item in values):
        return None
    return float(sum(item or 0.0 for item in values))


def finalize_year(row: dict[str, Any]) -> None:
    revenue = _f(row.get("revenue"))
    sale = _f(row.get("sale_expense"))
    research = _f(row.get("research"))
    deduct = _f(row.get("deduct_np"))
    if revenue not in (None, 0):
        if sale is not None:
            row["sale_ratio"] = sale / revenue * 100.0
        if research is not None:
            row["rd_ratio"] = research / revenue * 100.0
        if deduct is not None and row.get("net_margin") is None:
            row["net_margin"] = deduct / revenue * 100.0
    profit = _f(row.get("total_profit"))
    interest = _f(row.get("interest_expense"))
    da = _f(row.get("depreciation"))
    if None not in (profit, interest, da):
        row["ebitda"] = profit + interest + da  # type: ignore[operator]
    equity = _f(row.get("parent_equity"))
    debt = _f(row.get("interest_debt"))
    cash = _f(row.get("cash"))
    if equity not in (None, 0) and debt is not None and cash is not None:
        row["net_debt_ratio"] = (debt - cash) / equity
    short = _f(row.get("short_debt"))
    if cash is not None and short is not None:
        row["cash_short_debt"] = 99.0 if short <= 0 else cash / short


def _apply(kind: str, raw: dict[str, Any], stocks: dict[str, dict[str, Any]]) -> None:
    code = str(raw.get("SECURITY_CODE") or "").zfill(6)
    if not _is_a(code, raw.get("SECURITY_TYPE")):
        return
    raw_date = str(raw.get("REPORT_DATE") or raw.get("REPORTDATE") or "")
    if len(raw_date) < 4:
        return
    year = raw_date[:4]
    stock = stocks.setdefault(code, {"code": code, "name": "", "industry": "", "list_date": "", "years": {}})
    row = stock["years"].setdefault(year, {})
    name = raw.get("SECURITY_NAME_ABBR")
    if name:
        stock["name"] = str(name)
    if raw.get("BOARD_NAME"):
        stock["industry"] = str(raw["BOARD_NAME"])
    if kind == "balance":
        if raw.get("OPINION_TYPE"):
            row["opinion"] = str(raw["OPINION_TYPE"])
        _put(row, "parent_equity", raw.get("TOTAL_PARENT_EQUITY"))
        _put(row, "total_assets", raw.get("TOTAL_ASSETS"))
        _put(row, "cash", raw.get("MONETARYFUNDS"))
        _put(row, "shares", raw.get("SHARE_CAPITAL"))
        _put(row, "contract_liab", raw.get("CONTRACT_LIAB"))
        recv = _f(raw.get("NOTE_ACCOUNTS_RECE"))
        if recv is None:
            recv = _f(raw.get("ACCOUNTS_RECE"))
        if recv is not None:
            row["receivables"] = recv
        if _f(raw.get("TOTAL_PARENT_EQUITY")) is not None:
            row["goodwill"] = _f(raw.get("GOODWILL")) or 0.0
            parts = [
                _f(raw.get("SHORT_LOAN")),
                _f(raw.get("LONG_LOAN")),
                _f(raw.get("BOND_PAYABLE")),
                _f(raw.get("SHORT_BOND_PAYABLE")),
                _f(raw.get("BORROW_FUND")),
            ]
            row["interest_debt"] = float(sum(item or 0.0 for item in parts))
            row["short_debt"] = float((_f(raw.get("SHORT_LOAN")) or 0.0) + (_f(raw.get("SHORT_BOND_PAYABLE")) or 0.0))
    elif kind == "income":
        _put(row, "deduct_np", raw.get("DEDUCT_PARENT_NETPROFIT"))
        _put(row, "parent_np", raw.get("PARENT_NETPROFIT"))
        _put(row, "interest_expense", raw.get("FE_INTEREST_EXPENSE"))
        _put(row, "research", raw.get("RESEARCH_EXPENSE"))
        _put(row, "sale_expense", raw.get("SALE_EXPENSE"))
        _put(row, "total_profit", raw.get("TOTAL_PROFIT"))
        revenue = _f(raw.get("OPERATE_INCOME"))
        if revenue is None:
            revenue = _f(raw.get("TOTAL_OPERATE_INCOME"))
        if revenue is not None:
            row["revenue"] = revenue
    elif kind == "cashflow":
        _put(row, "ocf", raw.get("NETCASH_OPERATE"))
        _put(row, "capex", raw.get("CONSTRUCT_LONG_ASSET"))
        da = _sum_present(
            [
                _f(raw.get("FA_IR_DEPR")),
                _f(raw.get("IA_AMORTIZE")),
                _f(raw.get("LPE_AMORTIZE")),
                _f(raw.get("USERIGHT_ASSET_AMORTIZE")),
            ]
        )
        if da is not None:
            row["depreciation"] = da
    elif kind == "indicator":
        _put(row, "gross_margin", raw.get("XSMLL"))
        _put(row, "roe", raw.get("WEIGHTAVG_ROE"))
        _put(row, "bps", raw.get("BPS"))
    elif kind == "main":
        if row.get("net_margin") is None:
            _put(row, "net_margin", raw.get("XSJLL"))
        _put(row, "npl", raw.get("NONPERLOAN"))
        _put(row, "cet1", raw.get("FIRST_ADEQUACY_RATIO"))


def _page(client: httpx.Client, report: str, columns: str, filt: str, page: int, sort: str) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(4):
        try:
            response = client.get(
                _URL,
                params={
                    "reportName": report,
                    "columns": columns,
                    "filter": filt,
                    "pageNumber": page,
                    "pageSize": _PAGE,
                    "sortColumns": sort,
                    "sortTypes": 1,
                    "source": "WEB",
                    "client": "WEB",
                },
                timeout=40,
            )
            response.raise_for_status()
            body = response.json()
            if not body.get("success"):
                raise RuntimeError(str(body.get("message") or report))
            return body.get("result") or {}
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.2 * (attempt + 1))
    assert last is not None
    raise last


def _fetch_report_year(
    client: httpx.Client,
    kind: str,
    year: int,
    stocks: dict[str, dict[str, Any]],
) -> int:
    spec = _REPORTS[kind]
    date_field = spec.get("date_field") or "REPORT_DATE"
    filt = f"({date_field}='{year}-12-31')"
    sort = "SECURITY_CODE"
    first = _page(client, spec["report"], spec["columns"], filt, 1, sort)
    pages = int(first.get("pages") or 1)
    count = 0
    for row in first.get("data") or []:
        _apply(kind, row, stocks)
        count += 1
    for page in range(2, pages + 1):
        result = _page(client, spec["report"], spec["columns"], filt, page, sort)
        for row in result.get("data") or []:
            _apply(kind, row, stocks)
            count += 1
        if page % 10 == 0:
            log.info("年报 %s %s 第 %s/%s 页", kind, year, page, pages)
        time.sleep(0.05)
    log.info("年报 %s %s 完成，%s 行", kind, year, count)
    return count


def _fetch_dividends(client: httpx.Client, start_year: int, stocks: dict[str, dict[str, Any]]) -> None:
    """先把实施分红汇总到内存，成功后再覆盖本地分红，避免失败时把已有分红清掉。"""
    filt = f"(REPORT_DATE>='{start_year}-01-01')"
    columns = "SECURITY_CODE,REPORT_DATE,PRETAX_BONUS_RMB,ASSIGN_PROGRESS"
    added: dict[tuple[str, str], float] = {}
    page = 1
    pages = 1
    while page <= pages:
        result = _page(client, "RPT_SHAREBONUS_DET", columns, filt, page, "REPORT_DATE")
        pages = int(result.get("pages") or 1)
        for raw in result.get("data") or []:
            progress = str(raw.get("ASSIGN_PROGRESS") or "")
            if "实施" not in progress:
                continue
            bonus = _f(raw.get("PRETAX_BONUS_RMB"))
            if bonus is None or bonus <= 0:
                continue
            code = str(raw.get("SECURITY_CODE") or "").zfill(6)
            year = str(raw.get("REPORT_DATE") or "")[:4]
            stock = stocks.get(code)
            row = ((stock or {}).get("years") or {}).get(year)
            shares = _f((row or {}).get("shares"))
            if shares is None or shares <= 0:
                continue
            key = (code, year)
            added[key] = added.get(key, 0.0) + bonus / 10.0 * shares
        if page % 20 == 0:
            log.info("分红 第 %s/%s 页", page, pages)
        page += 1
        time.sleep(0.05)
    for stock in stocks.values():
        code = str(stock.get("code") or "")
        for year, row in (stock.get("years") or {}).items():
            key = (code, str(year))
            if key in added:
                row["dividend"] = added[key]
            elif _f(row.get("parent_np")) is not None:
                row["dividend"] = 0.0


def _fetch_quotes() -> dict[str, dict[str, Any]]:
    quotes: dict[str, dict[str, Any]] = {}
    page = 1
    total_pages = 1
    hosts = (
        "https://push2delay.eastmoney.com/api/qt/clist/get",
        "https://push2.eastmoney.com/api/qt/clist/get",
    )
    while page <= total_pages:
        data: dict[str, Any] | None = None
        last: Exception | None = None
        for attempt in range(6):
            try:
                with httpx.Client(headers=_HEADERS, timeout=30, follow_redirects=True) as client:
                    response = client.get(
                        hosts[attempt % len(hosts)],
                        params={
                            "pn": page,
                            "pz": 100,
                            "po": 1,
                            "np": 1,
                            "fltt": 2,
                            "invt": 2,
                            "fid": "f12",
                            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048",
                            "fields": "f12,f14,f2,f20,f23,f100,f26",
                            "ut": "b2884a393a59ad64002292a3e90d46a5",
                        },
                        timeout=30,
                    )
                    response.raise_for_status()
                    data = response.json().get("data") or {}
                last = None
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(1.5 * (attempt + 1))
        if data is None:
            assert last is not None
            raise last
        total = int(data.get("total") or 0)
        total_pages = max(1, (total + 99) // 100)
        for raw in data.get("diff") or []:
            code = str(raw.get("f12") or "").zfill(6)
            if not _is_a(code):
                continue
            listed = str(raw.get("f26") or "")
            if len(listed) == 8 and listed.isdigit():
                listed = f"{listed[:4]}-{listed[4:6]}-{listed[6:8]}"
            else:
                listed = ""
            quotes[code] = {
                "name": str(raw.get("f14") or ""),
                "price": _f(raw.get("f2")),
                "market_cap": _f(raw.get("f20")),
                "pb": _f(raw.get("f23")),
                "industry": str(raw.get("f100") or ""),
                "list_date": listed,
            }
        page += 1
        time.sleep(0.05)
    log.info("行情快照 %s 只", len(quotes))
    return quotes


def _fetch_bond(client: httpx.Client) -> tuple[float | None, str]:
    try:
        response = client.get(
            "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-currency/SddsIntrRateGovYldHis",
            params={"lang": "CN"},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.chinamoney.com.cn/"},
            timeout=20,
        )
        response.raise_for_status()
        records = response.json().get("records") or []
    except Exception as exc:  # noqa: BLE001
        log.warning("国债收益率拉取失败：%s", exc)
        return None, ""
    for record in records:
        value = _f(record.get("tenRate"))
        if value is not None and value > 0:
            return value, str(record.get("dateString") or "")[:10]
    return None, ""


def _persist_stocks(stocks: dict[str, dict[str, Any]]) -> None:
    saved = 0
    for stock in stocks.values():
        if not stock.get("years"):
            continue
        for row in (stock.get("years") or {}).values():
            finalize_year(row)
        store.save_financial(stock)
        saved += 1
    log.info("已写入财务 %s 只", saved)


def _fetch_income_period(client: httpx.Client, period: str) -> dict[str, dict[str, float]]:
    columns = "SECURITY_CODE,REPORT_DATE,DEDUCT_PARENT_NETPROFIT,OPERATE_INCOME,TOTAL_OPERATE_INCOME"
    filt = f"(REPORT_DATE='{period}')"
    found: dict[str, dict[str, float]] = {}
    first = _page(client, "RPT_F10_FINANCE_GINCOME", columns, filt, 1, "SECURITY_CODE")
    pages = int(first.get("pages") or 1)

    def take(rows: list[dict[str, Any]]) -> None:
        for raw in rows:
            code = str(raw.get("SECURITY_CODE") or "").zfill(6)
            if not _is_a(code):
                continue
            revenue = _f(raw.get("OPERATE_INCOME"))
            if revenue is None:
                revenue = _f(raw.get("TOTAL_OPERATE_INCOME"))
            deduct = _f(raw.get("DEDUCT_PARENT_NETPROFIT"))
            row: dict[str, float] = {}
            if revenue is not None:
                row["revenue"] = revenue
            if deduct is not None:
                row["deduct_np"] = deduct
            if row:
                found[code] = row

    take(first.get("data") or [])
    for page in range(2, pages + 1):
        result = _page(client, "RPT_F10_FINANCE_GINCOME", columns, filt, page, "SECURITY_CODE")
        take(result.get("data") or [])
        if page % 10 == 0:
            log.info("季报 %s 第 %s/%s 页", period, page, pages)
        time.sleep(0.05)
    log.info("季报 %s 完成，%s 只", period, len(found))
    return found


def sync_interim(asof: str) -> dict[str, Any]:
    """拉取筛选日应已披露的累计报告，以及同比所需的前两期。"""
    from app.value_screen.gates import _shift_period, expected_interim

    period = expected_interim(asof)
    periods = [_shift_period(period, 2), _shift_period(period, 1), period]
    cached = store.load_interim()
    if cached.get("periods") == periods and cached.get("stocks"):
        log.info("沿用季报 %s，%s 只", "、".join(periods), len(cached["stocks"]))
        return cached
    stocks: dict[str, dict[str, dict[str, float]]] = {}
    with httpx.Client(headers=_HEADERS, timeout=40, follow_redirects=True) as client:
        for item in periods:
            for code, row in _fetch_income_period(client, item).items():
                stocks.setdefault(code, {})[item] = row
    payload = {
        "periods": periods,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stocks": stocks,
    }
    store.save_interim(payload)
    return payload


def sync_local(*, now: datetime | None = None) -> dict[str, Any]:
    """补齐本地库。返回这次用到的交易日、行情只数和国债。"""
    store.ensure_dirs()
    moment = now or datetime.now()
    trade_date = session_date(moment)
    years = _year_span(moment.date())
    latest_year = years[-1]
    manifest = store.load_manifest()
    completed: dict[str, Any] = manifest.setdefault("completed", {})
    if not any(store.FINANCIALS.glob("*.json")):
        completed.clear()
        store.save_manifest(manifest)
    stocks: dict[str, dict[str, Any]] = {}
    for old in store.iter_financials():
        code = str(old.get("code") or "")
        if code:
            stocks[code] = old

    with httpx.Client(headers=_HEADERS, timeout=40, follow_redirects=True) as client:
        for year in years:
            for kind in _REPORTS:
                key = f"{kind}:{year}"
                saved = str((completed.get(key) or {}).get("saved_at") or "")
                if completed.get(key) and (year != latest_year or saved[:10] == moment.strftime("%Y-%m-%d")):
                    continue
                try:
                    count = _fetch_report_year(client, kind, year, stocks)
                except Exception as exc:  # noqa: BLE001
                    log.warning("年报 %s %s 失败，沿用本地：%s", kind, year, exc)
                    continue
                completed[key] = {"rows": count, "saved_at": moment.strftime("%Y-%m-%d %H:%M:%S")}
                store.save_manifest(manifest)
        try:
            _fetch_dividends(client, years[0], stocks)
        except Exception as exc:  # noqa: BLE001
            log.warning("分红拉取失败，缺分红的年份保持原样：%s", exc)
        _persist_stocks(stocks)
        cached = store.load_quotes(trade_date)
        if cached:
            quotes = cached
            log.info("沿用 %s 行情快照 %s 只", trade_date, len(quotes))
        else:
            quotes = _fetch_quotes()
            store.save_quotes(trade_date, quotes)
        bond, bond_date = _fetch_bond(client)
        if bond is not None:
            store.save_bond(bond, bond_date)
        else:
            bond, bond_date = store.load_bond()

    universe: list[dict[str, Any]] = []
    for code, quote in quotes.items():
        stock = stocks.setdefault(code, {"code": code, "name": "", "industry": "", "list_date": "", "years": {}})
        if quote.get("name"):
            stock["name"] = quote["name"]
        if quote.get("industry") and not stock.get("industry"):
            stock["industry"] = quote["industry"]
        if quote.get("list_date"):
            stock["list_date"] = quote["list_date"]
        universe.append({"code": code, "name": stock.get("name") or "", "industry": stock.get("industry") or ""})
        for row in (stock.get("years") or {}).values():
            finalize_year(row)
        store.save_financial(stock)
    store.save_universe(universe)
    log.info("本地财务 %s 只，清单 %s 只", len(stocks), len(universe))
    return {
        "trade_date": trade_date,
        "quotes": len(quotes),
        "financials": len(stocks),
        "bond": bond,
        "bond_date": bond_date,
    }
