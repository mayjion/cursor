"""串联更新、扫描、持仓状态机和推送。任务用文件锁避免两套进程同时跑。"""

from __future__ import annotations

import fcntl
import logging
import threading
from logging.handlers import RotatingFileHandler
from typing import Any, Callable

from app.apattern import notify, pipeline, positions, scanner, store
from app.apattern.calendar_util import last_complete_month
from app.apattern.config import ROOT, db_path
from app.apattern.early_report import publish as publish_early_track
from app.apattern.industry_report import publish as publish_etf_report
from app.apattern.messages import daily_report, data_message, test_message
from app.apattern.rules import add_months, cap_is_small

log = logging.getLogger("apattern")
_THREAD = threading.Lock()
_STATE = {"running": False, "name": ""}
_LOCK_FH: Any = None


def setup_logging() -> None:
    logger = logging.getLogger("apattern")
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    path = ROOT / "data" / "logs" / "apattern.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(formatter)
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(stream)


def job_state() -> dict[str, Any]:
    return {"running": _STATE["running"], "name": _STATE["name"], "progress": store.get_meta("job_progress")}


def _acquire() -> bool:
    global _LOCK_FH
    if not _THREAD.acquire(blocking=False):
        return False
    path = db_path().parent / "apattern.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        _THREAD.release()
        return False
    _LOCK_FH = handle
    return True


def _release() -> None:
    global _LOCK_FH
    if _LOCK_FH is not None:
        fcntl.flock(_LOCK_FH.fileno(), fcntl.LOCK_UN)
        _LOCK_FH.close()
        _LOCK_FH = None
    if _THREAD.locked():
        _THREAD.release()


def start_job(name: str, fn: Callable[[], Any]) -> bool:
    if not _acquire():
        return False

    def wrap() -> None:
        try:
            _STATE["running"] = True
            _STATE["name"] = name
            store.set_meta("job_name", name)
            fn()
        except Exception as exc:  # noqa: BLE001
            log.exception("任务失败")
            store.set_meta("last_error", str(exc)[:400])
        finally:
            _STATE["running"] = False
            _STATE["name"] = ""
            store.set_meta("job_name", "")
            _release()

    threading.Thread(target=wrap, name=f"apattern-{name}", daemon=True).start()
    return True


def guarded(name: str, fn: Callable[[], Any]) -> None:
    if not _acquire():
        log.info("已有任务在跑，跳过 %s", name)
        return
    try:
        _STATE["running"] = True
        _STATE["name"] = name
        store.set_meta("job_name", name)
        fn()
    except Exception:
        log.exception("%s 失败", name)
        store.set_meta("last_error", "任务失败，详见 data/logs/apattern.log")
    finally:
        _STATE["running"] = False
        _STATE["name"] = ""
        store.set_meta("job_name", "")
        _release()


def run_exclusive(name: str, fn: Callable[[], Any]) -> Any:
    if not _acquire():
        raise RuntimeError("已有任务在跑。等它结束，或不要同时开两个回填。")
    try:
        _STATE["running"] = True
        _STATE["name"] = name
        store.set_meta("job_name", name)
        return fn()
    finally:
        _STATE["running"] = False
        _STATE["name"] = ""
        store.set_meta("job_name", "")
        _release()


def _months_due(complete: str, force: bool) -> list[str]:
    if force:
        return [complete]
    last = store.get_meta("last_scan_month")
    if not last:
        return [complete]
    if last >= complete:
        return []
    months: list[str] = []
    cursor = add_months(last, 1)
    for _ in range(24):
        if cursor > complete:
            break
        months.append(cursor)
        cursor = add_months(cursor, 1)
    return months


def _push(alerts: list[dict[str, Any]], *, immediate: bool = False) -> None:
    if alerts:
        notify.push(alerts, immediate=immediate)
    if not immediate:
        notify.flush()


def confirm_awaiting() -> list[dict[str, Any]]:
    waiting = store.list_awaiting()
    if not waiting:
        return []
    codes = list(dict.fromkeys(str(row["code"]) for row in waiting))
    pipeline.refresh_codes(codes, daily=True)
    alerts: list[dict[str, Any]] = []
    for row in store.list_awaiting():
        found, _watch, _near = scanner.scan_code(
            str(row["code"]), str(row.get("name") or row["code"]), str(row["cross_month"]), None
        )
        alerts.extend(found)
    return alerts


