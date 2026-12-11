"""前夜赛道日报。APP 只解析 STOCKAPP_EARLY 与 END_STOCKAPP_EARLY 之间的行。

阶段只看上市公司整体营收同比，不估计细分环节，也不给未来两年的增速区间。
送样、定点和良率不在这份数据里。氧化镓没有单独的上市收入主体，所以不单列公司。
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import httpx

from app.apattern import notify, store
from app.apattern.industry_report import _fetch_weeks, _num, classify_price, last_complete_session
from app.apattern.rules import DISCLAIMER

log = logging.getLogger("apattern")

REPORT_VERSION = "v1"
CACHE_KEY = "early_earnings"
CACHE_DAYS = 6
PROBE_CODE = "600183"

THEMES = ("光组件", "高频材料", "封装材料", "功率器件", "内存接口", "机器人执行")
STAGES = ("拐点", "前夜", "刚加速", "观察", "低迷", "已高增", "已爆发", "无数据")
FIELDS = (
    "theme",
    "role",
    "code",
    "name",
    "stage",
    "signal",
    "price_state",
    "rev_y1",
    "rev_y2",
    "rev_y3",
    "rev_latest",
    "income_yi",
    "ret_4w",
    "ret_13w",
    "ret_26w",
    "week_std",
    "note",
)
PERCENT_FIELDS = {"rev_y1", "rev_y2", "rev_y3", "rev_latest", "ret_4w", "ret_13w", "ret_26w", "week_std"}

# 主题、角色、代码、名称、说明。对照用来认出已经离开前夜的样子。
WATCH: tuple[tuple[str, str, str, str, str], ...] = (
    ("光组件", "对照", "300308", "中际旭创", "光模块整机"),
    ("光组件", "对照", "300394", "天孚通信", "光器件，公司收入已连续高增"),
    ("光组件", "跟踪", "688205", "德科立", "传输设备，公司整体仍是低增"),
    ("光组件", "跟踪", "688167", "炬光科技", "激光光学"),
    ("光组件", "跟踪", "000988", "华工科技", "光模块只占公司一部分"),
    ("光组件", "跟踪", "300757", "罗博特科", "光模块设备，订单波动大"),
    ("高频材料", "跟踪", "603186", "华正新材", "覆铜板"),
    ("高频材料", "跟踪", "300936", "中英科技", "高频覆铜板，收入基数小"),
    ("高频材料", "跟踪", "600183", "生益科技", "覆铜板龙头"),
    ("高频材料", "跟踪", "688519", "南亚新材", "覆铜板"),
    ("高频材料", "跟踪", "300395", "菲利华", "石英纤维材料"),
    ("封装材料", "跟踪", "688020", "方邦股份", "载板铜箔，连续数年收入平"),
    ("封装材料", "跟踪", "002436", "兴森科技", "印制电路和载板"),
    ("封装材料", "跟踪", "600552", "凯盛科技", "玻璃加工，不是已确认的玻璃载板收入"),
    ("封装材料", "跟踪", "603773", "沃格光电", "玻璃精加工"),
    ("功率器件", "跟踪", "688396", "华润微", "功率器件整体，数据中心氮化镓只是其中一块"),
    ("功率器件", "跟踪", "600460", "士兰微", "功率器件整体"),
    ("功率器件", "跟踪", "605111", "新洁能", "MOSFET"),
    ("功率器件", "跟踪", "300373", "扬杰科技", "功率器件"),
    ("功率器件", "跟踪", "688261", "东微半导", "功率器件"),
    ("功率器件", "跟踪", "600703", "三安光电", "化合物半导体整体"),
    ("内存接口", "跟踪", "688008", "澜起科技", "内存接口芯片"),
    ("内存接口", "跟踪", "688123", "聚辰股份", "内存接口配套"),
    ("机器人执行", "跟踪", "603728", "鸣志电器", "步进电机"),
    ("机器人执行", "跟踪", "688160", "步科股份", "伺服"),
    ("机器人执行", "跟踪", "603662", "柯力传感", "力传感器"),
    ("机器人执行", "跟踪", "300503", "昊志机电", "主轴和转台"),
    ("机器人执行", "跟踪", "002979", "雷赛智能", "运动控制"),
    ("机器人执行", "跟踪", "300660", "江苏雷利", "微电机"),
    ("机器人执行", "跟踪", "002050", "三花智控", "收入主体是汽车热管理"),
    ("机器人执行", "对照", "688017", "绿的谐波", "减速器"),
)

_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/bbsj/"}


def report_slots(latest: str) -> tuple[list[str], str]:
    """最近一个报告期，以及它前面三个完整年报。"""
    year = int(latest[:4])
    month = int(latest[5:7])
    end_year = year if month == 12 else year - 1
    annuals = [f"{end_year - 2}-12-31", f"{end_year - 1}-12-31", f"{end_year}-12-31"]
    return annuals, latest[:10]


def classify_stage(
    _oldest: float | None,
    prior: float | None,
    annual: float | None,
    latest: float | None,
) -> str:
    """用近三年年报营收同比和最新报告判断公司还在不在前夜。

    前夜：前两年都低于 15，最新报告仍低于 18。
    拐点：低增之后抬到 15 至 30，还没连续高增。
    刚加速：最新报告越过 30，而前一年还没有高增。
    已爆发：连续两年都不低于 40。已高增：最新两个报告已经处在高增。
    """
    if prior is None or annual is None or latest is None:
        return "无数据"
    if prior >= 40 and annual >= 40:
        return "已爆发"
    if annual >= 50 and latest >= 30:
        return "已爆发"
    if annual >= 40 and latest >= 35:
        return "已高增"
    if latest >= 40 and annual >= 25:
        return "已高增"
    if annual < 25 and latest >= 30 and (latest - annual) >= 10:
        return "刚加速"
    if prior < 20 and annual >= 30 and latest >= 25:
        return "刚加速"
    if prior < 15 and 18 <= annual < 35 and 18 <= latest < 40:
        return "拐点"
    if annual < 18 and 15 <= latest < 30 and (latest - annual) >= 6:
        return "拐点"
    if latest < 0 and annual < 25:
        return "低迷"
    if prior < 15 and annual < 15 and latest < 18:
        return "前夜"
    if annual < 18 and latest < 18 and prior < 25:
        return "前夜"
    return "观察"


def classify_signal(stage: str, price_state: str) -> str:
    if stage in {"已爆发", "已高增"}:
        return "已离开前夜"
    if stage == "刚加速":
        return "增速已起"
    if stage == "拐点":
        return "拐点可跟踪"
    if stage == "前夜" and price_state in {"定投", "抬升", "过热"}:
        return "价格先行"
    if stage == "前夜":
        return "仍在前夜"
    if stage == "低迷":
        return "收入仍弱"
    return "继续观察"


def render_report(
    day: str,
    price_asof: str,
    annuals: list[str],
    latest: str,
    rows: list[dict[str, Any]],
    *,
    earnings_cached: bool,
) -> str:
    ordered = sorted(rows, key=_sort_key)
    lines = [
        f"STOCKAPP_EARLY {REPORT_VERSION}",
        f"date: {day}",
        f"price_asof: {price_asof}",
        f"annual_reports: {','.join(annuals)}",
        f"latest_report: {latest}",
        "earnings_kind: 营收同比",
        "latest_kind: 最新报告累计营收同比",
        "income_unit: 亿元",
        "income_span: 最新报告期累计收入，三季报不是全年",
        "price_source: 周线前复权",
        f"earnings_cached: {1 if earnings_cached else 0}",
        "unit: percent",
        f"stages: {'|'.join(STAGES)}",
        "signals: 仍在前夜|价格先行|拐点可跟踪|增速已起|已离开前夜|收入仍弱|继续观察",
        "legend: 前夜=前两年营收同比都低于15且最新报告仍低于18；拐点=低增之后抬到15至30；刚加速=最新报告越过30且前一年还没高增；已爆发=连续两年不低于40。数字是公司整体收入，不是细分环节。送样、定点和良率不在本表",
        "missing: 氧化镓没有单独上市收入主体",
        f"theme_summary: {_theme_summary(ordered)}",
        f"rows: {len(ordered)}",
        f"fields: {'|'.join(FIELDS)}",
    ]
    for row in ordered:
        lines.append(_row_line(row))
    lines.extend(["END_STOCKAPP_EARLY", "", DISCLAIMER])
    return "\n".join(lines)


def compose(now: datetime | None = None) -> str:
    """拉公司营收和周线，拼出邮件正文。不发送。"""
    store.init_db()
    moment = now or store.today_shanghai()
    session = last_complete_session(moment)
    annuals, latest, earnings, cached = load_earnings(moment)
    closes = _fetch_prices(session)
    rows = [_watch_row(item, earnings, closes, annuals, latest) for item in WATCH]
    return render_report(
        moment.strftime("%Y-%m-%d"),
        session.isoformat(),
        annuals,
        latest,
        rows,
        earnings_cached=cached,
    )


def publish() -> dict[str, object]:
    """每个交易日一封。只走邮箱。"""
    store.init_db()
    day = store.now_iso()[:10]
    body = compose()
    return notify.push(
        [{"kind": "early", "title": "前夜赛道报告", "body": body, "dedupe_key": f"early:{day}"}],
        immediate=True,
    )


def load_earnings(now: datetime) -> tuple[list[str], str, dict[str, Any], bool]:
    cache = _read_cache()
    latest = _probe_latest() or str(cache.get("latest_report") or "2026-09-30")
    annuals, latest = report_slots(latest)
    codes = cache.get("codes") if isinstance(cache.get("codes"), dict) else {}
    wanted = [item[2] for item in WATCH]
    fetched_at = _parse_stamp(str(cache.get("fetched_at") or ""), now)
    fresh = (
        str(cache.get("latest_report") or "") == latest
        and fetched_at is not None
        and now - fetched_at < timedelta(days=CACHE_DAYS)
        and all(code in codes for code in wanted)
    )
    if fresh:
        return annuals, latest, codes, True
    merged = _fetch_companies(codes)
    _write_cache(
        {
            "latest_report": latest,
            "annuals": annuals,
            "fetched_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "codes": merged,
        }
    )
    return annuals, latest, merged, False


def _watch_row(
    item: tuple[str, str, str, str, str],
    earnings: dict[str, Any],
    closes: dict[str, list[float]],
    annuals: list[str],
    latest: str,
) -> dict[str, Any]:
    theme, role, code, name, note = item
    series = earnings.get(code) if isinstance(earnings.get(code), dict) else {}
    values = [_snapshot_rev(series, day) for day in annuals]
    latest_rev = _snapshot_rev(series, latest)
    income = _snapshot_income(series, latest)
    stage = classify_stage(values[0] if values else None, values[1] if len(values) > 1 else None, values[2] if len(values) > 2 else None, latest_rev)
    price_state, metrics = classify_price(closes.get(code) or [])
    return {
        "theme": theme,
        "role": role,
        "code": code,
        "name": name,
        "stage": stage,
        "signal": classify_signal(stage, price_state),
        "price_state": price_state,
        "rev_y1": values[0] if values else None,
        "rev_y2": values[1] if len(values) > 1 else None,
        "rev_y3": values[2] if len(values) > 2 else None,
        "rev_latest": latest_rev,
        "income_yi": None if income is None else income / 1e8,
        "ret_4w": metrics.get("ret_4w"),
        "ret_13w": metrics.get("ret_13w"),
        "ret_26w": metrics.get("ret_26w"),
        "week_std": metrics.get("week_std"),
        "note": note,
    }


def _fetch_prices(session) -> dict[str, list[float]]:
    cutoff = session.isoformat()
    codes = [item[2] for item in WATCH]
    found: dict[str, list[float]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for code, closes in pool.map(lambda code: (code, _fetch_weeks(code, cutoff)), codes):
            if closes:
                found[code] = closes
    return found


def _fetch_companies(previous: dict[str, Any]) -> dict[str, Any]:
    merged = dict(previous)
    codes = [item[2] for item in WATCH]

    def one(code: str) -> tuple[str, dict[str, Any] | None]:
        try:
            return code, _fetch_company(code)
        except Exception as exc:  # noqa: BLE001
            log.warning("公司营收下载失败 %s：%s", code, exc)
            return code, None

    with ThreadPoolExecutor(max_workers=6) as pool:
        for code, payload in pool.map(one, codes):
            if payload:
                merged[code] = payload
    return merged


def _fetch_company(code: str) -> dict[str, Any]:
    params = {
        "sortColumns": "REPORTDATE",
        "sortTypes": "-1",
        "pageSize": "24",
        "pageNumber": "1",
        "reportName": "RPT_LICO_FN_CPD",
        "columns": "REPORTDATE,YSTZ,TOTAL_OPERATE_INCOME",
        "filter": f'(SECURITY_CODE="{code}")',
        "source": "WEB",
        "client": "WEB",
    }
    with httpx.Client(headers=_HEADERS, timeout=30, follow_redirects=True) as client:
        payload = client.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params=params).json()
    rows = ((payload.get("result") or {}).get("data")) or []
    found: dict[str, Any] = {}
    for row in rows:
        day = str(row.get("REPORTDATE") or "")[:10]
        if len(day) != 10:
            continue
        found[day] = {"rev": _num(row.get("YSTZ")), "income": _num(row.get("TOTAL_OPERATE_INCOME"))}
    return found


def _probe_latest() -> str:
    params = {
        "sortColumns": "REPORTDATE",
        "sortTypes": "-1",
        "pageSize": "1",
        "pageNumber": "1",
        "reportName": "RPT_LICO_FN_CPD",
        "columns": "REPORTDATE",
        "filter": f'(SECURITY_CODE="{PROBE_CODE}")',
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


def _theme_summary(rows: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for theme in THEMES:
        members = [row for row in rows if row.get("theme") == theme and row.get("role") == "跟踪"]
        counts: dict[str, int] = {}
        for row in members:
            stage = str(row.get("stage") or "无数据")
            counts[stage] = counts.get(stage, 0) + 1
        bits = [f"{stage}{counts[stage]}" for stage in STAGES if counts.get(stage)]
        parts.append(f"{theme}=" + ",".join(bits))
    return ";".join(parts)


def _sort_key(row: dict[str, Any]) -> tuple[int, int, int, str]:
    theme = str(row.get("theme") or "")
    try:
        theme_at = THEMES.index(theme)
    except ValueError:
        theme_at = len(THEMES)
    role_at = 0 if row.get("role") == "跟踪" else 1
    stage = str(row.get("stage") or "")
    try:
        stage_at = STAGES.index(stage)
    except ValueError:
        stage_at = len(STAGES)
    return theme_at, role_at, stage_at, str(row.get("code") or "")


def _row_line(row: dict[str, Any]) -> str:
    cells: list[str] = []
    for field in FIELDS:
        value = row.get(field)
        if field in PERCENT_FIELDS or field == "income_yi":
            number = _num(value)
            cells.append("" if number is None else f"{number:.1f}")
        else:
            cells.append(str(value or "").replace("|", " ").replace("\n", " ").strip())
    return "|".join(cells)


def _snapshot_rev(series: Any, day: str) -> float | None:
    if not isinstance(series, dict):
        return None
    item = series.get(day)
    if not isinstance(item, dict):
        return None
    return _num(item.get("rev"))


def _snapshot_income(series: Any, day: str) -> float | None:
    if not isinstance(series, dict):
        return None
    item = series.get(day)
    if not isinstance(item, dict):
        return None
    return _num(item.get("income"))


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
