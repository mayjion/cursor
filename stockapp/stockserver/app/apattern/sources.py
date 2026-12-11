"""行情适配。主源 baostock，失败时用东财公开 K 线（与 akshare 东财接口同一来源）。"""

from __future__ import annotations

import logging
import socket
import time
from typing import Any, Protocol

import httpx

from app.apattern.config import data_cfg

log = logging.getLogger("apattern")

_HEADERS = {
    "User-Agent": "Mozilla/5.0 stockserver-apattern (personal research)",
    "Referer": "https://quote.eastmoney.com/",
}
_CLIST = [
    "https://push2.eastmoney.com/api/qt/clist/get",
    "https://push2delay.eastmoney.com/api/qt/clist/get",
    "https://82.push2.eastmoney.com/api/qt/clist/get",
]
_KLINE = [
    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://push2delay.eastmoney.com/api/qt/stock/kline/get",
]
_A_SHARE_FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"


def is_a_share(code: str) -> bool:
    if len(code) != 6 or not code.isdigit():
        return False
    prefixes = ("600", "601", "603", "605", "688", "689", "000", "001", "002", "003", "300", "301", "43", "83", "87", "92")
    return code.startswith(prefixes) or code.startswith(("4", "8"))


def secid(code: str) -> str:
    if code.startswith(("8", "4", "92")):
        return f"0.{code}"
    if code.startswith(("6", "9")):
        return f"1.{code}"
    return f"0.{code}"


def bs_code(code: str) -> str:
    if code.startswith(("8", "4", "92")):
        return f"bj.{code}"
    if code.startswith(("6", "9")):
        return f"sh.{code}"
    return f"sz.{code}"


def sane_ohlc(open_: float, high: float, low: float, close: float) -> bool:
    if min(open_, high, low, close) <= 0:
        return False
    if high + 1e-6 < max(open_, close, low):
        return False
    if low - 1e-6 > min(open_, close, high):
        return False
    return True


def parse_eastmoney_kline(code: str, lines: list[str], source: str) -> list[dict[str, Any]]:
    """东财 K 线字段顺序：日期,开盘,收盘,最高,最低,成交量。"""
    found: dict[str, dict[str, Any]] = {}
    for line in lines:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        trade_date = parts[0][:10]
        if len(trade_date) < 7:
            continue
        try:
            open_, close, high, low = (float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]))
            volume = float(parts[5]) if parts[5] else None
        except ValueError:
            continue
        if not sane_ohlc(open_, high, low, close):
            continue
        month = trade_date[:7]
        found[month] = {
            "code": code,
            "month": month,
            "trade_date": trade_date,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "adjust_flag": "qfq",
            "source": source,
            "is_complete": 0,
        }
    return [found[key] for key in sorted(found)]


def parse_day_lines(lines: list[str], source: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in lines:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        trade_date = parts[0][:10]
        if trade_date in seen:
            continue
        try:
            open_, close, high, low = (float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]))
            volume = float(parts[5]) if parts[5] else None
        except ValueError:
            continue
        if not sane_ohlc(open_, high, low, close):
            continue
        seen.add(trade_date)
        out.append(
            {
                "trade_date": trade_date,
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "source": source,
            }
        )
    out.sort(key=lambda item: item["trade_date"])
    return out


class BarSource(Protocol):
    name: str

    def close(self) -> None: ...

    def list_stocks(self) -> list[dict[str, Any]]: ...

    def monthly_bars(self, code: str, start: str) -> list[dict[str, Any]]: ...

    def daily_bars(self, code: str, start: str) -> list[dict[str, Any]]: ...

    def trade_dates(self, start: str, end: str) -> list[str]: ...


def _num(value: str) -> float | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


