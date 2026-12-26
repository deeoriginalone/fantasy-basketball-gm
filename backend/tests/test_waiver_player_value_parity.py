"""Milestone 1, Slice 1: the canonical per-player valuation helper and its parity with the Waiver Center.

Expected numbers are computed by hand in the comments, never by calling the code under test.
"""
import asyncio
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.features.leagues.models import League
from app.features.nba.models import NbaGame, NbaPlayerSeasonStats, PlayerGameLog
from app.features.players.models import PlayerIdentity
from app.features.waivers.production import PlayerValuation, SeasonBucketTotals, player_value
from app.features.waivers.service import WAIVER_TIMEZONE, load_context
from test_waivers import SessionFactory, engine, persisted  # noqa: F401  (shared fixture world)

FIELDS = {"PTS": 1, "REB": 1.2, "AST": 1.5, "BLK": 3, "STL": 3, "TOV": -1}
NOW = datetime(2026, 12, 20, 20, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 20)
SEASON = "2026-27"
BLEND_LABEL = ("Season blend: every current-season game counts once (last 14 days and earlier this season) and "
    "the fresh prior season counts as 2 games; historical, not a projection or calibrated confidence")
ROS_LABEL = "Historical Season Evidence per-game value, not a projection"
RECENT_LABEL = "Last 14 calendar days of persisted regular-season NBA games; points per game under Yahoo rules"
MODES = ("this_week", "next_7_days", "next_14_days", "ros")

# 20 + 10x1.2 + 6x1.5 + 2x3 + 3x3 - 4 = 52 Yahoo FP
GAME_A = dict(PTS=20, REB=10, AST=6, BLK=2, STL=3, TOV=4)
# 10 + 5x1.2 + 2x1.5 + 0x3 + 1x3 - 2 = 20 Yahoo FP
GAME_B = dict(PTS=10, REB=5, AST=2, BLK=0, STL=1, TOV=2)


def log(days_ago, stats, imported_at=NOW - timedelta(hours=1)):
    return SimpleNamespace(game_date=TODAY - timedelta(days=days_ago), stats_payload=dict(stats), imported_at=imported_at)


def season_row(season, games, stats, imported_at):
    return SimpleNamespace(season=season, games_played=games, base_stats=dict(stats), imported_at=imported_at)


RECENT_LOGS = [log(5, GAME_B), log(2, GAME_A)]
# 16 + 6x1.2 + 4x1.5 + 1x3 + 1x3 - 2 = 33.2 Yahoo FP/G over 8 current-season games
CURRENT = season_row(SEASON, 8, dict(PTS=16, REB=6, AST=4, BLK=1, STL=1, TOV=2), NOW - timedelta(hours=3))
# 25 + 5x1.2 + 4x1.5 + 1x3 + 1x3 - 3 = 40 Yahoo FP/G over 70 prior-season games, imported two days ago (fresh)
PRIOR = season_row("2025-26", 70, dict(PTS=25, REB=5, AST=4, BLK=1, STL=1, TOV=3), NOW - timedelta(days=2))
EARLIER = SeasonBucketTotals(games=6, value=30.0, first=date(2026, 10, 22), last=date(2026, 12, 1))


def value(**overrides) -> PlayerValuation:
    arguments = dict(mode="this_week", season=SEASON, fields=FIELDS, recent_logs=RECENT_LOGS, historical=CURRENT,
        prior=PRIOR, earlier=EARLIER, now=NOW, today=TODAY)
    return player_value(**{**arguments, **overrides})


