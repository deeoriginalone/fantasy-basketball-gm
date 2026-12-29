"""Projection models evaluated by the V2.3.2 rolling-origin backtest (04a-preregistration.md).

Model A is NOT reimplemented: it is the canonical `app.features.waivers.production.player_value` (weekly mode) called
on evidence strictly before the cutoff with `now`/`today` pinned to the cutoff. Every input used by A, B, C, D and E
at a cutoff C has game_date < C; the 2026-27 season aggregates are never read here.

Challengers (all deterministic, no per-player parameters):
    B  recency-weighted current-season FP/G, w = exp(-lambda * age_days)
    C  a * B + (1 - a) * HistoricalBaseline, a = ESS / (ESS + k), ESS = (sum w)^2 / sum w^2 (Kish)
    D  ExpectedMinutes x FP/min, each shrunk toward the prior season by pseudo-counts (k_m games, k_r minutes)
    E  best of {C, D} x (1 + s * (R_opp - 1)), R_opp shrunk toward 1 with 10 team-games
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

from app.features.waivers import production as _production
from app.learning.dataset import Dataset, PlayerGame

PACIFIC = ZoneInfo("America/Los_Angeles")
MODEL_A_VERSION = "waiver-season-blend-phase8"
MODEL_A_MODE = "next_7_days"
RECENT_LOOKBACK_DAYS = 14  # == waivers.service.RECENT_LOOKBACK_DAYS; asserted by tests/test_v232_review_fixes.py (QA-4)


@dataclass(frozen=True)
class EvidenceLog:
    """GameLogEvidence as seen at the cutoff: imported_at is the simulated as-of import instant (the cutoff)."""
    game_date: date
    imported_at: datetime
    stats_payload: dict[str, Any]
    game_id: str


@dataclass(frozen=True)
class EvidenceSeason:
    """SeasonStatsEvidence for the 2025-26 prior, imported as of the cutoff."""
    season: str
    games_played: int
    base_stats: dict[str, Any]
    imported_at: datetime


@dataclass(frozen=True)
class ModelAResult:
    value: float | None
    formula_value: float | None
    bitwise_equal: bool | None
    current_games: int
    recent_games: int
    prior_used: bool
    quality_state: str


def cutoff_instant(cutoff: date) -> datetime:
    return datetime.combine(cutoff, time(0, 0), tzinfo=PACIFIC)


def history(ds: Dataset, player_id: str, cutoff: date) -> tuple[PlayerGame, ...]:
    """The player's current-season counting Final games strictly before the cutoff."""
    return tuple(row for row in ds.by_player.get(player_id, ()) if row.game_date < cutoff)


def model_a(ds: Dataset, player_id: str, cutoff: date) -> ModelAResult:
    rows = history(ds, player_id, cutoff)
    now = cutoff_instant(cutoff)
    recent_start = cutoff - timedelta(days=RECENT_LOOKBACK_DAYS)
    recent = [EvidenceLog(r.game_date, now, r.stats_payload, r.game_id) for r in rows if r.game_date >= recent_start]
    earlier_rows = [r for r in rows if r.game_date < recent_start]
    earlier_fp = [r.fp for r in earlier_rows]
    earlier = _production.SeasonBucketTotals(games=len(earlier_rows),
        value=(sum(earlier_fp) / len(earlier_fp)) if earlier_rows and all(v is not None for v in earlier_fp) else None,
        first=min((r.game_date for r in earlier_rows), default=None),
        last=max((r.game_date for r in earlier_rows), default=None))
    prior_row = ds.prior.get(player_id)
    prior = (EvidenceSeason(prior_row.season, prior_row.games_played, prior_row.base_stats, now)
        if prior_row is not None else None)
    valuation = _production.player_value(mode=MODEL_A_MODE, season="2026-27", fields=ds.fields, recent_logs=recent,
        historical=None, prior=prior, earlier=earlier, now=now, today=cutoff)
    value = valuation.value
    prior_used = bool(valuation.ranking.prior_weight)
    formula = None
    if value is not None:
        fps = [r.fp for r in rows]
        if all(v is not None for v in fps):
            total, count = sum(fps), len(fps)
            if prior_used and prior_row is not None and prior_row.fpg is not None:
                formula = (total + 2 * prior_row.fpg) / (count + 2)
            else:
                formula = total / count
    return ModelAResult(value=value, formula_value=formula,
        bitwise_equal=(value == formula) if value is not None and formula is not None else None,
        current_games=len(rows), recent_games=len(recent), prior_used=prior_used,
        quality_state=valuation.recent_quality_state)