class EastmoneySource:
    name = "eastmoney"

    def __init__(self) -> None:
        self.client = httpx.Client(headers=_HEADERS, timeout=30.0, follow_redirects=True)
        self.retries = int(data_cfg().get("max_retries") or 3)

    def close(self) -> None:
        self.client.close()

    def _get(self, urls: list[str], params: dict[str, str]) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(self.retries):
            for url in urls:
                try:
                    resp = self.client.get(url, params=params)
                    resp.raise_for_status()
                    payload = resp.json()
                    if isinstance(payload, dict):
                        return payload
                except Exception as exc:  # noqa: BLE001
                    last = exc
            time.sleep(0.6 * (attempt + 1))
        raise RuntimeError(f"东财请求失败：{last}")

    def list_stocks(self) -> list[dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        page = 1
        total = None
        while page <= 80:
            payload = self._get(
                _CLIST,
                {
                    "pn": str(page),
                    "pz": "100",
                    "po": "1",
                    "np": "1",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f12",
                    "fs": _A_SHARE_FS,
                    "fields": "f12,f14,f100,f26",
                    "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                },
            )
            data = payload.get("data") or {}
            if total is None:
                total = int(data.get("total") or 0)
            diff = data.get("diff") or []
            if isinstance(diff, dict):
                diff = list(diff.values())
            if not diff:
                break
            for item in diff:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("f12") or "").zfill(6)
                if not is_a_share(code):
                    continue
                list_date = str(item.get("f26") or "")
                if len(list_date) == 8 and list_date.isdigit():
                    list_date = f"{list_date[:4]}-{list_date[4:6]}-{list_date[6:8]}"
                else:
                    list_date = ""
                found[code] = {
                    "code": code,
                    "name": str(item.get("f14") or code),
                    "list_date": list_date,
                    "delist_date": "",
                    "status": "listed",
                    "industry": str(item.get("f100") or ""),
                }
            if total and page * 100 >= total:
                break
            if len(diff) < 100:
                break
            page += 1
            time.sleep(0.15)
        return list(found.values())

    def _kline(self, code: str, start: str, klt: str, limit: str) -> list[str]:
        payload = self._get(
            _KLINE,
            {
                "secid": secid(code),
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                "klt": klt,
                "fqt": "1",
                "beg": start.replace("-", "")[:8],
                "end": "20500101",
                "lmt": limit,
                "ut": "fa5fd1943c7b386f172d6893dbfba10b",
            },
        )
        data = payload.get("data") or {}
        lines = data.get("klines") or []
        return [line for line in lines if isinstance(line, str)]

    def monthly_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        return parse_eastmoney_kline(code, self._kline(code, start, "103", "100000"), self.name)

    def daily_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        return parse_day_lines(self._kline(code, start, "101", "80"), self.name)

    def trade_dates(self, start: str, end: str) -> list[str]:
        lines = self._kline("000001", start, "101", "80")
        return [line.split(",")[0][:10] for line in lines if start <= line.split(",")[0][:10] <= end]

    def market_caps(self) -> dict[str, float]:
        found: dict[str, float] = {}
        page = 1
        total = None
        while page <= 80:
            payload = self._get(
                _CLIST,
                {
                    "pn": str(page),
                    "pz": "100",
                    "po": "1",
                    "np": "1",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f12",
                    "fs": _A_SHARE_FS,
                    "fields": "f12,f20",
                    "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                },
            )
            data = payload.get("data") or {}
            if total is None:
                total = int(data.get("total") or 0)
            diff = data.get("diff") or []
            if isinstance(diff, dict):
                diff = list(diff.values())
            if not diff:
                break
            for item in diff:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("f12") or "").zfill(6)
                cap = cap_yi_from_raw(item.get("f20"))
                if is_a_share(code) and cap is not None:
                    found[code] = cap
            if total and page * 100 >= total:
                break
            if len(diff) < 100:
                break
            page += 1
            time.sleep(0.12)
        return found


class BaostockSource:
    name = "baostock"

    def __init__(self) -> None:
        import baostock as bs

        self.bs = bs
        self._queries = 0
        self._login()

    def _login(self) -> None:
        # baostock 的套接字默认会无限等待。上次全市场下载因此卡了两天，定时扫描也被跳过。
        socket.setdefaulttimeout(30)
        result = self.bs.login()
        if getattr(result, "error_code", "1") != "0":
            raise RuntimeError(getattr(result, "error_msg", "baostock 登录失败"))

    def close(self) -> None:
        try:
            self.bs.logout()
        except Exception:  # noqa: BLE001
            pass

    def _relogin_sometimes(self) -> None:
        self._queries += 1
        if self._queries % 300 == 0:
            try:
                self.bs.logout()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.4)
            self._login()

    def _rows(self, result: Any) -> list[list[str]]:
        if getattr(result, "error_code", "1") != "0":
            raise RuntimeError(getattr(result, "error_msg", "baostock 查询失败"))
        rows: list[list[str]] = []
        while result.next():
            rows.append(list(result.get_row_data()))
        return rows

    def list_stocks(self) -> list[dict[str, Any]]:
        self._relogin_sometimes()
        basic_rows = self._rows(self.bs.query_stock_basic())
        industry: dict[str, str] = {}
        try:
            self._relogin_sometimes()
            for row in self._rows(self.bs.query_stock_industry()):
                if len(row) >= 4:
                    industry[row[1].split(".")[-1]] = row[3]
        except Exception as exc:  # noqa: BLE001
            log.warning("baostock 行业列表失败，股票池仍可用：%s", exc)
        found: dict[str, dict[str, Any]] = {}
        for row in basic_rows:
            # code, code_name, ipoDate, outDate, type, status
            if len(row) < 6 or row[4] != "1":
                continue
            code = row[0].split(".")[-1]
            if not is_a_share(code):
                continue
            status = "listed" if row[5] == "1" else "delisted"
            found[code] = {
                "code": code,
                "name": row[1] or code,
                "list_date": row[2] or "",
                "delist_date": row[3] or "",
                "status": status,
                "industry": industry.get(code, ""),
            }
        return list(found.values())

    def _history(self, code: str, start: str, end: str, frequency: str) -> list[list[str]]:
        self._relogin_sometimes()
        result = self.bs.query_history_k_data_plus(
            bs_code(code),
            "date,code,open,high,low,close,volume,amount,adjustflag",
            start_date=start,
            end_date=end,
            frequency=frequency,
            adjustflag="2",
        )
        return self._rows(result)

    def monthly_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        for row in self._history(code, start, "2050-01-01", "m"):
            if len(row) < 6:
                continue
            trade_date = row[0][:10]
            open_, high, low, close = _num(row[2]), _num(row[3]), _num(row[4]), _num(row[5])
            if None in (open_, high, low, close) or not sane_ohlc(open_, high, low, close):  # type: ignore[arg-type]
                continue
            flag = row[8] if len(row) > 8 else "2"
            if flag not in {"", "2"}:
                continue
            month = trade_date[:7]
            found[month] = {
                "code": code,
                "month": month,
                "trade_date": trade_date,
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": _num(row[6]) if len(row) > 6 else None,
                "adjust_flag": "qfq",
                "source": self.name,
                "is_complete": 0,
            }
        return [found[key] for key in sorted(found)]

    def daily_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self._history(code, start, "2050-01-01", "d"):
            if len(row) < 6:
                continue
            open_, high, low, close = _num(row[2]), _num(row[3]), _num(row[4]), _num(row[5])
            if None in (open_, high, low, close) or not sane_ohlc(open_, high, low, close):  # type: ignore[arg-type]
                continue
            out.append(
                {
                    "trade_date": row[0][:10],
                    "open": open_,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": _num(row[6]) if len(row) > 6 else None,
                    "source": self.name,
                }
            )
        out.sort(key=lambda item: item["trade_date"])
        return out

    def trade_dates(self, start: str, end: str) -> list[str]:
        self._relogin_sometimes()
        rows = self._rows(self.bs.query_trade_dates(start_date=start, end_date=end))
        dates: list[str] = []
        for row in rows:
            if len(row) >= 2 and row[1] == "1":
                dates.append(row[0][:10])
        return dates


