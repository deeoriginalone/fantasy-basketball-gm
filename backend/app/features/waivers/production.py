"""Weekly production value (model waiver-season-blend-phase8).

Rest of Week, Next 7 Days and Next 14 Days rank players by one Yahoo-rule production value built from three
non-overlapping evidence buckets. Every persisted current-season regular-season game belongs to exactly one:

    RECENT   current-season games in the last 14 days (the model's Last 14 Days evidence)
    EARLIER  current-season games before the last 14 days
    PRIOR    the previous regular season's per-game production, counted as PRIOR_GAMES games

    value = (sum of current-season game Yahoo FP + PRIOR_GAMES x prior-season FP/G) / (current-season games + PRIOR_GAMES)

Every real game weighs one, so the prior's share PRIOR_GAMES / (games + PRIOR_GAMES) falls with every game played.
PRIOR_GAMES comes from the 2026-11-24 read-only backtest of the persisted 2026-27 games (next-7 and next-14-day Yahoo
FP/G as the observed target): ordering accuracy, rank correlation and absolute error all worsened steadily as the prior
grew beyond about two games; ten games (the former blend) was significantly worse on each, and a recency multiplier on
the last 14 days added nothing once the prior's share was held fixed. Rule fixed before the run: the largest prior
weight not significantly worse than the best in both horizons, for all players and for fantasy-relevant players.

A bucket without games weighs nothing (never zero production); a bucket with games but no computable Yahoo FP/G makes
the value unavailable; without current-season games there is no value (the prior never stands in for this season).
Historical evidence, not a projection. Eligibility is separate: the recent-sample gates never read this value.

`player_value` is the one canonical per-player valuation (Milestone 1, Slice 1): pure (no database, session, async or
I/O), it turns one player's already-loaded evidence into the recent and season ValueEvidence, their quality states and
the ranking value every Waiver Center surface uses. `production` stays the single Yahoo-rule formula.
"""

from __future__ import annotations

import math
import statistics
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Iterator, Protocol

from app.core.numeric import numeric_value
from app.features.waivers.contracts import Mode, ProductionBucket, RankingEvidence, ValueEvidence
from app.features.waivers.sample import sample_label

if TYPE_CHECKING:
    from collections.abc import Sequence

PRIOR_GAMES = 2
TERMS = {"RECENT": "last 14 days", "EARLIER": "earlier this season", "CURRENT_SEASON": "this season"}
LABELS = {"RECENT": "Recent current season (last 14 days)", "EARLIER": "Earlier current season",
    "CURRENT_SEASON": "Current season", "PRIOR": "Prior season"}


@dataclass(frozen=True)
class SeasonBlend:
    value: float | None
    buckets: list[ProductionBucket] = field(default_factory=list)
    current_games: int = 0
    current_value: float | None = None
    prior_share: float = 0.0
    reason: str = ""


def _bucket(key: str, games: int, value: float | None, weight: float, total: float, season: str | None,
        first: date | None = None, last: date | None = None) -> ProductionBucket:
    used = weight > 0 and value is not None
    return ProductionBucket(key=key, label=LABELS[key], games=games, weight_games=weight if used else 0,
        value=round(value, 4) if value is not None else None, share=round(weight / total, 4) if used and total else 0,
        season=season, first_game=first, last_game=last)


def weighted_blend(parts: list[tuple[str, int, float | None, float, date | None, date | None]], season: str | None,
        prior: tuple[int, float | None, float, str | None] | None) -> SeasonBlend:
    """Mean of current-season buckets (`key, games, FP/G, weight in games, first, last`) beside an optional prior
    season (`games, FP/G, weight in games, season`) counted as a fixed number of games."""
    if any(games and value is None for _, games, value, _, _, _ in parts):
        return SeasonBlend(None, reason="a current-season game has no computable Yahoo FP/G")
    current_games = sum(games for _, games, _, _, _, _ in parts)
    if not current_games:
        return SeasonBlend(None, reason="no current-season games")
    prior_games, prior_value, prior_weight, prior_season = prior or (0, None, 0.0, None)
    prior_weight = prior_weight if prior_value is not None and prior_games > 0 else 0.0
    total = sum(weight for _, games, _, weight, _, _ in parts if games) + prior_weight
    points = sum(weight * value for _, games, value, weight, _, _ in parts if games) + prior_weight * (prior_value or 0)
    current_value = sum(games * value for _, games, value, _, _, _ in parts if games) / current_games
    buckets = [_bucket(key, games, value, weight if games else 0, total, season, first, last)
        for key, games, value, weight, first, last in parts]
    buckets.append(_bucket("PRIOR", prior_games, prior_value, prior_weight, total, prior_season))
    return SeasonBlend(points / total, buckets, current_games, current_value, prior_weight / total)