@pytest.mark.parametrize("mode", ["this_week", "next_7_days", "next_14_days"])
def test_complete_weekly_evidence_blends_recent_earlier_and_fresh_prior(mode):
    result = value(mode=mode)
    # Recent: per-game means PTS 15, REB 7.5, AST 4, BLK 1, STL 2, TOV 3 -> 15 + 9 + 6 + 3 + 6 - 3 = 36 (= (52+20)/2)
    assert result.recent.value == pytest.approx(36)
    assert result.recent.games == 2 and result.recent.season == SEASON
    assert result.recent.per_game_stats == pytest.approx(dict(PTS=15, REB=7.5, AST=4, BLK=1, STL=2, TOV=3))
    assert result.recent.label == RECENT_LABEL
    assert result.recent.sample_label == "INSUFFICIENT FOR STRONG RECOMMENDATION"
    assert result.recent.scoring_weights == FIELDS
    assert result.recent.scoring_contributions == pytest.approx(dict(PTS=15, REB=9, AST=6, BLK=3, STL=6, TOV=-3))
    assert result.ros.value == pytest.approx(33.2)
    assert (result.ros.games, result.ros.season, result.ros.sample_label) == (8, SEASON, "LIMITED")
    assert result.ros.scoring_contributions == pytest.approx(dict(PTS=16, REB=7.2, AST=6, BLK=3, STL=3, TOV=-2))
    assert result.current_games == 8
    assert result.recent_as_of == NOW - timedelta(hours=1)
    assert (result.recent_quality_state, result.season_quality_state) == ("available", "available")
    # (2 x 36 recent + 6 x 30 earlier + 2 x 40 prior) / (2 + 6 + 2) = 332 / 10 = 33.2
    assert result.value == pytest.approx(33.2)
    ranking = result.ranking
    assert ranking.value == result.value
    assert ranking.label == BLEND_LABEL
    assert ranking.recent_weight == pytest.approx(0.2) and ranking.prior_weight == pytest.approx(0.2)
    assert (ranking.historical_value, ranking.historical_games, ranking.historical_season) == (pytest.approx(40), 70, "2025-26")
    buckets = {row.key: row for row in ranking.buckets}
    assert [row.key for row in ranking.buckets] == ["RECENT", "EARLIER", "PRIOR"]
    assert (buckets["RECENT"].games, buckets["RECENT"].weight_games, buckets["RECENT"].value, buckets["RECENT"].share) == (2, 2, 36, 0.2)
    assert (buckets["RECENT"].first_game, buckets["RECENT"].last_game) == (TODAY - timedelta(days=5), TODAY - timedelta(days=2))
    assert (buckets["EARLIER"].games, buckets["EARLIER"].weight_games, buckets["EARLIER"].value, buckets["EARLIER"].share) == (6, 6, 30, 0.6)
    assert (buckets["EARLIER"].first_game, buckets["EARLIER"].last_game) == (date(2026, 10, 22), date(2026, 12, 1))
    assert (buckets["PRIOR"].games, buckets["PRIOR"].weight_games, buckets["PRIOR"].value, buckets["PRIOR"].share) == (70, 2, 40, 0.2)
    assert buckets["PRIOR"].season == "2025-26"


def test_ros_mode_uses_season_evidence_value_without_a_blend():
    result = value(mode="ros")
    assert result.value == pytest.approx(33.2)
    assert result.ranking.value == result.value
    assert result.ranking.label == ROS_LABEL
    assert result.ranking.buckets == [] and result.ranking.recent_weight is None and result.ranking.prior_weight is None
    assert result.recent.value == pytest.approx(36)


def test_stale_prior_season_is_not_blended():
    result = value(prior=season_row("2025-26", 70, PRIOR.base_stats, NOW - timedelta(days=8)))
    # (2 x 36 + 6 x 30) / 8 = 252 / 8 = 31.5
    assert result.value == pytest.approx(31.5)
    ranking = result.ranking
    assert ranking.prior_weight is None and ranking.historical_value is None
    assert (ranking.historical_games, ranking.historical_season) == (0, None)
    assert ranking.recent_weight == pytest.approx(0.25)
    prior = next(row for row in ranking.buckets if row.key == "PRIOR")
    assert (prior.games, prior.value, prior.share, prior.weight_games) == (0, None, 0, 0)


def test_no_current_season_games_has_no_value_and_never_uses_the_prior_alone():
    result = value(recent_logs=[], earlier=SeasonBucketTotals(), historical=PRIOR)
    assert result.value is None and result.ranking.value is None
    assert result.recent.value is None and result.recent.games == 0
    assert result.recent.sample_label == "NO CURRENT-SEASON EVIDENCE"
    assert result.recent_quality_state == "missing" and result.recent_as_of is None
    # No recent logs and a prior-season historical row: the count falls back to the recent games (0).
    assert result.current_games == 0
    # The recent gate fails first, so the ranking keeps its basis label and no blend is attempted.
    assert result.ranking.label == BLEND_LABEL and result.ranking.buckets == []


