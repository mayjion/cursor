from __future__ import annotations

import csv
import io
import os
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.apattern import positions, service, store
from app.apattern.chart import line_chart
from app.apattern.config import channel_status, server_bind
from app.apattern.indicators import macd_frame
from app.apattern.rules import (
    HOLD_MONTHS,
    account_return,
    add_price,
    held_months,
    position_return,
    replay,
    stop_price,
)
from app.apattern.sources import is_a_share

WEB = __file__.rsplit("/", 1)[0]
templates = Jinja2Templates(directory=f"{WEB}/templates")


def _blank(value: object) -> bool:
    return value is None or value == ""


def _px(value: object) -> str:
    if _blank(value):
        return "—"
    return f"{float(value):.2f}"


def _pct(value: object) -> str:
    if _blank(value):
        return "—"
    return f"{float(value):.1f}%"


def _ret(value: object) -> str:
    if _blank(value):
        return "—"
    return f"{float(value) * 100:.1f}%"


templates.env.filters["px"] = _px
templates.env.filters["pct"] = _pct
templates.env.filters["ret"] = _ret

LABELS = {
    "awaiting_entry": "待次月开盘确认",
    "confirmed": "已确认，可入场",
    "rejected_pct": "分位未达标",
    "deduped": "12个月内已提示过",
    "insufficient": "历史不足",
    "open": "持有",
    "pending_add": "待确认补仓",
    "pending_stop": "待确认止损",
    "pending_exit": "待确认平仓",
    "closed": "已平仓",
    "high": "高质",
    "low": "低质",
    "stop": "止损",
    "expiry": "到期",
    "manual": "手动",
    "add": "补仓",
}


def _label(value: object) -> str:
    return LABELS.get(str(value), str(value or "—"))


templates.env.filters["label"] = _label

app = FastAPI(title="A形态监控", version="1.0.0", description="仅本机访问的 A 股月线信号与持仓提醒")
app.mount("/static", StaticFiles(directory=f"{WEB}/static"), name="static")


@app.on_event("startup")
def _startup() -> None:
    store.init_db()
    service.setup_logging()
    if os.environ.get("APATTERN_NO_SCHEDULER") == "1":
        return
    from app.apattern.scheduler import start

    app.state.scheduler = start()


@app.on_event("shutdown")
def _shutdown() -> None:
    scheduler = getattr(app.state, "scheduler", None)
    if scheduler is not None:
        scheduler.shutdown(wait=False)


def _go(path: str, msg: str) -> RedirectResponse:
    join = "&" if "?" in path else "?"
    return RedirectResponse(f"{path}{join}msg={quote(msg)}", status_code=303)


def _position_view(pos: dict) -> dict:
    # 入场月之前的收盘不能拿来算浮盈，否则会把建仓前的价格当成现价。
    bars = [bar for bar in store.month_bars(str(pos["code"])) if str(bar["month"]) >= str(pos["entry_month"])]
    bar = bars[-1] if bars else None
    last = float(bar["close"]) if bar else None
    entry = float(pos["entry_price"])
    added = pos["quality"] == "low" or pos.get("add_price") is not None
    pnl = position_return(entry, last, bool(added), pos.get("add_price")) if last else None
    stop = stop_price(entry) if added or pos["status"] == "pending_add" else None
    view = dict(pos)
    view.update(
        {
            "last": last,
            "last_month": bar["month"] if bar else "",
            "pnl": pnl,
            "stop": stop,
            "add_line": add_price(entry),
            "held": held_months(str(pos["entry_month"]), str(bar["month"])) if bar else None,
            "left": None,
        }
    )
    if view["held"] is not None:
        view["left"] = max(0, HOLD_MONTHS - int(view["held"]))
    if last and stop:
        view["dist"] = last / stop - 1
    else:
        view["dist"] = None
    return view


@app.get("/api/health")
def health() -> dict:
    cover = store.coverage_counts()
    return {
        "ok": True,
        "coverage": cover,
        "last_scan_month": store.get_meta("last_scan_month"),
        "channels": channel_status(),
        "job": service.job_state(),
    }


