"""行业与 ETF 日报。APP 只解析 STOCKAPP_ETF 与 END_STOCKAPP_ETF 之间的行。

同一板块代码的多行共用财报，价格按各自 ETF 的周线计算。没有 ETF 的行业只填财报。
财报是累计同比：一季报、半年报、三季报分别对比上年同期累计。
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from app.apattern import notify, store
from app.apattern.rules import DISCLAIMER

log = logging.getLogger("apattern")

REPORT_VERSION = "v1"
CACHE_KEY = "industry_earnings"
CACHE_DAYS = 6
PROBE_BOARD = "BK1277"

GROUPS = ("消费", "科技", "题材", "周期", "金融", "医药", "制造", "基准")
FIELDS = (
    "board",
    "name",
    "group",
    "etf",
    "price_state",
    "earn_state",
    "signal",
    "pe",
    "ret_4w",
    "ret_13w",
    "ret_26w",
    "week_std",
    "off_high",
    "off_low",
    "low_weeks",
    "up_share",
    "rev_q1",
    "rev_h1",
    "rev_q3",
    "profit_q1",
    "profit_h1",
    "profit_q3",
    "breadth",
    "profit_weighted",
    "samples",
)
COUNT_FIELDS = {"low_weeks", "samples"}
RATIO_FIELDS = {"pe"}

# 组、名称、财报板块、代表 ETF。板块以 ETF 开头的行没有单独财报，只看价格。
INDUSTRIES: tuple[tuple[str, str, str, str], ...] = (
    ("消费", "主要消费", "ETF159928", "159928"),
    ("消费", "食品饮料", "ETF515170", "515170"),
    ("消费", "白酒", "BK1277", "512690"),
    ("消费", "饮料乳品", "BK1282", ""),
    ("消费", "调味发酵品", "BK1278", ""),
    ("消费", "食品加工", "BK1280", ""),
    ("消费", "白色家电", "BK1239", "159996"),
    ("消费", "一般零售", "BK0482", ""),
    ("消费", "旅游景区", "BK1272", "159766"),
    ("科技", "半导体", "BK1036", "512480"),
    ("科技", "芯片", "BK1036", "512760"),
    ("科技", "半导体设备", "ETF159516", "159516"),
    ("科技", "消费电子", "BK1037", "159732"),
    ("科技", "元件", "BK0459", "515260"),
    ("科技", "光学光电子", "BK1038", ""),
    ("科技", "通信设备", "BK0448", "515880"),
    ("科技", "计算机设备", "BK0735", "512720"),
    ("题材", "软件开发", "BK0737", "159819"),
    ("题材", "自动化设备", "BK1237", "562500"),
    ("题材", "游戏", "BK1046", "159869"),
    ("题材", "影视院线", "BK1222", "516620"),
    ("题材", "广告营销", "BK1220", "512980"),
    ("题材", "互联网电商", "BK1268", ""),
    ("周期", "房地产开发", "BK0451", "512200"),
    ("周期", "工业金属", "BK1287", "512400"),
    ("周期", "小金属", "BK1027", ""),
    ("周期", "贵金属", "BK0732", "159562"),
    ("周期", "普钢", "BK1226", "515210"),
    ("周期", "煤炭开采", "BK1250", "515220"),
    ("周期", "化学制品", "BK0538", "159870"),
    ("周期", "光伏设备", "BK1031", "515790"),
    ("周期", "电池", "BK1033", "159755"),
    ("周期", "新能源车", "ETF515030", "515030"),
    ("周期", "电力", "BK0428", "159611"),
    ("周期", "油气开采", "BK1276", "159697"),
    ("金融", "银行", "BK0475", "512800"),
    ("金融", "证券", "BK0473", "512880"),
    ("金融", "保险", "BK0474", "512070"),
    ("医药", "化学制药", "BK0465", "512010"),
    ("医药", "中药", "BK1040", "159647"),
    ("医药", "生物制品", "BK1044", "512290"),
    ("医药", "医疗器械", "BK1041", "562600"),
    ("医药", "医疗服务", "BK0727", "512170"),
    ("制造", "乘用车", "BK1262", "516110"),
    ("制造", "汽车零部件", "BK0481", "159565"),
    ("制造", "工程机械", "BK0739", "515970"),
    ("制造", "航空装备", "BK1231", "512660"),
    ("制造", "航天装备", "BK1232", "512660"),
    ("制造", "军工电子", "BK1233", "512660"),
    ("制造", "养殖业", "BK1259", "159865"),
    ("制造", "环境治理", "BK1235", "512580"),
    ("基准", "沪深300", "ETF510300", "510300"),
)

_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}


def last_complete_session(now: datetime) -> date:
    """最近一个已经收盘的周五。周五 16:00 及之后算当天。"""
    if now.weekday() == 4 and (now.hour, now.minute) >= (16, 0):
        return now.date()
    delta = (now.weekday() - 4) % 7
    if delta == 0:
        delta = 7
    return now.date() - timedelta(days=delta)


def quarter_ends(latest: str, count: int = 3) -> list[str]:
    """从最近一个报告期往前取若干个季末。"""
    year, month, _day = (int(part) for part in latest.split("-"))
    ends = {3: 31, 6: 30, 9: 30, 12: 31}
    if month not in ends:
        month = (month - 1) // 3 * 3
        if month == 0:
            month = 12
            year -= 1
    found: list[str] = []
    for _ in range(count):
        found.append(f"{year:04d}-{month:02d}-{ends[month]:02d}")
        month -= 3
        if month <= 0:
            month += 12
            year -= 1
    found.reverse()
    return found


def classify_earnings(
    profits: list[float | None],
    revenues: list[float | None],
    samples: int,
) -> str:
    """按最近三期归母净利同比中位数判断增速状态。

    拐头：连续两期改善，且每期至少 3 个百分点，同时营收同比没有变差。
    扩张：最近两期都高于 15。扩张放缓：仍为正但较上一期下滑超过 3 个百分点。
    """
    if samples < 5 or len(profits) < 3 or profits[-1] is None:
        return "无数据"
    first, second, latest = profits[-3], profits[-2], profits[-1]
    rev_prev = revenues[-2] if len(revenues) >= 2 else None
    rev_now = revenues[-1] if revenues else None
    turned = (
        first is not None
        and second is not None
        and latest is not None
        and (second - first) >= 3
        and (latest - second) >= 3
        and rev_prev is not None
        and rev_now is not None
        and rev_now >= rev_prev
    )
    if turned:
        return "拐头"
    if latest is not None and latest > 15 and (second is None or second > 15):
        return "扩张"
    if second is not None and latest is not None and second > 0 and latest > 0 and latest < second - 3:
        return "扩张放缓"
    if latest is not None and latest < 0:
        return "收缩"
    return "未确认"


def classify_price(closes: list[float]) -> tuple[str, dict[str, float | None]]:
    """用周线前复权收盘给出价格状态和各档涨跌幅。涨跌幅单位是百分数。"""
    metrics: dict[str, float | None] = {
        "ret_4w": _return(closes, 4),
        "ret_13w": _return(closes, 13),
        "ret_26w": _return(closes, 26),
        "week_std": None,
        "off_high": None,
        "off_low": None,
        "low_weeks": None,
        "up_share": None,
    }
    if len(closes) < 14:
        return "无行情", metrics
    recent = closes[-14:]
    weekly = [(recent[i] / recent[i - 1] - 1) * 100 for i in range(1, len(recent)) if recent[i - 1] > 0]
    if len(weekly) >= 2:
        metrics["week_std"] = statistics.pstdev(weekly)
        metrics["up_share"] = sum(1 for item in weekly if item > 0) / len(weekly) * 100
    high_window = closes[-26:] if len(closes) >= 26 else closes
    low_window = closes[-40:] if len(closes) >= 40 else closes
    high = max(high_window)
    low = min(low_window)
    if high > 0:
        metrics["off_high"] = (closes[-1] / high - 1) * 100
    if low > 0:
        metrics["off_low"] = (closes[-1] / low - 1) * 100
        metrics["low_weeks"] = float(len(low_window) - 1 - low_window.index(low))
    state = _price_state(closes, metrics)
    return state, metrics


def classify_signal(price_state: str, earn_state: str) -> str:
    if price_state == "过热":
        return "过热"
    if price_state == "走弱" and earn_state == "收缩":
        return "走弱"
    if price_state == "定投" and earn_state in {"拐头", "扩张"}:
        return "共振定投"
    if price_state in {"定投", "抬升"} and earn_state in {"收缩", "扩张放缓", "未确认", "无数据"}:
        return "价格先行"
    if earn_state in {"拐头", "扩张"} and price_state in {"下跌", "走弱", "反弹", "横盘", "无行情"}:
        return "等价格企稳"
    if price_state == "走弱":
        return "走弱"
    return "观察"


def render_report(
    day: str,
    price_asof: str,
    earnings_asof: str,
    quarters: list[str],
    rows: list[dict[str, Any]],
    *,
    earnings_cached: bool,
) -> str:
    ordered = sorted(rows, key=lambda row: (_group_index(str(row.get("group") or "")), str(row.get("board") or ""), str(row.get("name") or "")))
    lines = [
        f"STOCKAPP_ETF {REPORT_VERSION}",
        f"date: {day}",
        f"price_asof: {price_asof}",
        f"earnings_asof: {earnings_asof}",
        f"earnings_quarters: {','.join(quarters)}",
        "earnings_kind: 累计同比",
        "price_source: ETF周线前复权",
        "earnings_source: 东财行业财报",
        f"earnings_cached: {1 if earnings_cached else 0}",
        "unit: percent",
        "count_fields: low_weeks|samples",
        "ratio_fields: pe",
        "price_states: 定投|抬升|过热|走弱|反弹|下跌|横盘|无行情",
        "earn_states: 拐头|扩张|扩张放缓|收缩|未确认|无数据",
        "signals: 共振定投|价格先行|等价格企稳|观察|过热|走弱",
        "legend: 拐头=归母净利同比连续两期各改善至少3个百分点且营收同比没有变差；扩张=最近两期归母净利同比都高于15；共振定投=价格定投且盈利拐头或扩张；同一板块代码的多行共用财报",
        f"rows: {len(ordered)}",
        f"fields: {'|'.join(FIELDS)}",
    ]
    for row in ordered:
        lines.append(_row_line(row))
    lines.extend(["END_STOCKAPP_ETF", "", DISCLAIMER])
    return "\n".join(lines)


def compose(now: datetime | None = None) -> str:
    """拉行情和财报，拼出邮件正文。不发送。"""
    store.init_db()
    moment = now or store.today_shanghai()
    session = last_complete_session(moment)
    quarters, earnings, cached = load_earnings(moment)
    closes = fetch_prices(session)
    pes = fetch_pe()
    rows = [_industry_row(item, earnings, closes, pes, quarters) for item in INDUSTRIES]
    return render_report(
        moment.strftime("%Y-%m-%d"),
        session.isoformat(),
        quarters[-1] if quarters else "",
        quarters,
        rows,
        earnings_cached=cached,
    )


def publish() -> dict[str, object]:
    """每个交易日一封。只走邮箱，失败时留在未发送队列里等下一轮再试。"""
    store.init_db()
    day = store.now_iso()[:10]
    body = compose()
    return notify.push(
        [{"kind": "etf", "title": "ETF行业报告", "body": body, "dedupe_key": f"etf:{day}"}],
        immediate=True,
    )


def load_earnings(now: datetime) -> tuple[list[str], dict[str, Any], bool]:
    cache = _read_cache()
    latest = _probe_latest() or str(cache.get("earnings_asof") or "2026-09-30")
    quarters = quarter_ends(latest)
    boards = cache.get("boards") if isinstance(cache.get("boards"), dict) else {}
    wanted = _earnings_boards()
    fetched_at = _parse_stamp(str(cache.get("fetched_at") or ""), now)
    fresh = (
        str(cache.get("earnings_asof") or "") == latest
        and fetched_at is not None
        and now - fetched_at < timedelta(days=CACHE_DAYS)
        and all(board in boards for board in wanted)
    )
    if fresh:
        return quarters, boards, True
    merged = _fetch_earnings(quarters, boards)
    _write_cache({"earnings_asof": latest, "fetched_at": now.strftime("%Y-%m-%d %H:%M:%S"), "boards": merged})
    return quarters, merged, False


def fetch_prices(session: date) -> dict[str, list[float]]:
    cutoff = session.isoformat()
    codes = sorted({etf for *_rest, etf in INDUSTRIES if etf})
    found: dict[str, list[float]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for code, closes in pool.map(lambda code: (code, _fetch_weeks(code, cutoff)), codes):
            if closes:
                found[code] = closes
            else:
                log.warning("ETF 周线没有数据 %s", code)
    return found


def fetch_pe() -> dict[str, float]:
    hosts = (
        "https://82.push2.eastmoney.com/api/qt/clist/get",
        "https://push2.eastmoney.com/api/qt/clist/get",
        "https://push2delay.eastmoney.com/api/qt/clist/get",
    )
    for attempt in range(2):
        for url in hosts:
            found = _fetch_pe_from(url)
            if found:
                return found
            time.sleep(0.4 + attempt)
    return {}


def _fetch_pe_from(url: str) -> dict[str, float]:
    found: dict[str, float] = {}
    try:
        with httpx.Client(headers=_HEADERS, timeout=20, follow_redirects=True) as client:
            for page in range(1, 8):
                params = {
                    "pn": str(page),
                    "pz": "100",
                    "po": "1",
                    "np": "1",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f12",
                    "fs": "m:90+t:2+f:!50",
                    "fields": "f12,f9",
                    "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                }
                payload = client.get(url, params=params).json()
                diff = ((payload.get("data") or {}).get("diff")) or []
                for item in diff:
                    value = _num(item.get("f9"))
                    code = str(item.get("f12") or "")
                    if code and value is not None and value > 0:
                        found[code] = value
                if len(diff) < 100:
                    break
    except Exception as exc:  # noqa: BLE001
        log.warning("行业市盈率下载失败 %s：%s", url, exc)
        return {}
    return found


def _industry_row(
    item: tuple[str, str, str, str],
    earnings: dict[str, Any],
    closes: dict[str, list[float]],
    pes: dict[str, float],
    quarters: list[str],
) -> dict[str, Any]:
    group, name, board, etf = item
    series = closes.get(etf) or []
    price_state, metrics = classify_price(series)
    snapshots = earnings.get(board) if board.startswith("BK") else None
    profits = [_snapshot_value(snapshots, quarter, "profit") for quarter in quarters]
    revenues = [_snapshot_value(snapshots, quarter, "rev") for quarter in quarters]
    latest = _snapshot(snapshots, quarters[-1]) if quarters else {}
    samples = int(latest.get("samples") or 0)
    earn_state = classify_earnings(profits, revenues, samples)
    row: dict[str, Any] = {
        "board": board,
        "name": name,
        "group": group,
        "etf": etf,
        "price_state": price_state,
        "earn_state": earn_state,
        "signal": classify_signal(price_state, earn_state),
        "pe": pes.get(board),
        "rev_q1": revenues[0] if len(revenues) > 0 else None,
        "rev_h1": revenues[1] if len(revenues) > 1 else None,
        "rev_q3": revenues[2] if len(revenues) > 2 else None,
        "profit_q1": profits[0] if len(profits) > 0 else None,
        "profit_h1": profits[1] if len(profits) > 1 else None,
        "profit_q3": profits[2] if len(profits) > 2 else None,
        "breadth": latest.get("breadth"),
        "profit_weighted": latest.get("weighted"),
        "samples": samples if samples else None,
    }
    row.update(metrics)
    return row


def _price_state(closes: list[float], metrics: dict[str, float | None]) -> str:
    ret_4w = metrics.get("ret_4w")
    ret_13w = metrics.get("ret_13w")
    if ret_4w is not None and ret_4w > 15:
        return "过热"
    if _is_dca(closes, metrics):
        return "定投"
    if ret_13w is not None and ret_13w <= -8 and (ret_4w is None or ret_4w < 2):
        return "走弱"
    if ret_4w is not None and ret_13w is not None and ret_4w >= 5 and ret_13w < 0:
        return "反弹"
    week_std = metrics.get("week_std")
    if ret_13w is not None and ret_13w > 0 and (ret_4w is None or ret_4w > -2) and (week_std is None or week_std <= 4.5):
        return "抬升"
    if ret_13w is not None and ret_13w < -3:
        return "下跌"
    return "横盘"


def _is_dca(closes: list[float], metrics: dict[str, float | None]) -> bool:
    if len(closes) < 40:
        return False
    window = closes[-40:]
    low = min(window)
    if low <= 0:
        return False
    low_at = window.index(low)
    weeks_ago = len(window) - 1 - low_at
    if not 8 <= weeks_ago <= 30:
        return False
    before = window[: low_at + 1]
    if len(before) < 2 or max(before) <= 0:
        return False
    if min(before) / max(before) - 1 > -0.12:
        return False
    gain = closes[-1] / low - 1
    if not 0.05 <= gain <= 0.22:
        return False
    ret_4w = metrics.get("ret_4w")
    ret_13w = metrics.get("ret_13w")
    week_std = metrics.get("week_std")
    up_share = metrics.get("up_share")
    if ret_4w is None or ret_13w is None or week_std is None or up_share is None:
        return False
    return -2 <= ret_4w <= 8 and ret_13w > 0 and week_std <= 3.5 and up_share >= 55


def _return(closes: list[float], weeks: int) -> float | None:
    if len(closes) <= weeks:
        return None
    base = closes[-1 - weeks]
    if base <= 0:
        return None
    return (closes[-1] / base - 1) * 100


def _fetch_weeks(code: str, cutoff: str) -> list[float]:
    symbol = ("sh" if code.startswith(("5", "6", "9")) else "sz") + code
    url = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
    params = {"param": f"{symbol},week,,,120,qfq"}
    try:
        with httpx.Client(headers=_HEADERS, timeout=20, follow_redirects=True) as client:
            payload = client.get(url, params=params).json()
    except Exception as exc:  # noqa: BLE001
        log.warning("ETF 周线下载失败 %s：%s", code, exc)
        return []
    node = (payload.get("data") or {}).get(symbol) or {}
    bars = node.get("qfqweek") or node.get("week") or []
    closes: list[float] = []
    for bar in bars:
        if not isinstance(bar, (list, tuple)) or len(bar) < 3:
            continue
        stamp = str(bar[0])[:10]
        if stamp > cutoff:
            continue
        price = _num(bar[2])
        if price is not None and price > 0:
            closes.append(price)
    return closes


def _fetch_earnings(quarters: list[str], previous: dict[str, Any]) -> dict[str, Any]:
    merged = dict(previous)
    boards = _earnings_boards()
    with httpx.Client(headers=_HEADERS, timeout=30, follow_redirects=True) as client:
        for board in boards:
            snapshots: dict[str, Any] = {}
            failed = False
            for quarter in quarters:
                try:
                    snapshots[quarter] = _summarize(_fetch_board_rows(client, board, quarter))
                except Exception as exc:  # noqa: BLE001
                    log.warning("行业财报下载失败 %s %s：%s", board, quarter, exc)
                    failed = True
                    break
            if failed:
                continue
            merged[board] = snapshots
    return merged


def _fetch_board_rows(client: httpx.Client, board: str, quarter: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    page = 1
    while page <= 6:
        params = {
            "sortColumns": "SECURITY_CODE",
            "sortTypes": "1",
            "pageSize": "500",
            "pageNumber": str(page),
            "reportName": "RPT_LICO_FN_CPD",
            "columns": "SECURITY_CODE,YSTZ,SJLTZ,TOTAL_OPERATE_INCOME,PARENT_NETPROFIT",
            "filter": f'(BOARD_CODE="{board}")(REPORTDATE=\'{quarter}\')',
            "source": "WEB",
            "client": "WEB",
        }
        payload = client.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params=params).json()
        if not payload.get("success"):
            return rows
        result = payload.get("result") or {}
        chunk = result.get("data") or []
        rows.extend(chunk)
        total = int(result.get("count") or len(rows))
        if len(rows) >= total or not chunk:
            break
        page += 1
    return rows


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    revenues: list[float] = []
    profits: list[float] = []
    profit_pairs: list[tuple[float, float]] = []
    for row in rows:
        revenue_growth = _num(row.get("YSTZ"))
        profit_growth = _num(row.get("SJLTZ"))
        profit = _num(row.get("PARENT_NETPROFIT"))
        if revenue_growth is not None and -90 < revenue_growth < 500:
            revenues.append(revenue_growth)
        if profit_growth is not None and -90 < profit_growth < 500:
            profits.append(profit_growth)
            if profit is not None and profit > 0:
                profit_pairs.append((profit, profit_growth))
    return {
        "rev": _median(revenues),
        "profit": _median(profits),
        "breadth": (sum(1 for item in profits if item > 0) / len(profits) * 100) if profits else None,
        "weighted": _weighted(profit_pairs),
        "samples": len(profits),
    }


def _probe_latest() -> str:
    params = {
        "sortColumns": "REPORTDATE",
        "sortTypes": "-1",
        "pageSize": "1",
        "pageNumber": "1",
        "reportName": "RPT_LICO_FN_CPD",
        "columns": "REPORTDATE",
        "filter": f'(BOARD_CODE="{PROBE_BOARD}")',
        "source": "WEB",
        "client": "WEB",
    }
    try:
        with httpx.Client(headers=_HEADERS, timeout=20, follow_redirects=True) as client:
            payload = client.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params=params).json()
    except Exception as exc:  # noqa: BLE001
        log.warning("最新财报期探测失败：%s", exc)
        return ""
    rows = ((payload.get("result") or {}).get("data")) or []
    if not rows:
        return ""
    stamp = str(rows[0].get("REPORTDATE") or "")[:10]
    return stamp if len(stamp) == 10 else ""


def _weighted(pairs: list[tuple[float, float]]) -> float | None:
    total = 0.0
    base = 0.0
    for value, growth in pairs:
        total += value
        base += value / (1 + growth / 100)
    if base <= 0:
        return None
    return (total / base - 1) * 100


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _snapshot(snapshots: Any, quarter: str) -> dict[str, Any]:
    if not isinstance(snapshots, dict):
        return {}
    found = snapshots.get(quarter)
    return found if isinstance(found, dict) else {}


def _snapshot_value(snapshots: Any, quarter: str, key: str) -> float | None:
    return _num(_snapshot(snapshots, quarter).get(key))


def _earnings_boards() -> list[str]:
    return sorted({board for _group, _name, board, _etf in INDUSTRIES if board.startswith("BK")})


def _read_cache() -> dict[str, Any]:
    raw = store.get_meta(CACHE_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(payload: dict[str, Any]) -> None:
    store.set_meta(CACHE_KEY, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def _parse_stamp(value: str, moment: datetime) -> datetime | None:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if moment.tzinfo is not None:
        return parsed.replace(tzinfo=moment.tzinfo)
    return parsed


def _row_line(row: dict[str, Any]) -> str:
    cells: list[str] = []
    for field in FIELDS:
        value = row.get(field)
        if field in COUNT_FIELDS:
            cells.append("" if value in (None, "") else str(int(float(value))))
        elif field in RATIO_FIELDS or field in {
            "ret_4w",
            "ret_13w",
            "ret_26w",
            "week_std",
            "off_high",
            "off_low",
            "up_share",
            "rev_q1",
            "rev_h1",
            "rev_q3",
            "profit_q1",
            "profit_h1",
            "profit_q3",
            "breadth",
            "profit_weighted",
        }:
            cells.append("" if _num(value) is None else f"{float(value):.1f}")
        else:
            cells.append(str(value or "").replace("|", " ").replace("\n", " ").strip())
    return "|".join(cells)


def _group_index(group: str) -> int:
    try:
        return GROUPS.index(group)
    except ValueError:
        return len(GROUPS)


def _num(value: Any) -> float | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number
