#!/usr/bin/env python3
"""跑一遍全部 A 股价值筛选。财务和行情留在 data/value_screen。"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.value_screen.pipeline import run_value_screen  # noqa: E402


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    result = run_value_screen()
    counts = result.get("counts") or {}
    shadow = result.get("shadow_counts") or {}
    print(result.get("notice"))
    print(f"股票 {result.get('universe')} 只，交易日 {result.get('trade_date')}，国债 {result.get('bond_yield_pct')}（{result.get('bond_date')}）")
    print(f"能力圈 {result.get('circle') or '空'} 的分栏：{counts}")
    print(f"若 8 个模板都勾上：{shadow}")
    print(f"其中价格也过 {result.get('shadow_price_n')} 只，值得跟踪 {result.get('shadow_track_n')} 只")
    for row in (result.get("shadow_price") or [])[:15]:
        price = ((row.get("gates") or {}).get("price") or {}).get("numbers") or {}
        print(f"  {row.get('code')} {row.get('name')} {row.get('template')} 收益率 {price.get('yield_pct')}")


if __name__ == "__main__":
    main()