def test_earlier_bucket_with_games_but_no_value_makes_weekly_value_unavailable():
    result = value(earlier=SeasonBucketTotals(games=3, value=None, first=date(2026, 11, 1), last=date(2026, 11, 20)))
    assert result.value is None and result.ranking.value is None
    assert result.ranking.label == "Season production unavailable: a current-season game has no computable Yahoo FP/G"
    assert result.ranking.buckets == [] and result.ranking.recent_weight is None and result.ranking.prior_weight is None
    # The fresh prior was eligible, so its identity remains visible beside the unavailable value.
    assert (result.ranking.historical_value, result.ranking.historical_games) == (pytest.approx(40), 70)
    assert result.recent_quality_state == "available"
    assert value(mode="ros", earlier=SeasonBucketTotals(games=3)).value == pytest.approx(33.2)


def test_missing_scoring_field_is_missing_never_zero():
    logs = [log(5, GAME_B), log(2, {key: number for key, number in GAME_A.items() if key != "TOV"})]
    result = value(recent_logs=logs)
    assert "TOV" not in result.recent.per_game_stats
    assert result.recent.value is None and result.recent.scoring_contributions == {}
    assert result.recent.scoring_weights == FIELDS
    assert result.recent_quality_state == "missing"
    assert result.value is None and result.ranking.value is None
    season = value(historical=season_row(SEASON, 8, {"PTS": 16}, CURRENT.imported_at), mode="ros")
    assert season.season_quality_state == "missing" and season.value is None and season.ros.value is None


def test_unsupported_scoring_without_fields():
    for mode in MODES:
        result = value(fields=None, mode=mode)
        assert (result.recent_quality_state, result.season_quality_state) == ("unsupported", "unsupported")
        assert result.value is None and result.ranking.value is None
        assert result.recent.value is None and result.ros.value is None
        assert result.recent.scoring_weights == {} and result.recent.scoring_contributions == {}


def test_recent_logs_older_than_seven_days_are_stale_and_not_scored():
    stale = value(recent_logs=[log(10, GAME_B), log(8, GAME_A)])
    assert stale.recent_quality_state == "stale"
    assert stale.recent.value == pytest.approx(36)
    assert stale.value is None and stale.ranking.value is None
    old_import = value(recent_logs=[log(2, GAME_A, imported_at=NOW - timedelta(days=8))])
    assert old_import.recent_quality_state == "stale" and old_import.value is None
    # A game exactly seven days ago is still current.
    edge = value(recent_logs=[log(7, GAME_A)])
    assert edge.recent_quality_state == "available"
    # (1 x 52 + 6 x 30 + 2 x 40) / 9 = 312 / 9
    assert edge.value == pytest.approx(312 / 9)


def test_stale_season_evidence_blocks_only_rest_of_season():
    stale = season_row(SEASON, 8, CURRENT.base_stats, NOW - timedelta(days=8))
    assert value(historical=stale, mode="ros").season_quality_state == "stale"
    assert value(historical=stale, mode="ros").value is None
    assert value(historical=stale).value == pytest.approx(33.2)
    assert value(historical=None, mode="ros").season_quality_state == "missing"


def test_current_games_selection():
    assert value().current_games == 8
    assert value(historical=PRIOR).current_games == 2
    assert value(historical=None).current_games == 2
    assert value(historical=None).ros.games == 0 and value(historical=None).ros.season is None


def test_pure_helper_is_deterministic_and_does_not_mutate_inputs():
    before = [dict(row.stats_payload) for row in RECENT_LOGS]
    first, second = value(), value()
    assert first.value == second.value and first.ranking == second.ranking
    assert [row.stats_payload for row in RECENT_LOGS] == before


def test_shared_numeric_value_preserves_finite_and_missing_contract():
    from app.core.numeric import numeric_value

    for raw, expected in [(12.5, 12.5), (12, 12.0), ("12.5", 12.5), ("  -3.5 ", -3.5),
            (0, 0.0), ("0", 0.0), (-2, -2.0), (-0.0, -0.0)]:
        result = numeric_value(raw)
        assert isinstance(result, float) and result == expected
    for raw in [None, True, False, "", "not numeric", object(), [], {},
            float("nan"), float("inf"), float("-inf"), "NaN", "Infinity", "-Infinity"]:
        assert numeric_value(raw) is None


def test_shared_numeric_value_catches_only_type_and_value_errors():
    from app.core.numeric import numeric_value

    class FailedFloat:
        def __init__(self, error):
            self.error = error

        def __float__(self):
            raise self.error("conversion failed")

    for error in (TypeError, ValueError):
        assert numeric_value(FailedFloat(error)) is None
    for error in (OverflowError, RuntimeError):
        with pytest.raises(error, match="conversion failed"):
            numeric_value(FailedFloat(error))
    with pytest.raises(OverflowError):
        numeric_value(10 ** 1000)