@app.get("/", response_class=HTMLResponse)
def home(request: Request, msg: str = "") -> HTMLResponse:
    store.init_db()
    positions_view = [_position_view(row) for row in store.list_positions()]
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "title": "首页",
            "msg": msg,
            "job": service.job_state(),
            "channels": channel_status(),
            "coverage": store.coverage_counts(),
            "meta": {
                "source": store.get_meta("data_source") or "尚未拉取",
                "complete": store.get_meta("last_complete_month") or "—",
                "scan": store.get_meta("last_scan_month") or "—",
                "scan_at": store.get_meta("last_scan_at") or "—",
                "auto": store.get_meta("allow_auto_scan") == "1",
                "blocked": store.get_meta("scan_blocked"),
                "error": store.get_meta("last_error"),
                "progress": store.get_meta("job_progress"),
            },
            "signals": store.list_signals("confirmed", limit=80) + store.list_signals("awaiting_entry", limit=80),
            "rejected": store.count_signals("rejected_pct"),
            "watch_count": store.watch_count(),
            "watch_top": store.list_watch(limit=8),
            "positions": positions_view,
            "notes": store.list_notifications(limit=15),
        },
    )


@app.get("/watch", response_class=HTMLResponse)
def watch(request: Request, page: int = 1) -> HTMLResponse:
    store.init_db()
    page = max(1, page)
    size = 200
    return templates.TemplateResponse(
        request,
        "watch.html",
        {
            "title": "观察清单",
            "rows": store.list_watch(limit=size, offset=(page - 1) * size),
            "page": page,
            "total": store.watch_count(),
            "size": size,
        },
    )


@app.get("/signals/{signal_id}", response_class=HTMLResponse)
def signal_detail(request: Request, signal_id: int) -> HTMLResponse:
    store.init_db()
    row = store.get_signal_by_id(signal_id)
    if row is None:
        return templates.TemplateResponse(request, "missing.html", {"title": "没有这条信号"}, status_code=404)
    snap = store.signal_snapshot(signal_id)
    if snap:
        months = [str(item) for item in snap["months"]]
        closes = [float(item) for item in snap["closes"]]
        note = "图使用信号落库时的前复权快照，方便事后复算。"
    else:
        bars = [bar for bar in store.month_bars(str(row["code"]), complete_only=True) if bar["month"] <= row["cross_month"]]
        months = [str(bar["month"]) for bar in bars]
        closes = [float(bar["close"]) for bar in bars]
        note = "图使用当前库里的前复权月线。公司行为后，历史价格可能被重新调整。"
    chart = ""
    macd = ""
    table: list[dict] = []
    if len(closes) >= 2:
        frame = macd_frame(months, closes)
        mark = next((i for i, month in enumerate(months) if month == row["cross_month"]), None)
        chart = line_chart([float(item) for item in frame["close"]], mark=mark)
        macd = line_chart([None if value != value else float(value) for value in frame["dif"]], mark=mark, stroke="#0f766e")
        dea = line_chart([None if value != value else float(value) for value in frame["dea"]], mark=mark, stroke="#b45309")
        tail = frame.tail(24)
        for _, item in tail.iterrows():
            table.append(
                {
                    "month": item["month"],
                    "close": item["close"],
                    "dif": None if item["dif"] != item["dif"] else item["dif"],
                    "dea": None if item["dea"] != item["dea"] else item["dea"],
                }
            )
    else:
        dea = ""
    return templates.TemplateResponse(
        request,
        "signal.html",
        {"title": f"{row['name']} {row['code']}", "row": row, "chart": chart, "macd": macd, "dea": dea, "table": table, "note": note},
    )


@app.get("/review", response_class=HTMLResponse)
def review(request: Request) -> HTMLResponse:
    store.init_db()
    paper = []
    for sig in store.list_signals("confirmed", limit=500):
        if not sig.get("theoretical_entry") or not sig.get("entry_month"):
            continue
        bars = [(str(bar["month"]), float(bar["close"])) for bar in store.month_bars(str(sig["code"]), complete_only=True)]
        result = replay(bars, str(sig["entry_month"]), float(sig["theoretical_entry"]))
        paper.append({**sig, **result})
    paper_closed = [row for row in paper if row.get("position_return") is not None]
    actual = []
    for pos in store.list_closed_positions():
        if not pos.get("exit_price"):
            continue
        added = pos["quality"] == "low" or pos.get("add_price") is not None
        actual.append(
            {
                **pos,
                "position_return": position_return(float(pos["entry_price"]), float(pos["exit_price"]), bool(added), pos.get("add_price")),
                "account_return": account_return(float(pos["entry_price"]), float(pos["exit_price"]), bool(added), pos.get("add_price")),
            }
        )
    return templates.TemplateResponse(
        request,
        "review.html",
        {
            "title": "复盘",
            "paper": paper,
            "paper_stats": _stats(paper_closed),
            "actual": actual,
            "actual_stats": _stats(actual),
        },
    )