def season_blend(*, recent_games: int, recent_value: float | None, earlier_games: int, earlier_value: float | None,
        prior_games: int = 0, prior_value: float | None = None, prior_season: str | None = None,
        season: str | None = None, recent_first: date | None = None, recent_last: date | None = None,
        earlier_first: date | None = None, earlier_last: date | None = None) -> SeasonBlend:
    """The weekly production value: every current-season game once, the prior season as PRIOR_GAMES games."""
    return weighted_blend([
        ("RECENT", recent_games, recent_value, float(recent_games), recent_first, recent_last),
        ("EARLIER", earlier_games, earlier_value, float(earlier_games), earlier_first, earlier_last),
    ], season, (prior_games, prior_value, float(PRIOR_GAMES), prior_season))


def _number(value: float) -> str:
    return f"{value:g}" if float(value).is_integer() else f"{value:.2f}"


def blend_math(buckets: list[ProductionBucket], value: float | None) -> str:
    """The exact arithmetic, every bucket with its games-equivalent weight: no hidden coefficient."""
    used = [bucket for bucket in buckets if bucket.weight_games > 0 and bucket.value is not None]
    if value is None or not used:
        return ""
    terms = [f"{_number(bucket.weight_games)} x {bucket.value:.2f} "
        f"{TERMS.get(bucket.key) or bucket.season or 'prior season'}" for bucket in used]
    return f"({' + '.join(terms)}) / {_number(sum(bucket.weight_games for bucket in used))} = {value:.2f}"


def blend_label(buckets: list[ProductionBucket]) -> str:
    """One line naming the basis and the prior's share."""
    prior = next((bucket for bucket in buckets if bucket.key == "PRIOR"), None)
    games = sum(bucket.games for bucket in buckets if bucket.key != "PRIOR")
    current = f"{games} game{'' if games == 1 else 's'}"
    if prior is None or prior.share <= 0:
        return f"This season only ({current}; no supported prior-season history)"
    share = round(prior.share * 100)
    return (f"This season ({current}) blended with {prior.season} counted as {_number(prior.weight_games)} games "
        f"({share}% prior season)" + (": mostly previous-season evidence" if prior.share > .5 else ""))


# ---- Canonical per-player valuation (pure). Moved verbatim from service.py, which re-imports every name. ----

class GameLogEvidence(Protocol):
    """The persisted PlayerGameLog columns the valuation reads."""
    game_date: date
    imported_at: datetime
    stats_payload: dict[str, Any]


class SeasonStatsEvidence(Protocol):
    """The persisted NbaPlayerSeasonStats columns the valuation reads."""
    season: str
    games_played: int
    base_stats: dict[str, Any]
    imported_at: datetime


class FreshnessValidity:
    """V2.2.1 (context cache): the earliest instant at which any recorded "available" freshness label turns stale."""

    def __init__(self) -> None:
        self.valid_until: datetime | None = None

    def record(self, boundary: datetime) -> None:
        if self.valid_until is None or boundary < self.valid_until:
            self.valid_until = boundary


_FRESHNESS_VALIDITY: ContextVar[FreshnessValidity | None] = ContextVar("waiver_freshness_validity", default=None)


@contextmanager
def freshness_validity() -> Iterator[FreshnessValidity]:
    """Record, for the enclosed computation, when its first "available" freshness label would flip to "stale", so a
    cached context is never reused past that instant (stale evidence is never presented as fresh)."""
    validity = FreshnessValidity()
    token = _FRESHNESS_VALIDITY.set(validity)
    try:
        yield validity
    finally:
        _FRESHNESS_VALIDITY.reset(token)


def freshness(as_of: datetime | None, now: datetime, days: int = 1) -> str:
    if as_of is None:
        return "missing"
    boundary = as_of + timedelta(days=days)
    if now > boundary:
        return "stale"
    validity = _FRESHNESS_VALIDITY.get()
    if validity is not None:
        validity.record(boundary)
    return "available"