def test_shared_numeric_aliases_and_service_compatibility_exports():
    from app.core.numeric import numeric_value
    from app.features.championship import service as championship_service
    from app.features.waivers import production as production_module, service as waiver_service

    assert championship_service._numeric is numeric_value
    assert waiver_service._numeric is numeric_value
    assert production_module.numeric_value is numeric_value
    for name in ("PRIOR_GAMES", "SEASON_BLEND_LABEL", "season_blend", "SeasonBucketTotals",
            "freshness", "log_average", "numeric_stats", "production", "player_value"):
        assert getattr(waiver_service, name) is getattr(production_module, name), name


def test_production_import_is_independent_of_database_config_and_providers(tmp_path):
    environment = os.environ.copy()
    for name in ("DATABASE_URL", "TEST_DATABASE_URL"):
        environment.pop(name, None)
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    # A fresh process and empty cwd exclude already-loaded modules and repository .env files.
    script = """
import importlib.abc
import os
import sys

assert "DATABASE_URL" not in os.environ and "TEST_DATABASE_URL" not in os.environ
forbidden = ("app.core.database", "app.core.config", "app.features.championship",
             "app.features.yahoo", "app.services.yahoo")

def blocked(name):
    return any(name == prefix or name.startswith(prefix + ".") for prefix in forbidden)

class NoRuntimeImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if blocked(fullname):
            raise AssertionError("forbidden runtime import: " + fullname)

sys.meta_path.insert(0, NoRuntimeImports())
from app.features.waivers.production import numeric_stats, player_value
assert callable(player_value)
assert numeric_stats({"PTS": "12.5", "REB": 0, "AST": True, "TOV": float("nan")}) == {
    "PTS": 12.5, "REB": 0.0}
assert not any(blocked(name) for name in sys.modules)
print("production import independent: no DB URLs or DB/config/Yahoo/championship modules")
"""
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "production import independent" in result.stdout


# ---- DB-backed: load_context on the shared test_waivers fixture world, every mode ----

def _mutate(f):
    async def change():
        async with SessionFactory() as session, session.begin():
            identities = {name: await session.get(PlayerIdentity, pid) for name, pid in f.ids.items()}
            league = await session.get(League, f.league)
            year = league.season
            prior_season = f"{year - 1}-{str(year)[-2:]}"
            now = datetime.now(timezone.utc)
            today = now.astimezone(WAIVER_TIMEZONE).date()

            async def logs(name):
                return list((await session.scalars(select(PlayerGameLog).where(
                    PlayerGameLog.nba_player_id == identities[name].nba_player_id))).all())

            async def earlier_log(name, payload):
                nba_id = identities[name].nba_player_id
                game_id = f"{nba_id}-earlier"
                season = f"{year}-{str(year + 1)[-2:]}"
                any_game = (await session.scalars(select(NbaGame).where(NbaGame.game_id.like(f"{nba_id}-%")))).first()
                session.add(NbaGame(game_id=game_id, season=season, game_date=today - timedelta(days=20),
                    home_team_id=any_game.home_team_id, away_team_id=any_game.away_team_id, source_payload={}, imported_at=now))
                await session.flush()
                session.add(PlayerGameLog(nba_player_id=nba_id, game_id=game_id, season=season, season_type="Regular Season",
                    game_date=today - timedelta(days=20), stats_payload=payload, source_payload={}, imported_at=now))

            # guard: one earlier game (10 FP) and a fresh prior season (30 FP/G over 50 games).
            await earlier_log("guard", {"PTS": 10, "MIN": 25})
            session.add(NbaPlayerSeasonStats(nba_player_id=identities["guard"].nba_player_id, season=prior_season,
                season_type="Regular Season", games_played=50, games_started=10, base_stats={"PTS": 30},
                advanced_stats={}, source_payload={}, imported_at=now))
            # opponent: a stale prior season is never blended.
            session.add(NbaPlayerSeasonStats(nba_player_id=identities["opponent"].nba_player_id, season=prior_season,
                season_type="Regular Season", games_played=60, games_started=10, base_stats={"PTS": 100},
                advanced_stats={}, source_payload={}, imported_at=now - timedelta(days=9)))
            # unknown: an earlier game without the scoring field (EARLIER bucket has games but no value).
            await earlier_log("unknown", {"MIN": 20})
            # weak (a manager roster member): one recent log lacks the scoring field -> unmeasured.
            row = (await logs("weak"))[0]
            row.stats_payload = {"MIN": row.stats_payload["MIN"]}
            # star: logs imported eight days ago -> stale recent evidence.
            for row in await logs("star"):
                row.imported_at = now - timedelta(days=8)
            # center: season stats imported eight days ago -> stale Season Evidence.
            stats = (await session.scalars(select(NbaPlayerSeasonStats).where(
                NbaPlayerSeasonStats.nba_player_id == identities["center"].nba_player_id))).one()
            stats.imported_at = now - timedelta(days=8)
        await engine.dispose()
    asyncio.run(change())


