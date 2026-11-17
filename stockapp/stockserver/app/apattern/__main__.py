from __future__ import annotations

import argparse
import sys

from app.apattern import positions, service, store


def _codes(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A股月线 A 形态监控")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="启动本机面板和定时任务")
    sub.add_parser("daily", help="手动跑一轮定时任务")
    backfill = sub.add_parser("backfill", help="回填月线，中断后可再跑")
    backfill.add_argument("--limit", type=int, default=0, help="只抓前 N 只，0 表示全部")
    backfill.add_argument("--codes", default="", help="逗号分隔代码，例如 600436,000001")
    sub.add_parser("sync", help="只同步股票池")
    scan = sub.add_parser("scan", help="用已入库的月线扫描")
    scan.add_argument("--month", default="", help="指定金叉月 YYYY-MM")
    scan.add_argument("--force", action="store_true")
    sub.add_parser("notify-test", help="发一条测试到手机")
    sub.add_parser("status", help="查看覆盖和最近一次扫描")
    opened = sub.add_parser("open", help="录入已经买入的半仓")
    opened.add_argument("--code", required=True)
    opened.add_argument("--date", required=True, help="实际成交日 YYYY-MM-DD")
    opened.add_argument("--price", required=True, type=float)
    opened.add_argument("--name", default="")
    mark = sub.add_parser("mark", help="按某个月的收盘更新持仓")
    mark.add_argument("--month", default="", help="YYYY-MM，默认最近一个完整月")
    filled = sub.add_parser("fill", help="确认补仓、平仓，或本轮不做")
    filled.add_argument("--id", required=True, type=int)
    filled.add_argument("--action", required=True, choices=["add", "exit", "dismiss"])
    filled.add_argument("--price", type=float, default=0)
    filled.add_argument("--date", default="")
    return parser


def main(argv: list[str] | None = None) -> None:
    service.setup_logging()
    store.init_db()
    args = build_parser().parse_args(argv)
    if args.cmd == "serve":
        import uvicorn

        from app.apattern.config import server_bind

        host, port = server_bind()
        print(f"A形态监控 http://{host}:{port}/  （只监听本机）")
        uvicorn.run("app.apattern.web:app", host=host, port=port)
        return
    if args.cmd == "daily":
        print(service.run_exclusive("daily", lambda: service.run_cycle(False)))
        return
    if args.cmd == "backfill":
        print(service.run_exclusive("backfill", lambda: service.run_backfill(args.limit, _codes(args.codes) or None)))
        return
    if args.cmd == "sync":
        from app.apattern import pipeline

        print(service.run_exclusive("sync", pipeline.sync_universe))
        return
    if args.cmd == "scan":
        print(service.run_exclusive("scan", lambda: service.scan_only(args.month, args.force)))
        return
    if args.cmd == "notify-test":
        print(service.notify_test())
        return
    if args.cmd == "status":
        print(service.status_text())
        return
    if args.cmd == "open":
        print(positions.open_manual(args.code, args.date, args.price, args.name))
        return
    if args.cmd == "mark":
        month = args.month or store.get_meta("last_complete_month")
        if not month:
            sys.exit("还没有完整月份。先回填行情，或用 --month 指定。")
        alerts = positions.mark_month(month)
        from app.apattern import notify

        notify.push(alerts)
        print({"month": month, "alerts": len(alerts)})
        return
    if args.cmd == "fill":
        positions.fill(args.id, args.action, args.price, args.date)
        print("ok")
        return
    sys.exit(f"未知命令 {args.cmd}")


if __name__ == "__main__":
    main()