def production(stats: dict[str, float], fields: dict[str, float] | None) -> float | None:
    if not fields or any(field not in stats for field, weight in fields.items() if weight != 0):
        return None
    return sum(stats[field] * weight for field, weight in fields.items() if weight != 0)


def numeric_stats(payload: dict[str, Any]) -> dict[str, float]:
    return {key: number for key, value in payload.items() if (number := numeric_value(value)) is not None}


def _ratio_mean(values: list[float], count: int) -> float:
    """exact sum(values) / count rounded once: every finite float is m / 2**k (float.as_integer_ratio), so scaling to
    the largest denominator 2**K gives an exact integer total T, and int / int true division is correctly rounded."""
    ratios = [value.as_integer_ratio() for value in values]
    shift = max(den.bit_length() for _num, den in ratios) - 1
    total = sum(num << (shift - (den.bit_length() - 1)) for num, den in ratios)
    return total / ((1 << shift) * count)


def exact_mean(values: list[float]) -> float:
    """Bit-identical to statistics.mean for a non-empty list of floats, without per-value Fraction arithmetic.

    V2.2.1 fix 1 (Guardian 1): statistics.mean returns the exact rational sum / n rounded ONCE to the nearest float
    (an exact zero is +0.0). fsum/n rounds twice, so it is not used as the answer. Instead the exact sum is split into
    two floats: s = fsum(values) (correctly rounded) and e = fsum(values + [-s]); when fsum(values + [-s, -e]) == 0
    the exact sum equals s + e exactly (a non-zero exact sum of floats is at least the smallest subnormal, so it never
    rounds to 0), and the single correctly rounded division is done on those two terms by _ratio_mean. Otherwise (e not
    representable, intermediate overflow) _ratio_mean runs on all values; non-finite inputs use statistics.mean itself.
    """
    count = len(values)
    try:
        total = math.fsum(values)
        if math.isfinite(total):
            residual = math.fsum([*values, -total])
            if math.fsum([*values, -total, -residual]) == 0.0:
                return _ratio_mean([total, residual], count)
    except OverflowError:
        pass
    if not all(math.isfinite(value) for value in values):
        return statistics.mean(values)
    return _ratio_mean(values, count)


def log_average(logs: Sequence[GameLogEvidence]) -> dict[str, float]:
    if not logs:
        return {}
    fields = set.intersection(*(set(numeric_stats(row.stats_payload)) for row in logs))
    # V2.2.1: exact_mean is bit-identical to the original statistics.mean (correctly rounded) and avoids its per-value
    # Fraction arithmetic, the hottest frame of load_context (PERF-02, Guardian fix 1).
    return {field: exact_mean([float(row.stats_payload[field]) for row in logs]) for field in fields}


@dataclass(frozen=True)
class SeasonBucketTotals:
    """A player's current-season games before the last 14 days: count, Yahoo FP/G (None when any game lacks a scoring
    field as a JSON number: the bucket fails honestly, never zero-filled) and first/last game date."""
    games: int = 0
    value: float | None = None
    first: date | None = None
    last: date | None = None


SEASON_BLEND_LABEL = (f"Season blend: every current-season game counts once (last 14 days and earlier this season) and "
    f"the fresh prior season counts as {PRIOR_GAMES} games; historical, not a projection or calibrated confidence")


@dataclass(frozen=True)
class PlayerValuation:
    """One player's production evidence and ranking value for one mode.

    `value` is raw historical ranking FP/G (`ranking.value`), not a percentile. `load_context` later converts
    `components.player_value` to a percentile among measured players. Missing/unavailable mode evidence or an
    unavailable weekly blend leaves `value` as None, never zero-filled."""
    recent: ValueEvidence
    ros: ValueEvidence
    current_games: int
    recent_as_of: datetime | None
    recent_quality_state: str
    season_quality_state: str
    ranking: RankingEvidence
    value: float | None
    recent_stats: dict[str, float]
    season_stats: dict[str, float]


