#!/usr/bin/env python3
"""持仓与走势：手机端本地应用。

在本目录运行:
    python3 app.py

电脑打开 http://127.0.0.1:8765
手机与电脑同一网络时，打开终端里打印的局域网地址，可添加到主屏幕。

数据来自东方财富公开接口，缓存在 data/。强制重拉:
    python3 app.py --refresh
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import statistics
import struct
import threading
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
RAW = DATA / "raw"
DASHBOARD = DATA / "dashboard.json"

UA = (
    "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36"
)

# 宽基、科创创业、主题。market 是东方财富 secid 的市场号，取不到时会换市场重试。
CATALOG = [
    {"id": "sse50", "group": "宽基", "name": "上证50", "code": "000016", "market": "1", "expect": "上证50"},
    {"id": "csi300", "group": "宽基", "name": "沪深300", "code": "000300", "market": "1", "expect": "沪深300"},
    {"id": "csi500", "group": "宽基", "name": "中证500", "code": "000905", "market": "1", "expect": "中证500"},
    {"id": "csi1000", "group": "宽基", "name": "中证1000", "code": "000852", "market": "1", "expect": "中证1000"},
    {"id": "star50", "group": "科创创业", "name": "科创50", "code": "000688", "market": "1", "expect": "科创50"},
    {"id": "star100", "group": "科创创业", "name": "科创100", "code": "000698", "market": "1", "expect": "科创100"},
    {"id": "chinext", "group": "科创创业", "name": "创业板指", "code": "399006", "market": "0", "expect": "创业板"},
    {"id": "chinext50", "group": "科创创业", "name": "创业板50", "code": "399673", "market": "0", "expect": "创业板50"},
    {"id": "satellite", "group": "主题", "name": "卫星", "code": "980018", "market": "0", "expect": "卫星", "index_name": "卫星通信"},
    {"id": "satellite2", "group": "主题", "name": "卫星产业", "code": "931594", "market": "2", "expect": "卫星", "index_name": "卫星产业"},
    {"id": "semi", "group": "主题", "name": "半导体设备", "code": "931743", "market": "2", "expect": "半导体", "index_name": "半导体材料设备"},
    {"id": "comm", "group": "主题", "name": "通信", "code": "931160", "market": "2", "expect": "通信", "index_name": "通信设备"},
    {"id": "robot", "group": "主题", "name": "机器人", "code": "980022", "market": "0", "expect": "机器人", "index_name": "机器人产业"},
    {"id": "property", "group": "主题", "name": "地产", "code": "931775", "market": "2", "expect": "房地产", "index_name": "房地产"},
    {"id": "food", "group": "主题", "name": "食品饮料", "code": "930653", "market": "2", "expect": "食品", "index_name": "CS食品饮"},
]

QUARTERS = []
for _year in range(2023, 2027):
    for _md in ("03-31", "06-30", "09-30", "12-31"):
        _d = f"{_year}-{_md}"
        if _d <= "2026-09-30":
            QUARTERS.append(_d)

STATE_LOCK = threading.Lock()
BUILD_LOCK = threading.Lock()
STATE = {
    "refreshing": False,
    "progress": 0,
    "message": "还没有数据",
    "error": "",
    "updated": None,
}


def log(msg: str) -> None:
    print(msg, flush=True)


def set_state(**kwargs) -> None:
    with STATE_LOCK:
        STATE.update(kwargs)


def get_state() -> dict:
    with STATE_LOCK:
        return dict(STATE)


def write_icon(path: Path) -> None:
    size = 128
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            dx, dy = x - 64, y - 64
            if dx * dx + dy * dy > 60 * 60:
                raw += b"\x0c\x10\x14"
                continue
            r, g, b = 18, 32, 28
            # 一条向上的折线，代表走势
            points = [(30, 86), (50, 70), (68, 76), (98, 40)]
            for i in range(len(points) - 1):
                x1, y1 = points[i]
                x2, y2 = points[i + 1]
                vx, vy = x2 - x1, y2 - y1
                length = (vx * vx + vy * vy) ** 0.5 or 1
                t = max(0, min(1, ((x - x1) * vx + (y - y1) * vy) / (length * length)))
                px, py = x1 + t * vx, y1 + t * vy
                if (x - px) ** 2 + (y - py) ** 2 <= 7:
                    r, g, b = 224, 177, 90
            if (x - 98) ** 2 + (y - 40) ** 2 <= 16:
                r, g, b = 106, 167, 255
            raw += bytes((r, g, b))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def get_bytes(url: str, referer: str, tries: int = 4) -> bytes:
    last = "unknown"
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Referer": referer},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            time.sleep(0.45 * (i + 1))
    raise RuntimeError(last)


def get_json(url: str, referer: str, tries: int = 4):
    last = "unknown"
    for i in range(tries):
        try:
            raw = get_bytes(url, referer, tries=1)
            data = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(data, dict) and data.get("success") is False:
                last = str(data.get("message"))
                time.sleep(0.5 * (i + 1))
                continue
            return data
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            time.sleep(0.45 * (i + 1))
    raise RuntimeError(last)


def dc_url(params: dict) -> str:
    return "https://datacenter-web.eastmoney.com/api/data/v1/get?" + urllib.parse.urlencode(params)


def norm_code(value) -> str:
    text = str(value or "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    if text.isdigit():
        return text.zfill(6)
    return text.upper()


def parse_num(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if value != value:  # NaN
            return None
        return float(value)
    text = str(value).replace(",", "").replace("%", "").strip()
    if text in {"", "--", "-", "null", "None"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def scope_of(date: str) -> str:
    return "full" if date[5:7] in {"06", "12"} else "heavy"


def scope_label(date: str) -> str:
    month = date[5:7]
    return {
        "03": "一季报·重仓",
        "06": "中报·全持仓",
        "09": "三季报·重仓",
        "12": "年报·全持仓",
    }.get(month, date)


def load_raw(name: str, force: bool):
    path = RAW / name
    if force or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_raw(name: str, payload) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def fetch_paged(params: dict, page_cap: int = 30) -> list:
    rows = []
    total = None
    page = 1
    while page <= page_cap:
        query = dict(params)
        query["pageNumber"] = str(page)
        data = get_json(dc_url(query), "https://data.eastmoney.com/")
        result = data.get("result") or {}
        chunk = result.get("data") or []
        total = result.get("count") if result.get("count") is not None else total
        rows.extend(chunk)
        if not chunk:
            break
        if total is not None and len(rows) >= total:
            break
        page += 1
    if total and len(rows) < total * 0.9:
        raise RuntimeError(f"分页不完整 {len(rows)}/{total}")
    return rows


def fetch_fund_quarter(date: str, force: bool) -> dict:
    cached = load_raw(f"fund-{date}.json", force)
    if isinstance(cached, dict) and cached.get("ok"):
        return cached["ratios"]
    params = {
        "reportName": "RPT_MAIN_ORGHOLD",
        "columns": "SECURITY_CODE,FREESHARES_RATIO",
        "filter": f'(ORG_TYPE="01")(REPORT_DATE=\'{date}\')',
        "pageSize": "500",
        "sortColumns": "SECURITY_CODE",
        "sortTypes": "1",
        "source": "WEB",
        "client": "WEB",
    }
    try:
        rows = fetch_paged(params)
    except Exception as exc:  # noqa: BLE001
        log(f"  公募 {date} 失败: {exc}")
        save_raw(f"fund-{date}.json", {"ok": False, "ratios": {}, "error": str(exc)})
        return {}
    ratios = {}
    for row in rows:
        code = norm_code(row.get("SECURITY_CODE"))
        ratio = parse_num(row.get("FREESHARES_RATIO"))
        if code and ratio is not None:
            ratios[code] = ratio
    # 中报/年报正常有四千只以上；过少视为失败，避免把空表当成零持仓。
    minimum = 2500 if scope_of(date) == "full" else 1500
    ok = len(ratios) >= minimum
    if not ok:
        log(f"  公募 {date} 只有 {len(ratios)} 只，低于预期")
    save_raw(f"fund-{date}.json", {"ok": ok, "ratios": ratios, "count": len(ratios)})
    log(f"  公募 {date} {len(ratios)} 只")
    return ratios if ok else {}


def fetch_national_quarter(date: str, force: bool) -> dict:
    cached = load_raw(f"nt-{date}.json", force)
    if isinstance(cached, dict) and cached.get("ok"):
        return cached
    params = {
        "reportName": "RPT_F10_EH_FREEHOLDERS",
        "columns": "SECURITY_CODE,HOLDER_NAME,FREE_HOLDNUM_RATIO",
        "filter": f'(HOLDER_NEWTYPE="国家队")(END_DATE=\'{date}\')',
        "pageSize": "500",
        "sortColumns": "SECURITY_CODE",
        "sortTypes": "1",
        "source": "WEB",
        "client": "WEB",
    }
    try:
        rows = fetch_paged(params)
    except Exception as exc:  # noqa: BLE001
        log(f"  国家队 {date} 失败: {exc}")
        payload = {"ok": False, "ratios": {}, "count": 0, "error": str(exc)}
        save_raw(f"nt-{date}.json", payload)
        return payload
    best = {}
    for row in rows:
        code = norm_code(row.get("SECURITY_CODE"))
        holder = str(row.get("HOLDER_NAME") or "")
        ratio = parse_num(row.get("FREE_HOLDNUM_RATIO"))
        if not code or ratio is None:
            continue
        key = (code, holder)
        best[key] = max(best.get(key, 0.0), ratio)
    ratios = {}
    for (code, _holder), ratio in best.items():
        ratios[code] = min(100.0, ratios.get(code, 0.0) + ratio)
    payload = {"ok": True, "ratios": ratios, "count": len(rows)}
    save_raw(f"nt-{date}.json", payload)
    log(f"  国家队 {date} {len(rows)} 条 / {len(ratios)} 只")
    return payload


def iso_date(value) -> str:
    text = str(value or "")
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text[:10]


def fetch_csindex(code: str) -> tuple[str, list]:
    url = (
        "https://www.csindex.com.cn/csindex-home/perf/index-perf"
        f"?indexCode={code}&startDate=20230101&endDate=20500101"
    )
    data = get_json(url, "https://www.csindex.com.cn/")
    rows = data.get("data") or []
    bars = []
    name = ""
    for row in rows:
        close = parse_num(row.get("close"))
        if close is None:
            continue
        name = row.get("indexNameCn") or name
        bars.append({"d": iso_date(row.get("tradeDate")), "c": close})
    bars.sort(key=lambda bar: bar["d"])
    return name, [bar for bar in bars if bar["d"] >= "2023-01-01"]


def fetch_sina(code: str) -> tuple[str, list]:
    url = (
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol=sz{code}&scale=240&ma=no&datalen=1200"
    )
    data = get_json(url, "https://finance.sina.com.cn/")
    bars = []
    for row in data or []:
        close = parse_num(row.get("close"))
        day = str(row.get("day") or "")
        if close is None or not day:
            continue
        bars.append({"d": day, "c": close})
    bars.sort(key=lambda bar: bar["d"])
    return "", [bar for bar in bars if bar["d"] >= "2023-01-01"]


def fetch_prices(item: dict) -> tuple[str, list]:
    # 中证指数走官方行情；深交所和国证指数走新浪。东方财富日线接口会直接断开连接。
    if item["code"].startswith(("399", "980")):
        return fetch_sina(item["code"])
    return fetch_csindex(item["code"])


def fetch_constituents(secid: str) -> list:
    page = 1
    rows = []
    total = None
    while page <= 20:
        url = (
            "https://push2.eastmoney.com/api/qt/slist/get"
            f"?secid={secid}&spt=11&pn={page}&pz=200&po=1&fid=f12&np=1&fltt=2&invt=2"
            "&fields=f12,f14,f21"
        )
        data = get_json(url, "https://quote.eastmoney.com/")
        body = data.get("data") or {}
        diff = body.get("diff") or []
        if isinstance(diff, dict):
            diff = list(diff.values())
        total = body.get("total") or total
        if not diff:
            break
        for item in diff:
            code = norm_code(item.get("f12"))
            mv = parse_num(item.get("f21"))
            name = str(item.get("f14") or "")
            if code and mv and mv > 0:
                rows.append({"code": code, "name": name, "mv": mv})
        if total is not None and len(rows) >= total:
            break
        page += 1
    dedup = {}
    for row in rows:
        dedup[row["code"]] = row
    return list(dedup.values())


def resolve_market(item: dict, force: bool) -> tuple[str, str, list, list]:
    cached = load_raw(f"index-{item['code']}.json", force)
    if isinstance(cached, dict) and cached.get("prices") and cached.get("constituents"):
        return cached["secid"], cached.get("quote_name") or "", cached["prices"], cached["constituents"]

    secid = f"{item['market']}.{item['code']}"
    try:
        name, prices = fetch_prices(item)
    except Exception as exc:  # noqa: BLE001
        log(f"  行情 {item['name']} 失败: {exc}")
        name, prices = "", []
    if name and item["expect"] not in name and not item["code"].startswith(("399", "980")):
        log(f"  {item['name']} 行情名称是 {name}，和预期不符")
        prices = []
    constituents = []
    if prices:
        for _ in range(3):
            try:
                constituents = fetch_constituents(secid)
            except Exception as exc:  # noqa: BLE001
                log(f"  成分 {secid} 失败: {exc}")
                constituents = []
            if len(constituents) >= 8:
                break
            time.sleep(0.6)
    if not prices or len(constituents) < 8:
        log(f"  {item['name']} 行情 {len(prices)} 根，成分 {len(constituents)} 只")
        return secid, name or item["name"], prices, constituents
    save_raw(
        f"index-{item['code']}.json",
        {"secid": secid, "quote_name": name, "prices": prices, "constituents": constituents},
    )
    log(f"  {item['name']} {name or item['name']} 成分 {len(constituents)} 行情 {len(prices)} 根")
    return secid, name or item["name"], prices, constituents


def fetch_etf_universe(force: bool) -> list:
    cached = load_raw("etf-universe.json", force)
    if isinstance(cached, list) and cached:
        return cached
    params = {
        "type": "RPTA_APP_FUNDSELECT",
        "sty": (
            "ETF_TYPE_CODE,SECUCODE,SECURITY_CODE,CHANGE_RATE_1W,CHANGE_RATE_1M,CHANGE_RATE_3M,"
            "YTD_CHANGE_RATE,DEC_TOTALSHARE,DEC_NAV,SECURITY_NAME_ABBR,DERIVE_INDEX_CODE,INDEX_CODE,"
            "INDEX_NAME,NEW_PRICE,CHANGE_RATE,CHANGE,VOLUME,DEAL_AMOUNT,PREMIUM_DISCOUNT_RATIO,"
            "QUANTITY_RELATIVE_RATIO,HIGH_PRICE,LOW_PRICE,STOCK_ID,PRE_CLOSE_PRICE"
        ),
        "source": "FUND_SELECTOR",
        "client": "APP",
        "sr": "-1,-1,1",
        "st": "CHANGE_RATE,CHANGE,SECURITY_CODE",
        "filter": '(ETF_TYPE_CODE="ALL")',
        "p": "1",
        "ps": "2000",
        "isIndexFilter": "1",
    }
    url = "https://datacenter.eastmoney.com/stock/fundselector/api/data/get?" + urllib.parse.urlencode(params)
    data = get_json(url, "https://quote.eastmoney.com/")
    rows = ((data.get("result") or {}).get("data")) or []
    etfs = []
    for row in rows:
        name = str(row.get("SECURITY_NAME_ABBR") or "")
        if any(word in name for word in ("联接", "货币", "债")):
            continue
        index_code = norm_code(row.get("INDEX_CODE"))
        code = norm_code(row.get("SECURITY_CODE"))
        if not index_code or not code:
            continue
        etfs.append(
            {
                "code": code,
                "name": name,
                "index": index_code,
                "indexName": row.get("INDEX_NAME") or "",
                "nav": parse_num(row.get("DEC_NAV")) or 0,
            }
        )
    save_raw("etf-universe.json", etfs)
    log(f"  ETF 列表 {len(etfs)} 只")
    return etfs


def parse_gmbd(text: str) -> dict:
    text = text.replace("\\/", "/").replace('\\"', '"').replace("\\'", "'")
    pattern = re.compile(
        r"<td>(\d{4}-\d{2}-\d{2})</td>\s*<td[^>]*>.*?</td>\s*<td[^>]*>.*?</td>\s*"
        r"<td[^>]*>.*?</td>\s*<td[^>]*>(.*?)</td>",
        re.S,
    )
    out = {}
    for date, nav in pattern.findall(text):
        if date[5:] not in {"03-31", "06-30", "09-30", "12-31"}:
            continue
        value = parse_num(nav)
        if value is not None:
            out[date] = value
    return out


def fetch_gmbd(code: str, force: bool) -> dict:
    cached = load_raw(f"gmbd-{code}.json", force)
    if isinstance(cached, dict) and cached.get("ok"):
        return cached["series"]
    try:
        raw = get_bytes(
            f"https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=gmbd&code={code}&rt=1",
            "https://fundf10.eastmoney.com/",
        )
        series = parse_gmbd(raw.decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        log(f"  规模 {code} 失败: {exc}")
        series = {}
    save_raw(f"gmbd-{code}.json", {"ok": bool(series), "series": series})
    return series


def price_asof(prices: list, date: str):
    found = None
    for bar in prices:
        if bar["d"] <= date:
            found = bar
        else:
            break
    return found


def weighted_ratio(constituents: list, ratios: dict):
    total_mv = sum(row["mv"] for row in constituents)
    if total_mv <= 0:
        return None
    owned = 0.0
    for row in constituents:
        owned += row["mv"] * float(ratios.get(row["code"], 0.0))
    return owned / total_mv


def top_drivers(constituents: list, ratios: dict, limit: int = 3) -> list:
    total_mv = sum(row["mv"] for row in constituents)
    if total_mv <= 0:
        return []
    ranked = []
    for row in constituents:
        ratio = float(ratios.get(row["code"], 0.0))
        weight = row["mv"] / total_mv * 100
        ranked.append(
            {
                "code": row["code"],
                "name": row["name"],
                "ratio": round(ratio, 2),
                "weight": round(weight, 2),
                "contrib": round(weight * ratio / 100, 2),
            }
        )
    ranked.sort(key=lambda item: item["contrib"], reverse=True)
    return [row for row in ranked[:limit] if row["contrib"] > 0]


def round_or_none(value, digits=2):
    if value is None:
        return None
    return round(float(value), digits)


def previous_quarter(date: str) -> str | None:
    try:
        index = QUARTERS.index(date)
    except ValueError:
        return None
    return QUARTERS[index - 1] if index > 0 else None


def build_dashboard(force: bool = False) -> dict:
    set_state(refreshing=True, progress=2, message="正在获取 ETF 列表", error="")
    universe = fetch_etf_universe(force)
    by_index = {}
    for etf in universe:
        by_index.setdefault(etf["index"], []).append(etf)

    set_state(progress=8, message="正在获取指数成分和行情")
    index_data = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(resolve_market, item, force): item for item in CATALOG}
        done = 0
        for future in as_completed(futures):
            item = futures[future]
            done += 1
            try:
                index_data[item["id"]] = future.result()
            except Exception as exc:  # noqa: BLE001
                log(f"  {item['name']} 失败: {exc}")
                index_data[item["id"]] = ("", "", [], [])
            set_state(progress=8 + int(22 * done / len(CATALOG)), message=f"指数 {done}/{len(CATALOG)}")

    selected = {}
    gmbd_codes = []
    for item in CATALOG:
        etfs = sorted(by_index.get(item["code"], []), key=lambda row: row.get("nav") or 0, reverse=True)
        # 占比用全部跟踪该指数的股票 ETF；过小的产品对百分比影响可忽略，避免请求过多。
        kept = [row for row in etfs if (row.get("nav") or 0) >= 1 or len(etfs) <= 12]
        if not kept:
            kept = etfs[:8]
        selected[item["id"]] = kept
        for row in kept:
            gmbd_codes.append(row["code"])
    gmbd_codes = list(dict.fromkeys(gmbd_codes))

    set_state(progress=32, message=f"正在获取 {len(gmbd_codes)} 只 ETF 的历史规模")
    gmbd = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_gmbd, code, force): code for code in gmbd_codes}
        done = 0
        for future in as_completed(futures):
            code = futures[future]
            done += 1
            try:
                gmbd[code] = future.result()
            except Exception as exc:  # noqa: BLE001
                log(f"  规模 {code} 失败: {exc}")
                gmbd[code] = {}
            if done % 8 == 0 or done == len(gmbd_codes):
                set_state(progress=32 + int(18 * done / max(1, len(gmbd_codes))), message=f"ETF 规模 {done}/{len(gmbd_codes)}")

    set_state(progress=52, message="正在获取公募持仓")
    funds = {}
    nationals = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        fund_futures = {pool.submit(fetch_fund_quarter, date, force): date for date in QUARTERS}
        for future in as_completed(fund_futures):
            date = fund_futures[future]
            try:
                funds[date] = future.result()
            except Exception as exc:  # noqa: BLE001
                log(f"  公募 {date} 失败: {exc}")
                funds[date] = {}
    set_state(progress=78, message="正在获取国家队持仓")
    with ThreadPoolExecutor(max_workers=4) as pool:
        nt_futures = {pool.submit(fetch_national_quarter, date, force): date for date in QUARTERS}
        for future in as_completed(nt_futures):
            date = nt_futures[future]
            try:
                nationals[date] = future.result()
            except Exception as exc:  # noqa: BLE001
                log(f"  国家队 {date} 失败: {exc}")
                nationals[date] = {"ok": False, "ratios": {}, "count": 0}

    counts = [payload.get("count") or 0 for payload in nationals.values() if payload.get("ok")]
    baseline = statistics.median(counts) if counts else 0
    partial_dates = set()
    for date, payload in nationals.items():
        count = payload.get("count") or 0
        if payload.get("ok") and baseline >= 80 and count < baseline * 0.55:
            partial_dates.add(date)
    if partial_dates:
        log(f"  国家队明细偏少、不连线: {', '.join(sorted(partial_dates))}（往常约 {int(baseline)} 条）")

    set_state(progress=90, message="正在汇总占比")
    items = []
    for item in CATALOG:
        _secid, quote_name, prices, constituents = index_data.get(item["id"], ("", "", [], []))
        prices = sorted(prices, key=lambda bar: bar["d"])
        etfs = selected.get(item["id"], [])
        series = []
        cap_now = sum(row["mv"] for row in constituents)
        price_now = prices[-1]["c"] if prices else None
        fund_maps = {}
        nt_maps = {}
        for date in QUARTERS:
            reported = [
                value
                for etf in etfs
                if (value := (gmbd.get(etf["code"]) or {}).get(date)) is not None
            ]
            aum = sum(reported) if reported else None
            bar = price_asof(prices, date)
            public = weighted_ratio(constituents, funds.get(date) or {}) if funds.get(date) and constituents else None
            nt_payload = nationals.get(date) or {}
            national = None
            if nt_payload.get("ok") and constituents:
                national = weighted_ratio(constituents, nt_payload.get("ratios") or {})
            passive = None
            if aum is not None and cap_now and price_now and bar and bar["c"]:
                cap_then = cap_now * (bar["c"] / price_now)
                if cap_then > 0:
                    passive = aum * 1e8 / cap_then * 100
            if public is None and national is None and passive is None:
                continue
            fund_maps[date] = funds.get(date) or {}
            nt_maps[date] = {} if date in partial_dates else (nt_payload.get("ratios") or {})
            series.append(
                {
                    "date": date,
                    "scope": scope_of(date),
                    "scopeLabel": scope_label(date),
                    "public": round_or_none(public),
                    "national": round_or_none(national),
                    "passive": round_or_none(passive),
                    "passiveAum": round_or_none(aum, 1) if aum is not None else None,
                    "price": round_or_none(bar["c"]) if bar else None,
                    "ntPartial": date in partial_dates,
                    "ntCount": nt_payload.get("count") or 0,
                }
            )

        def latest_point(key: str, allow_partial: bool = False):
            for point in reversed(series):
                if point.get(key) is None:
                    continue
                if key == "national" and point.get("ntPartial") and not allow_partial:
                    continue
                return point
            return None

        def delta(key: str, same_scope: bool):
            current = latest_point(key)
            if not current:
                return None, None
            for point in reversed(series):
                if point["date"] >= current["date"] or point.get(key) is None:
                    continue
                if key == "national" and point.get("ntPartial"):
                    continue
                if same_scope and point["scope"] != current["scope"]:
                    continue
                return round(current[key] - point[key], 2), point["date"]
            return None, None

        public_delta, public_base = delta("public", True)
        national_delta, national_base = delta("national", False)
        passive_delta, passive_base = delta("passive", False)
        public_point = latest_point("public")
        national_point = latest_point("national")
        passive_point = latest_point("passive")

        driver_public = []
        driver_national = []
        if public_point and constituents:
            driver_public = top_drivers(constituents, fund_maps.get(public_point["date"]) or {})
        if national_point and constituents:
            driver_national = top_drivers(constituents, nt_maps.get(national_point["date"]) or {})

        etf_rows = []
        for etf in etfs:
            series_map = gmbd.get(etf["code"]) or {}
            if not series_map:
                continue
            last_date = max(series_map)
            etf_rows.append(
                {
                    "code": etf["code"],
                    "name": etf["name"],
                    "aum": round(series_map[last_date], 1),
                    "date": last_date,
                }
            )
        etf_rows.sort(key=lambda row: row["aum"], reverse=True)
        last_price = prices[-1] if prices else None
        prev_price = prices[-2] if len(prices) > 1 else None
        change = None
        if last_price and prev_price and prev_price["c"]:
            change = (last_price["c"] / prev_price["c"] - 1) * 100

        warnings = []
        if public_point and public_point["scope"] == "heavy":
            warnings.append("最新公募数字来自季报，基金只披露前十大重仓，通常低于中报和年报。")
        if partial_dates:
            warnings.append(
                "有的报告期国家队股东明细明显少于往常，这些期不画进国家队曲线，表里仍保留原数字。"
            )
        if not constituents:
            warnings.append("没有取到成分股，持仓占比先空着。")
        if not etf_rows:
            warnings.append("没有找到跟踪这个指数的场内股票 ETF。")

        cap_yi = cap_now / 1e8 if cap_now else None
        log(
            f"{item['name']}: 公募 {None if not public_point else public_point['public']} "
            f"国家队 {None if not national_point else national_point['national']} "
            f"被动 {None if not passive_point else passive_point['passive']} "
            f"流通市值 {None if cap_yi is None else round(cap_yi)} 亿 成分 {len(constituents)} ETF {len(etf_rows)}"
        )
        items.append(
            {
                "id": item["id"],
                "group": item["group"],
                "name": item["name"],
                "code": item["code"],
                "indexName": item.get("index_name") or quote_name or item["name"],
                "quoteName": quote_name,
                "price": round_or_none(last_price["c"]) if last_price else None,
                "priceDate": last_price["d"] if last_price else None,
                "change": round_or_none(change),
                "prices": [{"d": bar["d"], "c": round(bar["c"], 2)} for bar in prices],
                "series": series,
                "etfs": etf_rows[:8],
                "etfCount": len(etf_rows),
                "etfAum": round(sum(row["aum"] for row in etf_rows), 1),
                "constituentCount": len(constituents),
                "floatCapYi": round(cap_yi) if cap_yi is not None else None,
                "snapshot": {
                    "public": public_point,
                    "national": national_point,
                    "passive": passive_point,
                },
                "delta": {
                    "public": public_delta,
                    "publicBase": public_base,
                    "national": national_delta,
                    "nationalBase": national_base,
                    "passive": passive_delta,
                    "passiveBase": passive_base,
                },
                "drivers": {"public": driver_public, "national": driver_national},
                "ntBaseline": int(baseline) if baseline else 0,
                "warnings": warnings,
            }
        )

    payload = {
        "updated": datetime.now().astimezone().isoformat(timespec="minutes"),
        "groups": ["宽基", "科创创业", "主题"],
        "items": items,
        "notes": [
            "公募占比是成分股基金持股占流通股比例，按最新流通市值加权。一季报和三季报只有基金前十大重仓，中报和年报才是全持仓。",
            "国家队占比按东方财富标记的国家队股东（中央汇金、汇金资管、证金公司）统计，只包含进入十大流通股东的部分，没进前十的仓位看不到。",
            "被动 ETF 占比 = 跟踪该指数的场内股票 ETF 期末净资产合计 ÷ 用指数点位调整后的最新成分流通市值。它是公募持仓里的一部分，三条线不能相加。",
            "持仓按报告期画成阶梯，两次披露之间沿用上一期。季报重仓默认不连进公募曲线。",
        ],
    }
    DATA.mkdir(parents=True, exist_ok=True)
    temporary = DASHBOARD.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(DASHBOARD)
    set_state(refreshing=False, progress=100, message="已更新", error="", updated=payload["updated"])
    return payload


def refresh_async(force: bool) -> None:
    if not BUILD_LOCK.acquire(blocking=False):
        return

    def run():
        try:
            build_dashboard(force=force)
        except Exception as exc:  # noqa: BLE001
            log(f"更新失败: {exc}")
            set_state(refreshing=False, error=str(exc), message="更新失败")
        finally:
            BUILD_LOCK.release()

    threading.Thread(target=run, daemon=True).start()


def load_dashboard():
    if not DASHBOARD.exists():
        return None
    try:
        return json.loads(DASHBOARD.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def dashboard_age() -> float | None:
    if not DASHBOARD.exists():
        return None
    return time.time() - DASHBOARD.stat().st_mtime


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/dashboard":
            data = load_dashboard()
            if not data:
                self.send_json({"ready": False, **get_state()}, 503)
                return
            state = get_state()
            data = dict(data)
            data["refreshing"] = state["refreshing"]
            data["progress"] = state["progress"]
            data["message"] = state["message"]
            self.send_json(data)
            return
        if path == "/api/status":
            state = get_state()
            state["ready"] = DASHBOARD.exists()
            self.send_json(state)
            return
        if path in {"/api/refresh"}:
            refresh_async(force=True)
            self.send_json({"ok": True, **get_state()})
            return
        if path == "/":
            self.serve_file(STATIC / "index.html", "text/html; charset=utf-8")
            return
        if path == "/manifest.webmanifest":
            self.serve_file(STATIC / "manifest.webmanifest", "application/manifest+json")
            return
        name = path.lstrip("/")
        file_path = (STATIC / name).resolve()
        if not str(file_path).startswith(str(STATIC.resolve())) or not file_path.is_file():
            self.send_error(404)
            return
        content_type = {
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
        }.get(file_path.suffix, "application/octet-stream")
        self.serve_file(file_path, content_type)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/refresh":
            refresh_async(force=True)
            self.send_json({"ok": True, **get_state()})
            return
        self.send_error(404)

    def serve_file(self, file_path: Path, content_type: str):
        if not file_path.is_file():
            self.send_error(404)
            return
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)


def lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("114.114.114.114", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


def serve(port: int) -> None:
    STATIC.mkdir(parents=True, exist_ok=True)
    icon = STATIC / "icon.png"
    if not icon.exists():
        write_icon(icon)
    httpd = None
    bound = port
    for candidate in range(port, port + 10):
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", candidate), Handler)
            bound = candidate
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit("8765-8774 端口都被占用了")
    age = dashboard_age()
    if age is None or age > 12 * 3600:
        set_state(message="正在准备数据", progress=1, refreshing=True)
        refresh_async(force=False)
    else:
        data = load_dashboard()
        set_state(refreshing=False, progress=100, message="已更新", updated=(data or {}).get("updated"))
    ip = lan_ip()
    log(f"本机打开  http://127.0.0.1:{bound}")
    log(f"手机打开  http://{ip}:{bound}")
    log("手机和电脑连同一个 Wi-Fi，用手机浏览器打开上面的地址，可以添加到主屏幕。")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("已停止")


def main():
    parser = argparse.ArgumentParser(description="持仓与走势")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--refresh", action="store_true", help="忽略已缓存的源数据，重新下载")
    parser.add_argument("--only-build", action="store_true", help="只更新数据，不启动服务")
    args = parser.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    STATIC.mkdir(parents=True, exist_ok=True)
    if not (STATIC / "icon.png").exists():
        write_icon(STATIC / "icon.png")
    if args.only_build or args.refresh:
        build_dashboard(force=args.refresh)
        if args.only_build:
            return
    serve(args.port)


if __name__ == "__main__":
    main()
