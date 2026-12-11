from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from app.apattern.config import db_path

_LOCK = threading.RLock()
_SHANGHAI = ZoneInfo("Asia/Shanghai")


def now_iso() -> str:
    return datetime.now(_SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")


def today_shanghai() -> datetime:
    return datetime.now(_SHANGHAI)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        conn = sqlite3.connect(path, timeout=60)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _all(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(sql, args).fetchall()]


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS stocks (
              code TEXT PRIMARY KEY,
              name TEXT,
              list_date TEXT,
              delist_date TEXT,
              status TEXT,
              industry TEXT,
              updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS bars_month (
              code TEXT NOT NULL,
              month TEXT NOT NULL,
              trade_date TEXT,
              open REAL,
              high REAL,
              low REAL,
              close REAL,
              volume REAL,
              adjust_flag TEXT NOT NULL,
              source TEXT NOT NULL,
              is_complete INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY (code, month)
            );

            CREATE TABLE IF NOT EXISTS bars_day (
              code TEXT NOT NULL,
              trade_date TEXT NOT NULL,
              open REAL,
              high REAL,
              low REAL,
              close REAL,
              volume REAL,
              source TEXT,
              PRIMARY KEY (code, trade_date)
            );

            CREATE TABLE IF NOT EXISTS sync_state (
              code TEXT PRIMARY KEY,
              monthly_until TEXT,
              last_error TEXT,
              updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS code_flags (
              code TEXT PRIMARY KEY,
              ok INTEGER NOT NULL,
              reason TEXT,
              checked_at TEXT
            );

            CREATE TABLE IF NOT EXISTS signals (
              id INTEGER PRIMARY KEY,
              code TEXT NOT NULL,
              name TEXT,
              cross_month TEXT NOT NULL,
              dif REAL,
              dea REAL,
              preview_pct REAL,
              pct_rank REAL,
              signal_close REAL,
              entry_month TEXT,
              entry_date TEXT,
              theoretical_entry REAL,
              status TEXT NOT NULL,
              note TEXT,
              scan_id INTEGER,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE (code, cross_month)
            );

            CREATE TABLE IF NOT EXISTS signal_snapshots (
              signal_id INTEGER PRIMARY KEY,
              months_json TEXT NOT NULL,
              closes_json TEXT NOT NULL,
              param_version TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS watchlist (
              code TEXT PRIMARY KEY,
              name TEXT,
              as_of_month TEXT,
              dif REAL,
              dea REAL,
              pct_rank REAL,
              price REAL,
              is_estimate INTEGER NOT NULL,
              updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS positions (
              id INTEGER PRIMARY KEY,
              code TEXT NOT NULL,
              name TEXT,
              signal_id INTEGER,
              entry_date TEXT NOT NULL,
              entry_month TEXT NOT NULL,
              entry_price REAL NOT NULL,
              theoretical_entry REAL,
              qty_ratio REAL NOT NULL DEFAULT 0.5,
              quality TEXT NOT NULL DEFAULT 'high',
              status TEXT NOT NULL DEFAULT 'open',
              add_price REAL,
              add_date TEXT,
              add_month TEXT,
              exit_date TEXT,
              exit_price REAL,
              exit_reason TEXT,
              note TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS position_events (
              id INTEGER PRIMARY KEY,
              position_id INTEGER NOT NULL,
              month TEXT NOT NULL,
              event TEXT NOT NULL,
              close_price REAL,
              threshold REAL,
              note TEXT,
              created_at TEXT NOT NULL,
              UNIQUE (position_id, month, event)
            );

            CREATE TABLE IF NOT EXISTS notifications (
              id INTEGER PRIMARY KEY,
              kind TEXT NOT NULL,
              title TEXT NOT NULL,
              body TEXT NOT NULL,
              dedupe_key TEXT UNIQUE,
              created_at TEXT NOT NULL,
              deliver_after TEXT,
              sent_at TEXT,
              sent_json TEXT
            );

            CREATE TABLE IF NOT EXISTS scans (
              id INTEGER PRIMARY KEY,
              started_at TEXT,
              finished_at TEXT,
              as_of_month TEXT,
              param_version TEXT,
              source TEXT,
              stock_count INTEGER,
              signal_count INTEGER,
              watch_count INTEGER,
              status TEXT,
              error TEXT
            );

            CREATE TABLE IF NOT EXISTS meta (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );
            """
        )
        columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(stocks)")}
        if "market_cap_yi" not in columns:
            conn.execute("ALTER TABLE stocks ADD COLUMN market_cap_yi REAL")


def set_meta(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_meta(key: str, default: str = "") -> str:
    with connect() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return str(row["value"]) if row else default


def upsert_stocks(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    stamp = now_iso()
    payload = [
        (
            row["code"],
            row.get("name") or row["code"],
            row.get("list_date") or "",
            row.get("delist_date") or "",
            row.get("status") or "listed",
            row.get("industry") or "",
            stamp,
        )
        for row in rows
    ]
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO stocks(code, name, list_date, delist_date, status, industry, updated_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
              name=excluded.name,
              list_date=CASE WHEN excluded.list_date<>'' THEN excluded.list_date ELSE stocks.list_date END,
              delist_date=CASE WHEN excluded.delist_date<>'' THEN excluded.delist_date ELSE stocks.delist_date END,
              status=excluded.status,
              industry=CASE WHEN excluded.industry<>'' THEN excluded.industry ELSE stocks.industry END,
              updated_at=excluded.updated_at
            """,
            payload,
        )
    return len(payload)


def set_market_caps(caps: dict[str, float]) -> None:
    if not caps:
        return
    with connect() as conn:
        conn.executemany(
            "UPDATE stocks SET market_cap_yi=? WHERE code=?",
            [(float(cap), code) for code, cap in caps.items()],
        )


def market_cap_map() -> dict[str, float]:
    with connect() as conn:
        rows = conn.execute("SELECT code, market_cap_yi FROM stocks WHERE market_cap_yi IS NOT NULL")
        return {str(row["code"]): float(row["market_cap_yi"]) for row in rows}


def mark_missing_listed(seen: list[str]) -> int:
    if len(seen) < 1000:
        return 0
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS seen_codes")
        conn.execute("CREATE TEMP TABLE seen_codes(code TEXT PRIMARY KEY)")
        conn.executemany("INSERT OR IGNORE INTO seen_codes(code) VALUES(?)", [(code,) for code in seen])
        cur = conn.execute(
            """
            UPDATE stocks SET status='absent', updated_at=?
            WHERE status='listed' AND code NOT IN (SELECT code FROM seen_codes)
            """,
            (now_iso(),),
        )
        return int(cur.rowcount)


def codes_with_history(min_bars: int = 36) -> list[str]:
    with connect() as conn:
        return [
            row["code"]
            for row in conn.execute(
                """
                SELECT code FROM bars_month
                WHERE is_complete=1
                GROUP BY code
                HAVING COUNT(*)>=?
                ORDER BY code
                """,
                (min_bars,),
            )
        ]


def list_stock_codes(include_positions: bool = True) -> list[str]:
    with connect() as conn:
        codes = [row["code"] for row in conn.execute("SELECT code FROM stocks WHERE status!='absent' ORDER BY code")]
        extra: list[str] = []
        if include_positions:
            extra = [row["code"] for row in conn.execute("SELECT DISTINCT code FROM positions WHERE status!='closed'")]
    return list(dict.fromkeys([*codes, *extra]))


def count_signals(status: str = "") -> int:
    sql = "SELECT COUNT(*) AS n FROM signals"
    args: tuple[Any, ...] = ()
    if status:
        sql += " WHERE status=?"
        args = (status,)
    with connect() as conn:
        return int(conn.execute(sql, args).fetchone()["n"])


def stock_map() -> dict[str, dict[str, Any]]:
    with connect() as conn:
        rows = _all(conn, "SELECT * FROM stocks")
    return {row["code"]: row for row in rows}


def upsert_month_bars(code: str, bars: list[dict[str, Any]]) -> int:
    if not bars:
        return 0
    payload = [
        (
            code,
            bar["month"],
            bar.get("trade_date") or "",
            bar["open"],
            bar["high"],
            bar["low"],
            bar["close"],
            bar.get("volume"),
            bar.get("adjust_flag") or "qfq",
            bar.get("source") or "",
            int(bar.get("is_complete") or 0),
        )
        for bar in bars
    ]
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO bars_month(
              code, month, trade_date, open, high, low, close, volume, adjust_flag, source, is_complete
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(code, month) DO UPDATE SET
              trade_date=excluded.trade_date,
              open=excluded.open,
              high=excluded.high,
              low=excluded.low,
              close=excluded.close,
              volume=excluded.volume,
              adjust_flag=excluded.adjust_flag,
              source=excluded.source,
              is_complete=excluded.is_complete
            """,
            payload,
        )
        last_month = max(bar["month"] for bar in bars)
        conn.execute(
            """
            INSERT INTO sync_state(code, monthly_until, last_error, updated_at)
            VALUES(?, ?, '', ?)
            ON CONFLICT(code) DO UPDATE SET
              monthly_until=excluded.monthly_until,
              last_error='',
              updated_at=excluded.updated_at
            """,
            (code, last_month, now_iso()),
        )
    return len(payload)


def mark_sync_error(code: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO sync_state(code, monthly_until, last_error, updated_at)
            VALUES(?, '', ?, ?)
            ON CONFLICT(code) DO UPDATE SET last_error=excluded.last_error, updated_at=excluded.updated_at
            """,
            (code, message[:400], now_iso()),
        )


def sync_until(code: str) -> str:
    with connect() as conn:
        row = conn.execute("SELECT monthly_until FROM sync_state WHERE code=?", (code,)).fetchone()
    return str(row["monthly_until"]) if row and row["monthly_until"] else ""


def set_complete_until(month: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE bars_month SET is_complete=1 WHERE month<=?", (month,))
        conn.execute("UPDATE bars_month SET is_complete=0 WHERE month>?", (month,))


def month_bars(code: str, complete_only: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM bars_month WHERE code=?"
    if complete_only:
        sql += " AND is_complete=1"
    sql += " ORDER BY month"
    with connect() as conn:
        return _all(conn, sql, (code,))


def latest_month_bar(code: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM bars_month WHERE code=? ORDER BY month DESC LIMIT 1",
            (code,),
        ).fetchone()
    return dict(row) if row else None


def month_bar(code: str, month: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM bars_month WHERE code=? AND month=?",
            (code, month),
        ).fetchone()
    return dict(row) if row else None


def upsert_day_bars(code: str, bars: list[dict[str, Any]]) -> None:
    if not bars:
        return
    payload = [
        (
            code,
            bar["trade_date"],
            bar["open"],
            bar["high"],
            bar["low"],
            bar["close"],
            bar.get("volume"),
            bar.get("source") or "",
        )
        for bar in bars
    ]
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO bars_day(code, trade_date, open, high, low, close, volume, source)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(code, trade_date) DO UPDATE SET
              open=excluded.open, high=excluded.high, low=excluded.low,
              close=excluded.close, volume=excluded.volume, source=excluded.source
            """,
            payload,
        )


def day_series() -> dict[str, list[dict[str, Any]]]:
    """每只股票的日线，按日期从早到晚。只取选票要用的收盘和成交量。"""
    grouped: dict[str, list[dict[str, Any]]] = {}
    with connect() as conn:
        rows = conn.execute(
            "SELECT code, trade_date, close, volume FROM bars_day ORDER BY code, trade_date"
        )
        for row in rows:
            grouped.setdefault(str(row["code"]), []).append(
                {"trade_date": row["trade_date"], "close": row["close"], "volume": row["volume"]}
            )
    return grouped


def latest_day_date() -> str:
    with connect() as conn:
        row = conn.execute("SELECT MAX(trade_date) AS day FROM bars_day").fetchone()
    return str(row["day"] or "") if row else ""


def first_day_open(code: str, month: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT trade_date, open FROM bars_day
            WHERE code=? AND trade_date LIKE ?
            ORDER BY trade_date LIMIT 1
            """,
            (code, f"{month}%"),
        ).fetchone()
    return dict(row) if row else None


def set_code_flag(code: str, ok: bool, reason: str = "") -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO code_flags(code, ok, reason, checked_at) VALUES(?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET ok=excluded.ok, reason=excluded.reason, checked_at=excluded.checked_at
            """,
            (code, 1 if ok else 0, reason[:300], now_iso()),
        )


def flag_reason(code: str) -> str:
    with connect() as conn:
        row = conn.execute("SELECT ok, reason FROM code_flags WHERE code=?", (code,)).fetchone()
    if row is None or int(row["ok"]) == 1:
        return ""
    return str(row["reason"] or "校验失败")


def coverage_counts() -> dict[str, int]:
    with connect() as conn:
        stocks = conn.execute("SELECT COUNT(*) AS n FROM stocks WHERE status='listed'").fetchone()["n"]
        ready = conn.execute(
            """
            SELECT COUNT(*) AS n FROM (
              SELECT code FROM bars_month WHERE is_complete=1 GROUP BY code HAVING COUNT(*)>=36
            )
            """
        ).fetchone()["n"]
        bars = conn.execute("SELECT COUNT(*) AS n FROM bars_month").fetchone()["n"]
    return {"listed": int(stocks), "ready": int(ready), "bars": int(bars)}


def get_signal(code: str, cross_month: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM signals WHERE code=? AND cross_month=?",
            (code, cross_month),
        ).fetchone()
    return dict(row) if row else None


def latest_confirmed_before(code: str, cross_month: str) -> str:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT cross_month FROM signals
            WHERE code=? AND status='confirmed' AND cross_month<?
            ORDER BY cross_month DESC LIMIT 1
            """,
            (code, cross_month),
        ).fetchone()
    return str(row["cross_month"]) if row else ""


def insert_signal(row: dict[str, Any]) -> int | None:
    stamp = now_iso()
    with connect() as conn:
        before = conn.total_changes
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO signals(
              code, name, cross_month, dif, dea, preview_pct, pct_rank, signal_close,
              entry_month, entry_date, theoretical_entry, status, note, scan_id, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["code"],
                row.get("name") or "",
                row["cross_month"],
                row.get("dif"),
                row.get("dea"),
                row.get("preview_pct"),
                row.get("pct_rank"),
                row.get("signal_close"),
                row.get("entry_month") or "",
                row.get("entry_date") or "",
                row.get("theoretical_entry"),
                row["status"],
                row.get("note") or "",
                row.get("scan_id"),
                stamp,
                stamp,
            ),
        )
        if conn.total_changes == before:
            return None
        return int(cur.lastrowid)


def update_signal(signal_id: int, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = now_iso()
    keys = list(fields)
    sql = "UPDATE signals SET " + ", ".join(f"{key}=?" for key in keys) + " WHERE id=?"
    with connect() as conn:
        conn.execute(sql, (*[fields[key] for key in keys], signal_id))


def save_snapshot(signal_id: int, months: list[str], closes: list[float], param_version: str) -> None:
    import json

    with connect() as conn:
        conn.execute(
            """
            INSERT INTO signal_snapshots(signal_id, months_json, closes_json, param_version)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(signal_id) DO UPDATE SET
              months_json=excluded.months_json,
              closes_json=excluded.closes_json,
              param_version=excluded.param_version
            """,
            (signal_id, json.dumps(months), json.dumps(closes), param_version),
        )


def signal_snapshot(signal_id: int) -> dict[str, Any] | None:
    import json

    with connect() as conn:
        row = conn.execute("SELECT * FROM signal_snapshots WHERE signal_id=?", (signal_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    data["months"] = json.loads(data.pop("months_json"))
    data["closes"] = json.loads(data.pop("closes_json"))
    return data


def list_signals_between(start: str, end: str) -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(
            conn,
            """
            SELECT * FROM signals
            WHERE cross_month>=? AND cross_month<=?
            ORDER BY cross_month, code
            """,
            (start, end),
        )


def list_signals(status: str = "", limit: int = 300) -> list[dict[str, Any]]:
    sql = "SELECT * FROM signals"
    args: tuple[Any, ...] = ()
    if status:
        sql += " WHERE status=?"
        args = (status,)
    sql += " ORDER BY cross_month DESC, pct_rank IS NULL, pct_rank, code LIMIT ?"
    args = (*args, limit)
    with connect() as conn:
        return _all(conn, sql, args)


def list_awaiting() -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(conn, "SELECT * FROM signals WHERE status='awaiting_entry' ORDER BY code")


def get_signal_by_id(signal_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
    return dict(row) if row else None


def replace_watch(rows: list[dict[str, Any]]) -> None:
    stamp = now_iso()
    with connect() as conn:
        conn.execute("DELETE FROM watchlist")
        conn.executemany(
            """
            INSERT INTO watchlist(code, name, as_of_month, dif, dea, pct_rank, price, is_estimate, updated_at)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["code"],
                    row.get("name") or "",
                    row.get("as_of_month") or "",
                    row.get("dif"),
                    row.get("dea"),
                    row.get("pct_rank"),
                    row.get("price"),
                    1 if row.get("is_estimate") else 0,
                    stamp,
                )
                for row in rows
            ],
        )


def list_watch(limit: int = 200, offset: int = 0) -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(
            conn,
            "SELECT * FROM watchlist ORDER BY pct_rank, code LIMIT ? OFFSET ?",
            (limit, offset),
        )


def watch_count() -> int:
    with connect() as conn:
        return int(conn.execute("SELECT COUNT(*) AS n FROM watchlist").fetchone()["n"])


def open_position(row: dict[str, Any]) -> int:
    stamp = now_iso()
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO positions(
              code, name, signal_id, entry_date, entry_month, entry_price, theoretical_entry,
              qty_ratio, quality, status, note, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, 0.5, 'high', 'open', ?, ?, ?)
            """,
            (
                row["code"],
                row.get("name") or "",
                row.get("signal_id"),
                row["entry_date"],
                row["entry_month"],
                row["entry_price"],
                row.get("theoretical_entry"),
                row.get("note") or "",
                stamp,
                stamp,
            ),
        )
        return int(cur.lastrowid)


def update_position(position_id: int, **fields: Any) -> None:
    fields["updated_at"] = now_iso()
    keys = list(fields)
    sql = "UPDATE positions SET " + ", ".join(f"{key}=?" for key in keys) + " WHERE id=?"
    with connect() as conn:
        conn.execute(sql, (*[fields[key] for key in keys], position_id))


def add_position_event(
    position_id: int,
    month: str,
    event: str,
    close_price: float | None,
    threshold: float | None,
    note: str,
) -> int | None:
    with connect() as conn:
        before = conn.total_changes
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO position_events(position_id, month, event, close_price, threshold, note, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (position_id, month, event, close_price, threshold, note, now_iso()),
        )
        if conn.total_changes == before:
            return None
        return int(cur.lastrowid)


def list_positions(include_closed: bool = True) -> list[dict[str, Any]]:
    sql = "SELECT * FROM positions"
    if not include_closed:
        sql += " WHERE status!='closed'"
    sql += " ORDER BY CASE status WHEN 'pending_stop' THEN 0 WHEN 'pending_add' THEN 1 WHEN 'pending_exit' THEN 2 WHEN 'open' THEN 3 ELSE 4 END, id DESC"
    with connect() as conn:
        return _all(conn, sql)


def get_position(position_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM positions WHERE id=?", (position_id,)).fetchone()
    return dict(row) if row else None


def active_codes() -> list[str]:
    with connect() as conn:
        pos = [row["code"] for row in conn.execute("SELECT code FROM positions WHERE status!='closed'")]
        waiting = [row["code"] for row in conn.execute("SELECT code FROM signals WHERE status='awaiting_entry'")]
    return list(dict.fromkeys([*pos, *waiting]))


def add_notification(kind: str, title: str, body: str, dedupe_key: str, deliver_after: str | None) -> int | None:
    with connect() as conn:
        before = conn.total_changes
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO notifications(kind, title, body, dedupe_key, created_at, deliver_after)
            VALUES(?, ?, ?, ?, ?, ?)
            """,
            (kind, title, body, dedupe_key, now_iso(), deliver_after),
        )
        if conn.total_changes == before:
            return None
        return int(cur.lastrowid)


def list_unsent(now_text: str) -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(
            conn,
            """
            SELECT * FROM notifications
            WHERE sent_at IS NULL AND (deliver_after IS NULL OR deliver_after<=?)
            ORDER BY id
            """,
            (now_text,),
        )


def mark_sent(ids: list[int], sent_json: str) -> None:
    if not ids:
        return
    stamp = now_iso()
    with connect() as conn:
        conn.executemany(
            "UPDATE notifications SET sent_at=?, sent_json=? WHERE id=?",
            [(stamp, sent_json, item) for item in ids],
        )


def mark_unsent(ids: list[int]) -> None:
    if not ids:
        return
    with connect() as conn:
        conn.executemany(
            "UPDATE notifications SET sent_at=NULL, sent_json=NULL WHERE id=?",
            [(item,) for item in ids],
        )


def list_notifications(limit: int = 40) -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(conn, "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))


def start_scan(month: str, source: str, param_version: str) -> int:
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO scans(started_at, as_of_month, param_version, source, status)
            VALUES(?, ?, ?, ?, 'running')
            """,
            (now_iso(), month, param_version, source),
        )
        return int(cur.lastrowid)


def finish_scan(scan_id: int, **fields: Any) -> None:
    fields["finished_at"] = now_iso()
    keys = list(fields)
    sql = "UPDATE scans SET " + ", ".join(f"{key}=?" for key in keys) + " WHERE id=?"
    with connect() as conn:
        conn.execute(sql, (*[fields[key] for key in keys], scan_id))


def latest_scan() -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def list_closed_positions() -> list[dict[str, Any]]:
    with connect() as conn:
        return _all(conn, "SELECT * FROM positions WHERE status='closed' ORDER BY exit_date")