def player_value(*, mode: Mode, season: str, fields: dict[str, float] | None,
        recent_logs: Sequence[GameLogEvidence], historical: SeasonStatsEvidence | None,
        prior: SeasonStatsEvidence | None, earlier: SeasonBucketTotals, now: datetime, today: date) -> PlayerValuation:
    """The canonical per-player valuation, returning raw historical ranking FP/G (`ranking.value`).

    `value` is not a percentile: `load_context` later converts `components.player_value` to a percentile among
    measured players. Missing/unavailable mode evidence or an unavailable weekly blend leaves `value` as None, never
    zero-filled.

    recent_logs: the player's current-season regular-season games in the last 14 days, in game order.
    historical: the player's latest regular-season stats row up to `season` (None without one).
    prior: the latest regular-season stats row before `season` (None without one).
    earlier: the EARLIER bucket (current-season games before the last 14 days).
    fields: the fresh Yahoo scoring modifiers (None when strict scoring is unsupported)."""
    recent_stats = log_average(recent_logs)
    historical_stats = numeric_stats(historical.base_stats) if historical else {}
    recent = ValueEvidence(value=production(recent_stats, fields), games=len(recent_logs), season=season,
        per_game_stats=recent_stats, label="Last 14 calendar days of persisted regular-season NBA games; points per game under Yahoo rules",
        sample_label=sample_label(len(recent_logs)))
    ros = ValueEvidence(value=production(historical_stats, fields), games=historical.games_played if historical else 0,
        season=historical.season if historical else None, per_game_stats=historical_stats,
        label="Season Evidence: persisted regular-season historical fantasy points per game; not a projection",
        sample_label=sample_label(historical.games_played if historical else 0))
    for value_evidence in (recent, ros):
        value_evidence.scoring_weights = fields or {}
        if value_evidence.value is not None and fields:
            value_evidence.scoring_contributions = {
                field: value_evidence.per_game_stats[field] * weight
                for field, weight in fields.items() if weight != 0
            }
    current_games = historical.games_played if historical and historical.season == season else len(recent_logs)
    recent_as_of = min((row.imported_at for row in recent_logs), default=None)
    recent_state = freshness(recent_as_of, now, 7)
    if recent_logs and max(row.game_date for row in recent_logs) < today - timedelta(days=7):
        recent_state = "stale"
    recent_quality_state = (
        "unsupported" if fields is None
        else "stale" if recent_state == "stale"
        else "available" if recent.value is not None
        else "missing"
    )
    season_freshness = freshness(historical.imported_at, now, 7) if historical else "missing"
    season_quality_state = (
        "unsupported" if fields is None
        else "stale" if season_freshness == "stale"
        else "available" if ros.value is not None
        else "missing"
    )
    value = ros if mode == "ros" else recent
    ranking = RankingEvidence(label="Historical Season Evidence per-game value, not a projection" if mode == "ros"
        else SEASON_BLEND_LABEL)
    if (season_quality_state if mode == "ros" else recent_quality_state) != "available":
        value_score = None
    else:
        value_score = value.value
        if mode != "ros":
            # Weekly value: every current-season game once (Last 14 Days + earlier this season) beside the fresh
            # prior season counted as PRIOR_GAMES games. Eligibility still reads only the samples.
            prior_value = production(numeric_stats(prior.base_stats), fields) if prior else None
            used = prior is not None and prior_value is not None and freshness(prior.imported_at, now, 7) == "available"
            blend = season_blend(recent_games=recent.games, recent_value=recent.value,
                earlier_games=earlier.games, earlier_value=earlier.value,
                prior_games=prior.games_played if used else 0, prior_value=prior_value if used else None,
                prior_season=prior.season if used else None, season=season,
                recent_first=min((row.game_date for row in recent_logs), default=None),
                recent_last=max((row.game_date for row in recent_logs), default=None),
                earlier_first=earlier.first, earlier_last=earlier.last)
            value_score = blend.value
            ranking = RankingEvidence(recent_weight=blend.buckets[0].share if blend.buckets else None,
                prior_weight=blend.prior_share if used and blend.value is not None else None,
                historical_value=prior_value if used else None, historical_games=prior.games_played if used else 0,
                historical_season=prior.season if used else None, buckets=blend.buckets,
                label=SEASON_BLEND_LABEL if blend.value is not None
                else f"Season production unavailable: {blend.reason}")
    ranking.value = value_score
    return PlayerValuation(recent=recent, ros=ros, current_games=current_games, recent_as_of=recent_as_of,
        recent_quality_state=recent_quality_state, season_quality_state=season_quality_state, ranking=ranking,
        value=value_score, recent_stats=recent_stats, season_stats=historical_stats)
