from __future__ import annotations

import json
import logging
import math
from typing import Any

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

_VALID_TYPES = {"bar", "hbar", "line"}
_VALID_FORMATS = {"number", "percent", "currency_vnd", "currency_vnd_b", "rating"}
_VALID_COLORS = {"gold", "teal", "red"}

_MAX_POINTS = 24
_MAX_TITLE = 60
_MAX_LABEL = 24
_MAX_Y_LABEL = 16


def _err(message: str) -> str:
    return f"chart tool error: {message}"


def build_chart_tools() -> list:
    """Build pure formatting tools for Analysis-agent inline charts."""

    @tool
    def make_chart(
        title: str,
        chart_type: str,
        labels: list[str],
        values: list[float],
        value_format: str = "number",
        color: str = "gold",
        highlight_label: str | None = None,
        y_label: str | None = None,
    ) -> str:
        """
        Render a small chart inline in the final answer.

        Returns a fenced ```chart``` block with a JSON spec. Paste the returned
        text verbatim into the reply after collecting the source data with
        execute_sql. Use at most once per answer, and only for small aggregated
        comparisons or time trends.

        Args:
            title: Short chart title, up to 60 characters.
            chart_type: 'bar' (vertical), 'hbar' (horizontal), or 'line'.
            labels: Category or time labels. Same length/order as values.
            values: Numeric values. Same length/order as labels.
            value_format: 'number', 'percent', 'currency_vnd',
                'currency_vnd_b', or 'rating'.
            color: Theme color: 'gold', 'teal', or 'red'.
            highlight_label: Optional label to highlight in red.
            y_label: Optional short y-axis/unit label.
        """
        if chart_type not in _VALID_TYPES:
            return _err(f"chart_type must be one of {sorted(_VALID_TYPES)}")
        if value_format not in _VALID_FORMATS:
            return _err(f"value_format must be one of {sorted(_VALID_FORMATS)}")
        if color not in _VALID_COLORS:
            return _err(f"color must be one of {sorted(_VALID_COLORS)}")
        if not isinstance(labels, list) or not isinstance(values, list):
            return _err("labels and values must be lists")
        if len(labels) != len(values):
            return _err(f"labels ({len(labels)}) and values ({len(values)}) length mismatch")
        if not (2 <= len(labels) <= _MAX_POINTS):
            return _err(f"need 2..{_MAX_POINTS} data points, got {len(labels)}")

        clean_title = str(title or "").strip()[:_MAX_TITLE]
        if not clean_title:
            return _err("title is required")

        clean_highlight = str(highlight_label or "").strip()
        clean_y_label = str(y_label or "").strip()[:_MAX_Y_LABEL] if y_label is not None else ""

        data: list[dict[str, Any]] = []
        for label, value in zip(labels, values):
            label_s = str(label).strip()[:_MAX_LABEL]
            if not label_s:
                return _err("empty label not allowed")
            try:
                value_f = float(value)
            except (TypeError, ValueError):
                return _err(f"value for {label_s!r} is not numeric")
            if not math.isfinite(value_f):
                return _err(f"value for {label_s!r} must be finite")

            point: dict[str, Any] = {"label": label_s, "value": value_f}
            if clean_highlight and label_s == clean_highlight:
                point["highlight"] = True
            data.append(point)

        spec = {
            "title": clean_title,
            "type": chart_type,
            "data": data,
            "value_format": value_format,
            "color": color,
            "y_label": clean_y_label or None,
        }
        body = json.dumps(spec, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        logger.info("make_chart: type=%s points=%d color=%s", chart_type, len(data), color)
        return f"```chart\n{body}\n```"

    return [make_chart]
