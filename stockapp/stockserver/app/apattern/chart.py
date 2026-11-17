from __future__ import annotations

import math


def _points(values: list[float | None], width: int, height: int) -> str:
    finite = [value for value in values if value is not None and math.isfinite(value)]
    if len(finite) < 2:
        return ""
    low = min(finite)
    high = max(finite)
    span = high - low or 1.0
    usable = len(values) - 1 or 1
    parts: list[str] = []
    for index, value in enumerate(values):
        if value is None or not math.isfinite(value):
            continue
        x = 4 + index / usable * (width - 8)
        y = height - 4 - (value - low) / span * (height - 8)
        parts.append(f"{x:.1f},{y:.1f}")
    return " ".join(parts)


def line_chart(
    values: list[float | None],
    *,
    mark: int | None = None,
    width: int = 640,
    height: int = 160,
    stroke: str = "#1f4b99",
) -> str:
    points = _points(values, width, height)
    if not points:
        return ""
    mark_tag = ""
    if mark is not None and 0 <= mark < len(values) and values[mark] is not None:
        finite = [value for value in values if value is not None and math.isfinite(value)]
        low = min(finite)
        high = max(finite)
        span = high - low or 1.0
        usable = len(values) - 1 or 1
        x = 4 + mark / usable * (width - 8)
        y = height - 4 - (float(values[mark]) - low) / span * (height - 8)
        mark_tag = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#c2410c"/>'
    return (
        f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img">'
        f'<polyline fill="none" stroke="{stroke}" stroke-width="1.6" points="{points}"/>'
        f"{mark_tag}</svg>"
    )
