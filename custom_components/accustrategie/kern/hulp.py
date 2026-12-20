"""Kleine hulpfuncties die zich gedragen als de filters van Home Assistant."""

from __future__ import annotations

from datetime import datetime, tzinfo
import math


def rond(waarde: float, decimalen: int = 0) -> float | int:
    """Als `| round(decimalen)`: gewone afronding, bij 0 decimalen een int."""
    w = round(float(waarde), decimalen)
    return int(w) if decimalen == 0 else w


def rond_omhoog(waarde: float) -> int:
    """Als `| round(0, 'ceil')`."""
    return int(math.ceil(float(waarde)))


def lokaal(ts: float, tz: tzinfo) -> datetime:
    """Een tijdstempel in de lokale tijd, als `timestamp_custom`."""
    return datetime.fromtimestamp(ts, tz)


def uur_min(ts: float, tz: tzinfo) -> str:
    """'HH:MM' in de lokale tijd."""
    return lokaal(ts, tz).strftime("%H:%M")


def is_getal(waarde: object) -> bool:
    """Als `is_number`: is dit om te zetten naar een eindig getal?"""
    try:
        f = float(waarde)  # type: ignore[arg-type]
    except ValueError, TypeError:
        return False
    return math.isfinite(f)


def als_getal(waarde: object, anders: float) -> float:
    """Als `| float(anders)`: het getal, of `anders` als dat niet lukt."""
    try:
        return float(waarde)  # type: ignore[arg-type]
    except ValueError, TypeError:
        return anders