def _weights(rows: Sequence[PlayerGame], cutoff: date, lam: float) -> list[float]:
    return [math.exp(-lam * (cutoff - row.game_date).days) for row in rows]


def _scored(rows: Iterable[PlayerGame]) -> list[PlayerGame]:
    return [row for row in rows if row.fp is not None]


def recency_estimate(rows: Sequence[PlayerGame], cutoff: date, lam: float) -> float | None:
    rows = _scored(rows)
    if not rows:
        return None
    weights = _weights(rows, cutoff, lam)
    return sum(w * row.fp for w, row in zip(weights, rows)) / sum(weights)


def kish_ess(weights: Sequence[float]) -> float:
    total = sum(weights)
    squares = sum(w * w for w in weights)
    return (total * total) / squares if squares else 0.0


def model_b(rows: Sequence[PlayerGame], cutoff: date, lam: float) -> float | None:
    return recency_estimate(rows, cutoff, lam)


def model_c(rows: Sequence[PlayerGame], cutoff: date, lam: float, k: float, prior_fpg: float | None) -> float | None:
    rows = _scored(rows)
    if not rows:
        return None
    weights = _weights(rows, cutoff, lam)
    recent = sum(w * row.fp for w, row in zip(weights, rows)) / sum(weights)
    ess = kish_ess(weights)
    a = ess / (ess + k)
    baseline = prior_fpg if prior_fpg is not None else sum(row.fp for row in rows) / len(rows)
    return a * recent + (1 - a) * baseline


def model_d(rows: Sequence[PlayerGame], cutoff: date, lam_m: float, k_m: float, lam_r: float, k_r: float,
        prior_mpg: float | None, prior_fpm: float | None) -> tuple[float | None, float | None, float | None]:
    """(prediction, expected minutes, FP per minute). Pseudo-count shrinkage:
    minutes = (sum w*MIN + k_m*priorMPG) / (sum w + k_m);  rate = (sum w*FP + k_r*priorFPmin) / (sum w*MIN + k_r).
    Without a prior the baseline is the player's unweighted current-season value (as Model C)."""
    rows = [row for row in rows if row.fp is not None and row.minutes is not None]
    if not rows:
        return None, None, None
    total_min = sum(row.minutes for row in rows)
    base_m = prior_mpg if prior_mpg is not None else total_min / len(rows)
    base_r = prior_fpm if prior_fpm is not None else (sum(row.fp for row in rows) / total_min if total_min else None)
    wm = _weights(rows, cutoff, lam_m)
    minutes = (sum(w * row.minutes for w, row in zip(wm, rows)) + k_m * base_m) / (sum(wm) + k_m)
    if base_r is None:
        return None, minutes, None
    wr = _weights(rows, cutoff, lam_r)
    rate = (sum(w * row.fp for w, row in zip(wr, rows)) + k_r * base_r) / (sum(w * row.minutes for w, row in zip(wr, rows)) + k_r)
    return minutes * rate, minutes, rate


@dataclass(frozen=True)
class OpponentFactor:
    factor: float
    raw: float | None
    games: int


def opponent_factors(ds: Dataset, cutoff: date, shrink_games: int = 10) -> dict[str, OpponentFactor]:
    """Per opponent: FP allowed per player-minute before the cutoff over the league mean, shrunk toward 1:
    R = (n * raw + shrink_games) / (n + shrink_games), n = opponent team-games observed."""
    fp: dict[str, float] = {}
    minutes: dict[str, float] = {}
    games: dict[str, set[str]] = {}
    for row in ds.rows:
        if row.game_date >= cutoff or row.fp is None or row.minutes is None:
            continue
        fp[row.opponent_id] = fp.get(row.opponent_id, 0.0) + row.fp
        minutes[row.opponent_id] = minutes.get(row.opponent_id, 0.0) + row.minutes
        games.setdefault(row.opponent_id, set()).add(row.game_id)
    league_min = sum(minutes.values())
    if not league_min:
        return {}
    league_rate = sum(fp.values()) / league_min
    out: dict[str, OpponentFactor] = {}
    for team in sorted(fp):
        n = len(games[team])
        raw = (fp[team] / minutes[team]) / league_rate if minutes[team] and league_rate else None
        factor = (n * raw + shrink_games) / (n + shrink_games) if raw is not None else 1.0
        out[team] = OpponentFactor(factor=factor, raw=raw, games=n)
    return out


