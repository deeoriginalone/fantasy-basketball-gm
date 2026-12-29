"""Champion drift monitor, exactly the 04a rules. Reporting only: a DEGRADED result never changes the champion."""

from __future__ import annotations

from typing import Any, Sequence

HEALTHY = "HEALTHY"
WATCH = "WATCH"
DEGRADED = "DEGRADED"
INSUFFICIENT = "INSUFFICIENT DATA"
MIN_PLAYER_GAMES = 300


def degraded_signal(ratio: float | None, ratio_ci: Sequence[float] | None) -> bool:
    return ratio is not None and ratio > 1.20 and ratio_ci is not None and ratio_ci[0] > 1.0


def classify(*, n: int, ratio: float | None, ratio_ci: Sequence[float] | None, bias: float | None,
        bias_ci: Sequence[float] | None, previous_degraded: bool) -> str:
    if n < MIN_PLAYER_GAMES:
        return INSUFFICIENT
    if degraded_signal(ratio, ratio_ci) and previous_degraded:
        return DEGRADED
    bias_watch = (bias is not None and abs(bias) > 1.0 and bias_ci is not None
        and (bias_ci[0] > 0 or bias_ci[1] < 0))
    if (ratio is not None and ratio > 1.10) or bias_watch:
        return WATCH
    return HEALTHY


def drift_report(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    previous_signal = False
    for entry in entries:
        ratio = entry.get("ratio")
        if ratio is None and entry.get("mae") is not None and entry.get("baseline_mae"):
            ratio = entry["mae"] / entry["baseline_mae"]
        previous = entry["previous_degraded"] if "previous_degraded" in entry else previous_signal
        status = classify(n=entry.get("n") or 0, ratio=ratio, ratio_ci=entry.get("ratio_ci"), bias=entry.get("bias"),
            bias_ci=entry.get("bias_ci"), previous_degraded=previous)
        signal = (entry.get("n") or 0) >= MIN_PLAYER_GAMES and degraded_signal(ratio, entry.get("ratio_ci"))
        out.append({**entry, "ratio": ratio, "previous_degraded": previous, "degraded_signal": signal,
            "status": status, "champion_changed": False})
        previous_signal = signal
    return out