def _stats(rows: list[dict]) -> dict[str, float | int | None]:
    rets = [float(row["position_return"]) for row in rows if row.get("position_return") is not None]
    accounts = [float(row["account_return"]) for row in rows if row.get("account_return") is not None]
    if not rets:
        return {"n": 0, "win": None, "avg": None, "account": None}
    return {
        "n": len(rets),
        "win": sum(item > 0 for item in rets) / len(rets),
        "avg": sum(rets) / len(rets),
        "account": sum(accounts) / len(accounts) if accounts else None,
    }


def _csv(filename: str, header: list[str], rows: list[list[object]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    body = "\ufeff" + buffer.getvalue()
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/export/signals.csv")
def export_signals() -> Response:
    store.init_db()
    rows = []
    for row in store.list_signals(limit=5000):
        rows.append(
            [
                row["code"],
                row["name"],
                row["cross_month"],
                row["status"],
                row["dif"],
                row["dea"],
                row["preview_pct"],
                row["pct_rank"],
                row["signal_close"],
                row["entry_month"],
                row["entry_date"],
                row["theoretical_entry"],
            ]
        )
    return _csv(
        "signals.csv",
        ["代码", "名称", "金叉月", "状态", "DIF", "DEA", "预估分位", "入场分位", "信号月收盘", "入场月", "入场日", "理论入场价"],
        rows,
    )


@app.get("/export/positions.csv")
def export_positions() -> Response:
    store.init_db()
    rows = []
    for row in (_position_view(item) for item in store.list_positions()):
        rows.append(
            [
                row["id"],
                row["code"],
                row["name"],
                row["status"],
                row["quality"],
                row["entry_date"],
                row["entry_price"],
                row["qty_ratio"],
                row["add_price"],
                row["stop"],
                row["last"],
                row["pnl"],
                row["exit_date"],
                row["exit_price"],
                row["exit_reason"],
            ]
        )
    return _csv(
        "positions.csv",
        ["编号", "代码", "名称", "状态", "质量", "入场日", "入场价", "仓位", "补仓价", "止损线", "最近收盘", "浮盈", "退出日", "退出价", "退出原因"],
        rows,
    )


@app.post("/positions/open")
def open_position(code: str = Form(...), price: float = Form(...), entry_date: str = Form(...), name: str = Form("")) -> RedirectResponse:
    try:
        if not is_a_share(code.strip()):
            raise ValueError("请填写 6 位 A 股代码")
        positions.open_manual(code.strip(), entry_date, price, name.strip())
    except ValueError as exc:
        return _go("/", str(exc))
    return _go("/", "已录入半仓，之后按月收盘跟踪")


@app.post("/positions/{position_id}/fill")
def fill_position(
    position_id: int,
    action: str = Form(...),
    price: float = Form(0),
    trade_date: str = Form(""),
) -> RedirectResponse:
    try:
        positions.fill(position_id, action, price, trade_date)
    except ValueError as exc:
        return _go("/", str(exc))
    return _go("/", "持仓已更新")


@app.post("/jobs/scan")
def job_scan() -> RedirectResponse:
    store.init_db()
    ok = service.start_job("scan", lambda: service.scan_only(force=True))
    if not ok:
        return _go("/", "已有任务在跑")
    return _go("/", "已开始用本地行情扫描，刷新页面看进度")


@app.post("/jobs/backfill")
def job_backfill(confirm: str = Form("")) -> RedirectResponse:
    if confirm != "1":
        return _go("/", "请先勾选确认，全市场下载会比较久")
    store.init_db()
    ok = service.start_job("backfill", lambda: service.run_cycle(force=True))
    if not ok:
        return _go("/", "已有任务在跑")
    return _go("/", "已开始全市场更新。首次可能要一小时以上，完成后才会推送")


@app.post("/jobs/notify-test")
def job_notify() -> RedirectResponse:
    try:
        result = service.notify_test()
    except Exception as exc:  # noqa: BLE001
        return _go("/", f"测试失败：{exc}")
    return _go("/", f"测试已写入收件箱：{result}")