def opponent_factor(factors: dict[str, OpponentFactor], team: str | None) -> float:
    entry = factors.get(team or "")
    return entry.factor if entry is not None else 1.0


def matchup_adjust(base: float, r: float, s: float) -> float:
    if s == 0:
        return base
    return base * (1 + s * (r - 1))


def quantile(values: Sequence[float], p: float) -> float:
    """Type-7 (linear) quantile of sorted values."""
    if not values:
        raise ValueError("quantile of empty sequence")
    h = (len(values) - 1) * p
    lo = math.floor(h)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (h - lo) * (values[hi] - values[lo])


def residual_interval(residuals: Sequence[float], low: float = 0.10, high: float = 0.90) -> tuple[float, float] | None:
    if not residuals:
        return None
    ordered = sorted(residuals)
    return quantile(ordered, low), quantile(ordered, high)


def games_bucket(games: int) -> str:
    return "1-4" if games <= 4 else "5-14" if games <= 14 else "15+"


@dataclass(frozen=True)
class Participation:
    rate: float | None
    team_id: str | None
    team_games: int
    appearances: int
    unknown_membership: int = 0


def _membership(rows: Sequence[PlayerGame], team: str, game_date: date, game_id: str,
        assume_last_team: bool) -> tuple[str, str | None]:
    """Was the player on `team` for this team game? Decided ONLY from his own logs in `rows` (sorted by date):
    the log before the game and the next log after it must both be for `team`. Without a later log the membership is
    unknown, unless `assume_last_team` (a causal estimate at a cutoff keeps the last known team)."""
    if any(row.game_id == game_id and row.team_id != team for row in rows):
        return "UNKNOWN_MEMBERSHIP", "team_changed"  # he played in this game, for another team
    earlier = [row for row in rows if row.game_date < game_date]
    later = [row for row in rows if row.game_date > game_date]
    if earlier and earlier[-1].team_id != team:
        return ("UNKNOWN_MEMBERSHIP", "not_yet_on_team") if later and later[0].team_id == team else \
            ("UNKNOWN_MEMBERSHIP", "team_changed")
    if later and later[0].team_id != team:
        return "UNKNOWN_MEMBERSHIP", "team_changed"
    if not later and not assume_last_team:
        return "UNKNOWN_MEMBERSHIP", "no_later_log"
    return "DNP", None


def participation_outcome(ds: Dataset, player_id: str, team: str, game) -> tuple[str, str | None]:
    """Evaluation outcome of one team Final game: APPEARED (a log in this game FOR this team), DNP (membership on the
    team confirmed by his own surrounding logs) or UNKNOWN_MEMBERSHIP with a reason (team_changed / no_later_log /
    not_yet_on_team). Uses all of the player's logs: an evaluation truth, never a model input."""
    rows = ds.by_player.get(player_id, ())
    if any(row.game_id == game.game_id and row.team_id == team for row in rows):
        return "APPEARED", None
    return _membership(rows, team, game.game_date, game.game_id, assume_last_team=False)


def participation_rate(ds: Dataset, player_id: str, cutoff: date, days: int = RECENT_LOOKBACK_DAYS) -> Participation:
    """Empirical share of the player's (latest) team Final games in the last `days` days he appeared in FOR that team.
    Team games whose membership his pre-cutoff logs contradict (still with / back on another team) are excluded and
    counted as unknown; games after his last log keep the last known team (causal: no post-cutoff evidence).
    A frequency, not an injury probability."""
    rows = history(ds, player_id, cutoff)
    if not rows:
        return Participation(None, None, 0, 0)
    team = rows[-1].team_id
    start = cutoff - timedelta(days=days)
    team_games = [g for g in ds.team_games.get(team, ()) if start <= g.game_date < cutoff and g.final]
    appearances = known = unknown = 0
    for g in team_games:
        if any(row.game_id == g.game_id and row.team_id == team for row in rows):
            appearances += 1
            known += 1
        elif _membership(rows, team, g.game_date, g.game_id, assume_last_team=True)[0] == "DNP":
            known += 1
        else:
            unknown += 1
    return Participation(appearances / known if known else None, team, known, appearances, unknown)