def cap_yi_from_raw(value: object) -> float | None:
    """东财总市值多半是元；大于等于 100 万就按元换成亿。腾讯行情本身就是亿。"""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number >= 1_000_000:
        number = number / 1e8
    return number


def parse_tencent_month(code: str, rows: list[Any], start: str, source: str) -> list[dict[str, Any]]:
    """腾讯月线顺序：日期、开盘、收盘、最高、最低、成交量。"""
    found: dict[str, dict[str, Any]] = {}
    start_month = (start or "")[:7]
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        trade_date = str(row[0])[:10]
        month = trade_date[:7]
        if len(month) < 7 or (start_month and month < start_month):
            continue
        try:
            open_, close, high, low = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
            volume = float(row[5]) if len(row) > 5 and row[5] not in ("", None) else None
        except (TypeError, ValueError):
            continue
        if not sane_ohlc(open_, high, low, close):
            continue
        found[month] = {
            "code": code,
            "month": month,
            "trade_date": trade_date,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "adjust_flag": "qfq",
            "source": source,
            "is_complete": 0,
        }
    return [found[key] for key in sorted(found)]


class TencentSource:
    """腾讯前复权月线。东财和 baostock 都失败时用来把缺口补上。"""

    name = "tencent"

    def __init__(self) -> None:
        self.client = httpx.Client(
            headers={**_HEADERS, "Referer": "https://gu.qq.com/"},
            timeout=20.0,
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def list_stocks(self) -> list[dict[str, Any]]:
        return []

    def _symbol(self, code: str) -> str:
        return bs_code(code).replace(".", "")

    def _rows(self, code: str, kind: str, count: int) -> list[list[Any]]:
        symbol = self._symbol(code)
        resp = self.client.get(
            "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
            params={"param": f"{symbol},{kind},,,{count},qfq"},
        )
        resp.raise_for_status()
        payload = resp.json()
        node = ((payload.get("data") or {}).get(symbol) or {})
        rows = node.get(f"qfq{kind}") or node.get(kind) or []
        return [row for row in rows if isinstance(row, list)]

    def monthly_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        return parse_tencent_month(code, self._rows(code, "month", 320), start, self.name)

    def daily_bars(self, code: str, start: str) -> list[dict[str, Any]]:
        lines = [",".join(str(item) for item in row[:6]) for row in self._rows(code, "day", 80)]
        return parse_day_lines(lines, self.name)

    def trade_dates(self, start: str, end: str) -> list[str]:
        return [
            bar["trade_date"]
            for bar in self.daily_bars("000001", start)
            if start <= bar["trade_date"] <= end
        ]

    def market_caps(self, codes: list[str]) -> dict[str, float]:
        found: dict[str, float] = {}
        symbols = [self._symbol(code) for code in codes if is_a_share(code)]
        for offset in range(0, len(symbols), 60):
            chunk = symbols[offset : offset + 60]
            if not chunk:
                continue
            resp = self.client.get("https://qt.gtimg.cn/q=" + ",".join(chunk))
            resp.raise_for_status()
            text = resp.content.decode("gbk", "replace")
            for line in text.splitlines():
                if '="' not in line:
                    continue
                symbol = line.split("_", 1)[-1].split("=", 1)[0]
                code = symbol[-6:]
                body = line.split('="', 1)[1].rsplit('"', 1)[0]
                parts = body.split("~")
                raw = parts[45] if len(parts) > 45 and parts[45] else (parts[44] if len(parts) > 44 else "")
                cap = _num(raw)
                if cap and cap > 0:
                    found[code] = cap
            time.sleep(0.05)
        return found


_FLOW_URLS = [
    "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get",
    "https://push2delay.eastmoney.com/api/qt/stock/fflow/daykline/get",
]
_SINA_FLOW = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_zjlrqs"


def _sina_symbol(code: str) -> str:
    return bs_code(code).replace(".", "")


def _flow_from_eastmoney(client: httpx.Client, code: str, day: str) -> dict[str, float | str] | None:
    params = {
        "lmt": "8",
        "klt": "101",
        "secid": secid(code),
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63",
    }
    for url in _FLOW_URLS:
        try:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            lines = ((resp.json().get("data") or {}).get("klines")) or []
        except Exception:  # noqa: BLE001
            continue
        for line in lines:
            parts = str(line).split(",")
            if len(parts) < 7 or parts[0][:10] != day:
                continue
            return {"date": day, "flow_yi": float(parts[1]) / 1e8, "flow_ratio": float(parts[6]) / 100.0}
    return None


def _flow_from_sina(client: httpx.Client, code: str, day: str) -> dict[str, float | str] | None:
    try:
        resp = client.get(
            _SINA_FLOW,
            params={"page": "1", "num": "8", "sort": "opendate", "asc": "0", "daima": _sina_symbol(code)},
            headers={"Referer": "https://vip.stock.finance.sina.com.cn/"},
        )
        resp.raise_for_status()
        rows = resp.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or str(row.get("opendate") or "")[:10] != day:
            continue
        try:
            # r0_net 是超大单净流入，项目里把它当作主力近似。r0_ratio 已是小数。
            return {
                "date": day,
                "flow_yi": float(row["r0_net"]) / 1e8,
                "flow_ratio": float(row["r0_ratio"]),
            }
        except (TypeError, ValueError, KeyError):
            return None
    return None


def fetch_main_flows(codes: list[str], day: str) -> dict[str, dict[str, float | str]]:
    """取指定交易日的主力净流入。东财失败时用新浪超大单。"""
    found: dict[str, dict[str, float | str]] = {}
    if not codes or not day:
        return found
    with httpx.Client(headers=_HEADERS, timeout=20.0, follow_redirects=True) as client:
        for index, code in enumerate(codes):
            if index:
                time.sleep(0.12)
            row = _flow_from_eastmoney(client, code, day) or _flow_from_sina(client, code, day)
            if row is not None:
                found[code] = row
    missing = [code for code in codes if code not in found]
    if missing:
        log.warning("主力净流入缺 %s/%s", len(missing), len(codes))
    return found


def fetch_market_caps(extra_codes: list[str] | None = None) -> dict[str, float]:
    """先用东财全市场总市值，缺的再用腾讯行情补。单位统一成亿元。"""
    caps: dict[str, float] = {}
    east: EastmoneySource | None = None
    try:
        east = EastmoneySource()
        caps.update(east.market_caps())
    except Exception as exc:  # noqa: BLE001
        log.warning("东财总市值失败：%s", exc)
    finally:
        if east is not None:
            east.close()
    missing = [code for code in (extra_codes or []) if code not in caps]
    if len(caps) >= 1000 and not missing:
        return caps
    if not missing and len(caps) < 1000:
        return caps
    backup: TencentSource | None = None
    try:
        backup = TencentSource()
        caps.update(backup.market_caps(missing))
    except Exception as exc:  # noqa: BLE001
        log.warning("腾讯总市值失败：%s", exc)
    finally:
        if backup is not None:
            backup.close()
    return caps


def open_source(prefer: str | None = None) -> BarSource:
    choice = (prefer or str(data_cfg().get("source") or "baostock")).lower()
    if choice == "eastmoney":
        return EastmoneySource()
    try:
        return BaostockSource()
    except Exception as exc:  # noqa: BLE001
        log.warning("baostock 不可用，改用东财公开接口：%s", exc)
        return EastmoneySource()