# name: (recent state, recent value, ros state, ros value, weekly value, ros-mode value, current games)
EXPECTED = {
    # (4 x 40 + 1 x 10 + 2 x 30) / (4 + 1 + 2) = 230 / 7
    "guard": ("available", 40, "available", 35, 230 / 7, 35, 30),
    "weak": ("missing", None, "available", 5, None, 5, 30),
    "opponent": ("available", 15, "available", 20, 15, 20, 30),
    "center": ("available", 20, "stale", 45, 20, None, 30),
    "star": ("stale", 50, "available", 20, None, 20, 30),
    "out": ("available", 99, "available", 99, 99, 99, 30),
    "inactive": ("available", 99, "available", 99, 99, 99, 30),
    "unknown": ("available", 10, "available", 10, None, 10, 30),
    "unmapped": ("missing", None, "missing", None, None, None, 0),
}


def test_load_context_valuation_is_consistent_for_every_player_and_mode(persisted):  # noqa: F811
    f = persisted
    _mutate(f)
    for mode in MODES:
        async def load():
            async with SessionFactory() as session:
                return await load_context(session, f.league, f.team1, mode)
        ctx = asyncio.run(load())
        asyncio.run(engine.dispose())
        names = {row.player_name: row for row in ctx.players.values()}
        assert set(names) == set(EXPECTED)
        for name, (recent_state, recent, ros_state, ros, weekly, ros_value, games) in EXPECTED.items():
            row = names[name]
            context = f"{mode} {name}"
            assert row.data_quality["recent"].state == recent_state, context
            assert row.data_quality["ros"].state == ros_state, context
            assert row.recent.value == (pytest.approx(recent) if recent is not None else None), context
            assert row.ros.value == (pytest.approx(ros) if ros is not None else None), context
            expected = ros_value if mode == "ros" else weekly
            assert row.ranking_value.value == (pytest.approx(expected) if expected is not None else None), context
            # load_context then turns the ranking value into its midrank percentile among measured players.
            measured = sorted(values[5 if mode == "ros" else 4] for values in EXPECTED.values()
                if values[5 if mode == "ros" else 4] is not None)
            percentile = None if expected is None else 100 * (sum(number < expected - 1e-9 for number in measured)
                + sum(abs(number - expected) <= 1e-9 for number in measured) / 2) / len(measured)
            assert row.components.player_value == (pytest.approx(percentile) if percentile is not None else None), context
            assert row.current_season_games == games, context
            assert row.recent.scoring_weights == {"PTS": 1}
            if mode == "ros":
                assert row.ranking_value.label == ROS_LABEL and row.ranking_value.buckets == [], context
        guard = names["guard"].ranking_value
        unknown = names["unknown"].ranking_value
        opponent = names["opponent"].ranking_value
        star = names["star"].ranking_value
        if mode != "ros":
            assert guard.label == BLEND_LABEL
            # Bucket shares are rounded to four places (4 / 7 -> 0.5714); the prior share is the exact 2 / 7.
            assert guard.recent_weight == 0.5714 and guard.prior_weight == pytest.approx(2 / 7)
            assert (guard.historical_value, guard.historical_games) == (pytest.approx(30), 50)
            assert [(row.key, row.games) for row in guard.buckets] == [("RECENT", 4), ("EARLIER", 1), ("PRIOR", 50)]
            assert unknown.label == "Season production unavailable: a current-season game has no computable Yahoo FP/G"
            assert opponent.historical_value is None and opponent.prior_weight is None
            assert opponent.recent_weight == pytest.approx(1)
            # Stale recent evidence fails the gate before any blend: basis label, no buckets.
            assert star.label == BLEND_LABEL and star.buckets == []