def _listed(rows: list[dict[str, Any]], caps: dict[str, float]) -> list[dict[str, Any]]:
    return [row for row in rows if not cap_is_small(caps.get(str(row.get("code") or "")))]


def _fresh_row(row: dict[str, Any], month: str) -> bool:
    if not month or str(row.get("cross_month") or "") != month:
        return False
    return scanner.still_fresh(str(row.get("code") or ""), month)


def build_daily_report() -> tuple[str, str, dict[str, Any]]:
    """用本地月线扫一遍，返回当天个股正文，不发信。"""
    store.init_db()
    day = store.now_iso()[:10]
    month = store.get_meta("last_complete_month") or last_complete_month()
    blocked = store.get_meta("scan_blocked") or ""
    scanned: dict[str, Any] | None = None
    if store.codes_with_history(36) and not blocked:
        scanned = scan_only(month, force=True, immediate=True)
        month = str(scanned.get("month") or month)
    caps = store.market_cap_map()
    confirmed = _listed(store.list_signals("confirmed", limit=300), caps)
    confirmed_recent = [row for row in confirmed if _fresh_row(row, month)]
    try:
        day_state = pipeline.ensure_recent_days()
        log.info("日线 %s", day_state)
    except Exception as exc:  # noqa: BLE001
        log.warning("日线更新失败，右侧名单用已入库的数据：%s", exc)
    pure, shorts = scanner.right_side_picks()
    surges = scanner.main_force_picks()
    title, body = daily_report(day, month, confirmed_recent, pure, shorts, surges)
    return title, body, {"day": day, "month": month, "scan": scanned}


def publish_daily_report() -> dict[str, Any]:
    """个股、行业 ETF、前夜赛道合成一封，主题为每日推荐。"""
    title, stock_body, meta = build_daily_report()
    pushed = _push_combined(stock_body, f"bundle:{meta['day']}")
    return {**meta, "title": title, "push": pushed}


def bundle_already_sent(day: str = "") -> bool:
    stamp = day or store.now_iso()[:10]
    with store.connect() as conn:
        row = conn.execute("SELECT 1 FROM notifications WHERE dedupe_key=?", (f"bundle:{stamp}",)).fetchone()
    return row is not None


def publish_saved_bundle(stock_body: str, dedupe_key: str) -> dict[str, Any]:
    """用已经生成的个股正文，配上当前的 ETF 和前夜赛道，发一封。"""
    return {"day": store.now_iso()[:10], "push": _push_combined(stock_body, dedupe_key)}


def _push_combined(stock_body: str, dedupe_key: str) -> dict[str, object]:
    from app.apattern.early_report import compose as compose_early
    from app.apattern.messages import combine_reports
    from app.value_screen.store import load_latest_run

    run = load_latest_run() or {}
    value_body = str(run.get("notice") or "价值筛选尚未跑过。规则 VALUE-SCREEN-1.6。")
    body = combine_reports(stock_body, publish_etf_report_body(), compose_early(), value_body)
    return notify.push(
        [{"kind": "bundle", "title": "每日推荐", "body": body, "dedupe_key": dedupe_key}],
        immediate=True,
    )


def publish_etf_report_body() -> str:
    from app.apattern.industry_report import compose as compose_etf

    return compose_etf()


def publish_industry_report() -> dict[str, Any]:
    """单独发行业 ETF。定时任务走合并信，主题同样是每日推荐。"""
    return {"day": store.now_iso()[:10], "push": publish_etf_report()}


def publish_early_report() -> dict[str, Any]:
    """单独发前夜赛道。定时任务走合并信，主题同样是每日推荐。"""
    return {"day": store.now_iso()[:10], "push": publish_early_track()}


