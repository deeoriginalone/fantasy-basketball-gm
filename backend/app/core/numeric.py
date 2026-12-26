"""Configuration-free numeric parsing shared by historical evidence calculations."""

from math import isfinite
from typing import Any


def numeric_value(value: Any) -> float | None:
    """Return a finite float, or None for missing, boolean or non-numeric evidence."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None
