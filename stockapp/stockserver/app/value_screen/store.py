"""价值筛选本地库。年报按股票留存，行情按交易日留存。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import DATA_DIR
from app.value_screen.version import TEMPLATES

ROOT = DATA_DIR / "value_screen"
FINANCIALS = ROOT / "financials"
QUOTES = ROOT / "quotes"
RUNS = ROOT / "runs"
MANIFEST = ROOT / "manifest.json"
CIRCLE = ROOT / "circle.json"
BOND = ROOT / "bond_yield.json"
UNIVERSE = ROOT / "universe.json"
INTERIM = ROOT / "interim.json"


def ensure_dirs() -> None:
    for path in (FINANCIALS, QUOTES, RUNS):
        path.mkdir(parents=True, exist_ok=True)


def _read(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def load_manifest() -> dict[str, Any]:
    data = _read(MANIFEST)
    return data if isinstance(data, dict) else {"completed": {}}


def save_manifest(payload: dict[str, Any]) -> None:
    _write(MANIFEST, payload)


def load_circle() -> set[str]:
    data = _read(CIRCLE)
    if not isinstance(data, dict) or "templates" not in data:
        return set(TEMPLATES)
    raw = data.get("templates") or []
    return {str(item) for item in raw}


def save_circle(templates: set[str] | list[str]) -> None:
    _write(CIRCLE, {"templates": sorted(set(templates))})


def load_bond() -> tuple[float | None, str]:
    data = _read(BOND)
    if not isinstance(data, dict):
        return None, ""
    try:
        value = float(data.get("yield_pct"))
    except (TypeError, ValueError):
        return None, ""
    return value, str(data.get("asof") or "")


def save_bond(yield_pct: float, asof: str) -> None:
    _write(BOND, {"yield_pct": yield_pct, "asof": asof})


def load_interim() -> dict[str, Any]:
    data = _read(INTERIM)
    if not isinstance(data, dict):
        return {"periods": [], "stocks": {}}
    stocks = data.get("stocks")
    data["stocks"] = stocks if isinstance(stocks, dict) else {}
    return data


def save_interim(payload: dict[str, Any]) -> None:
    _write(INTERIM, payload)


def quote_path(trade_date: str) -> Path:
    return QUOTES / f"{trade_date}.json"


def load_quotes(trade_date: str) -> dict[str, dict[str, Any]] | None:
    data = _read(quote_path(trade_date))
    if not isinstance(data, dict):
        return None
    quotes = data.get("quotes")
    return quotes if isinstance(quotes, dict) else None


def save_quotes(trade_date: str, quotes: dict[str, dict[str, Any]]) -> None:
    _write(quote_path(trade_date), {"trade_date": trade_date, "quotes": quotes})


def save_universe(rows: list[dict[str, Any]]) -> None:
    _write(UNIVERSE, {"stocks": rows})


def financial_path(code: str) -> Path:
    return FINANCIALS / f"{code}.json"


def load_financial(code: str) -> dict[str, Any] | None:
    data = _read(financial_path(code))
    return data if isinstance(data, dict) else None


def save_financial(stock: dict[str, Any]) -> None:
    code = str(stock.get("code") or "")
    if code:
        _write(financial_path(code), stock)


def iter_financials() -> list[dict[str, Any]]:
    if not FINANCIALS.exists():
        return []
    stocks: list[dict[str, Any]] = []
    for path in FINANCIALS.glob("*.json"):
        data = _read(path)
        if isinstance(data, dict) and data.get("code"):
            stocks.append(data)
    return stocks


def save_run(day: str, payload: dict[str, Any]) -> None:
    _write(RUNS / f"{day}.json", payload)
    _write(RUNS / "latest.json", payload)


def load_latest_run() -> dict[str, Any] | None:
    data = _read(RUNS / "latest.json")
    return data if isinstance(data, dict) else None