def scan_only(month: str = "", force: bool = False, *, immediate: bool = False) -> dict[str, Any]:
    store.init_db()
    complete = month or store.get_meta("last_complete_month") or last_complete_month()
    if store.get_meta("scan_blocked") and not force:
        title, body = data_message(store.get_meta("scan_blocked"))
        _push(
            [{"kind": "data", "title": title, "body": body, "dedupe_key": f"data-block:{complete}"}],
            immediate=immediate,
        )
        return {"status": "blocked", "month": complete}
    months = [month] if month else _months_due(complete, force)
    alerts: list[dict[str, Any]] = []
    nears: list[dict[str, Any]] = []
    source = store.get_meta("data_source") or "local"
    for index, item in enumerate(months):
        result = scanner.scan_market(item, source, replace_watch=index == len(months) - 1)
        alerts.extend(result["alerts"])
        nears = list(result.get("nears") or [])
    alerts.extend(positions.mark_month(complete if not month else month))
    _push(alerts, immediate=immediate)
    return {"status": "ok", "month": complete, "alerts": len(alerts), "nears": nears}


def run_cycle(force: bool = False) -> dict[str, Any]:
    """定时任务。全市场下载只在新的已收盘月，或手动 force 时进行。"""
    store.init_db()
    alerts: list[dict[str, Any]] = []
    auto_ok = store.get_meta("allow_auto_scan") == "1"
    guessed = last_complete_month()
    should_fetch_all = force or (auto_ok and bool(_months_due(guessed, False)))
    if should_fetch_all:
        result = pipeline.backfill()
        complete = str(result["complete_month"])
        if result["blocked"]:
            title, body = data_message(str(result["blocked"]))
            alerts.append({"kind": "data", "title": title, "body": body, "dedupe_key": f"data-block:{complete}"})
            _push(alerts)
            return {"status": "blocked", "month": complete, **result}
        months = _months_due(complete, force)
        source = str(result["source"])
        for index, month in enumerate(months):
            scanned = scanner.scan_market(month, source, replace_watch=index == len(months) - 1)
            alerts.extend(scanned["alerts"])
    else:
        complete = store.get_meta("last_complete_month") or guessed
        if not auto_ok and not force:
            log.info("还没做过全市场回填，定时任务只更新持仓和待入场信号")
        active = store.active_codes()
        if active:
            pipeline.refresh_codes(active, daily=True)
            complete = store.get_meta("last_complete_month") or complete
    alerts.extend(confirm_awaiting())
    if complete:
        alerts.extend(positions.mark_month(complete))
    _push(alerts)
    status = "ok" if (force or auto_ok) else "waiting_backfill"
    return {"status": status, "month": complete, "alerts": len(alerts)}


def run_backfill(limit: int = 0, codes: list[str] | None = None) -> dict[str, Any]:
    store.init_db()
    result = pipeline.backfill(limit=limit, codes=codes)
    return result


def notify_test() -> dict[str, object]:
    store.init_db()
    title, body = test_message()
    return notify.push([{"kind": "test", "title": title, "body": body, "dedupe_key": f"test:{store.now_iso()}"}])


def status_text() -> str:
    store.init_db()
    cover = store.coverage_counts()
    scan = store.latest_scan() or {}
    lines = [
        f"股票池（上市） {cover['listed']}，月线不少于 36 根的 {cover['ready']}，K 线条数 {cover['bars']}",
        f"数据源 {store.get_meta('data_source') or '尚未拉取'}，最近完整月 {store.get_meta('last_complete_month') or '—'}",
        f"最近扫描月 {store.get_meta('last_scan_month') or '—'}，时间 {store.get_meta('last_scan_at') or '—'}",
        f"自动全市场扫描 {'已允许' if store.get_meta('allow_auto_scan') == '1' else '未允许，需先无参数回填一次'}",
        f"观察清单 {store.watch_count()}，信号 {store.count_signals()}，其中已确认 {store.count_signals('confirmed')}",
        f"进度 {store.get_meta('job_progress') or '—'}",
        f"拦截 {store.get_meta('scan_blocked') or '无'}",
        f"最近错误 {store.get_meta('last_error') or '无'}",
        f"最近扫描状态 {scan.get('status') or '—'}",
    ]
    return "\n".join(lines)
