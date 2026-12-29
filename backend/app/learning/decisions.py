"""Counterfactual decision evaluation (Priorities 4 and 9).

Every output is labelled COUNTERFACTUAL: today's saved rosters are held constant over past weeks, so it is NOT a
historical decision outcome (historical rosters, lineups and waiver pools are not persisted). Daily starting lineups
come from the EXISTING `app.features.lineup.optimizer.optimize_lineup` (literal Yahoo eligibility, IL/IL+ never
start, saved-slot tie-break); the permanent-drop gate is the EXISTING `waivers.explanation.permanent_drop_check`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from types import SimpleNamespace
from typing import Any, Iterable, Mapping, Sequence

from app.features.lineup.optimizer import LineupPlayer, optimize_lineup
from app.features.waivers.explanation import permanent_drop_check

COUNTERFACTUAL_LABEL = "COUNTERFACTUAL — current roster held constant; not a historical decision outcome"
NOT_VERIFIABLE = "OUTCOME NOT VERIFIABLE"
# No dated Yahoo status exists for past days: treated as available (never "uncertain" noise in the tie-break).
HISTORICAL_STATUS = "HISTORICAL_STATUS_UNAVAILABLE"


@dataclass(frozen=True)
class RosterPlayer:
    player_id: str
    name: str
    positions: tuple[str, ...]
    saved_slot: str | None
    team_id: str | None
    injury_slot: bool = False


def _lineup(slots: Sequence[str], roster: Sequence[RosterPlayer], values: Mapping[str, float | None],
        playing: Iterable[str]) -> list[str]:
    playing = set(playing)
    players = [LineupPlayer(player_id=p.player_id, player_name=p.name, positions=tuple(p.positions),
        playable_games=1 if p.player_id in playing else 0, historical_value=values.get(p.player_id),
        status_state=HISTORICAL_STATUS, injury_slot=p.injury_slot) for p in roster]
    saved = {p.player_id: p.saved_slot for p in roster}
    result = optimize_lineup(list(slots), players, saved)
    return sorted(a.player_id for a in result.assignments)


def lineup_day(slots: Sequence[str], roster: Sequence[RosterPlayer], values: Mapping[str, float | None],
        playing: Iterable[str], actual: Mapping[str, float]) -> dict[str, Any]:
    """One day: the model's lineup from `values` on players with a scheduled game, scored on actual FP (a starter
    without a box score scores 0 and is a missed start). Oracle = the same optimizer on actual FP of players who
    appeared (still respecting IL slots and eligibility): the hindsight best, so regret = oracle - realized."""
    starters = _lineup(slots, roster, values, playing)
    realized = sum(actual.get(pid, 0.0) for pid in starters)
    usable = sum(1 for pid in starters if pid in actual)
    oracle_ids = _lineup(slots, roster, {pid: actual[pid] for pid in actual}, actual.keys())
    oracle = sum(actual[pid] for pid in oracle_ids)
    return {"label": COUNTERFACTUAL_LABEL, "starters": starters,
        "expected_fp": sum(values.get(pid) or 0.0 for pid in starters), "realized_fp": realized,
        "usable_starts": usable, "missed_starts": len(starters) - usable, "oracle_fp": oracle,
        "regret": oracle - realized,
        "bench_points": sum(v for pid, v in actual.items() if pid not in starters
            and any(p.player_id == pid and not p.injury_slot for p in roster))}


def _period(slots, roster, dates, values_by_date, playing_by_date, actual_by_date) -> dict[str, float]:
    expected = realized = 0.0
    starts = 0
    for day in dates:
        values = values_by_date.get(day, {})
        starters = _lineup(slots, roster, values, playing_by_date.get(day, set()))
        expected += sum(values.get(pid) or 0.0 for pid in starters)
        starts += len(starters)
        realized += sum(actual_by_date.get(day, {}).get(pid, 0.0) for pid in starters)
    return {"expected": expected, "starts": starts, "realized": realized}


def _id(value: str) -> int | None:
    return int(value) if str(value).isdigit() else None


def transaction_scenarios(slots: Sequence[str], roster: Sequence[RosterPlayer], adds: Sequence[RosterPlayer],
        dates: Sequence[date], values_by_date: Mapping[date, Mapping[str, float]],
        playing_by_date: Mapping[date, set[str]], actual_by_date: Mapping[date, Mapping[str, float]], *,
        model_values: Mapping[str, float], rest_games: Mapping[str, int],
        replacement: tuple[str, str, float] | None, protected: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Every ADD x DROP pair (protected/IL players never dropped): the window re-optimized daily with the existing
    optimizer before and after the move, expected (model) and realized (actual) totals, and the existing
    permanent-drop gate with the replacement level."""
    before = _period(slots, roster, dates, values_by_date, playing_by_date, actual_by_date)
    out = []
    for add in adds:
        for drop in roster:
            if drop.player_id in protected or drop.injury_slot:
                continue
            after_roster = [p for p in roster if p.player_id != drop.player_id] + [add]
            after = _period(slots, after_roster, dates, values_by_date, playing_by_date, actual_by_date)
            net = after["expected"] - before["expected"]
            add_value, drop_value = model_values.get(add.player_id), model_values.get(drop.player_id)
            window_games = sum(1 for day in dates if drop.player_id in playing_by_date.get(day, set()))
            check = None
            if add_value is not None and drop_value is not None:
                explanation = SimpleNamespace(horizon="Next 7 Days", net=net, consistent=True,
                    compensating=["schedule"] if add_value < drop_value else [], refuted=[],
                    add_production=SimpleNamespace(value=add_value, current_season_value=None),
                    drop_production=SimpleNamespace(value=drop_value, current_season_value=None),
                    window_points_gap=net, drop_games=window_games, add_player_id=None, add_name=add.name,
                    drop_name=drop.name)
                best = (None, replacement[1], replacement[2]) if replacement is not None else None
                result = permanent_drop_check(explanation, SimpleNamespace(
                    schedule=SimpleNamespace(rest_of_season_games=rest_games.get(drop.player_id))),
                    (lambda: best) if replacement is not None else None)
                if result is not None:
                    check = result.model_dump()
                    check["replacement_player_id"] = (replacement[0] if result.replacement_name == replacement[1]
                        else add.player_id)
            blocked = check is not None and not check["supported"]
            out.append({"label": COUNTERFACTUAL_LABEL, "add": add.player_id, "drop": drop.player_id,
                "add_name": add.name, "drop_name": drop.name, "before_expected": before["expected"],
                "after_expected": after["expected"], "net_expected_gain": net,
                "extra_usable_starts_expected": after["starts"] - before["starts"],
                "before_realized": before["realized"], "after_realized": after["realized"],
                "realized_gain": after["realized"] - before["realized"], "permanent_drop": check, "blocked": blocked})
    return out


def recommend(scenarios: Sequence[dict[str, Any]]) -> dict[str, Any]:
    allowed = [s for s in scenarios if not s["blocked"] and s["net_expected_gain"] > 0]
    best = max(allowed, key=lambda s: (s["net_expected_gain"], s["add"], s["drop"])) if allowed else None
    return {"label": COUNTERFACTUAL_LABEL, "model_recommended": best if best is not None else "HOLD",
        "owner_executed": "UNKNOWN", "yahoo_confirmed": "UNKNOWN",
        "counterfactual_realized_gain_vs_hold": best["realized_gain"] if best is not None else 0.0}


def historical_transaction_outcome(evidence: Any | None) -> dict[str, Any]:
    if evidence is None:
        return {"status": NOT_VERIFIABLE, "evidence": "UNAVAILABLE: historical waiver pools, transactions and "
            "owner execution are not persisted; only counterfactual scenarios can be computed"}
    return {"status": "EVIDENCE SUPPLIED", "evidence": evidence}


def historical_lineup_outcome(evidence: Any | None) -> dict[str, Any]:
    if evidence is None:
        return {"status": NOT_VERIFIABLE, "evidence": "UNAVAILABLE: historical saved lineups/rosters by date are "
            "not persisted; only counterfactual lineups with the current roster can be computed"}
    return {"status": "EVIDENCE SUPPLIED", "evidence": evidence}


# ---------------------------------------------------------------- league counterfactual fixtures (offline extract)

def _payload_positions(row: dict[str, Any]) -> tuple[str, ...]:
    from app.features.waivers.capacity import eligible_positions_from_payload
    return eligible_positions_from_payload({"eligible_positions": row.get("eligible_positions")}) or ()


def league_slots(extract: dict[str, Any], league_key: str = "478.l.50505") -> list[str]:
    from app.features.waivers.capacity import slot_configuration, starting_slot_list
    settings = next(row for row in extract["league_settings"] if row["league_key"] == league_key)
    slots, problems = slot_configuration(settings.get("roster_positions"))
    if problems:
        raise ValueError(f"saved roster positions unsupported: {problems}")
    return starting_slot_list(slots)


def saved_rosters(extract: dict[str, Any]) -> dict[str, list[RosterPlayer]]:
    from app.features.waivers.capacity import INJURY_SLOTS
    teams: dict[str, list[RosterPlayer]] = {}
    for row in sorted(extract.get("rosters", []), key=lambda r: (r["team_key"], str(r.get("nba_player_id")))):
        slot = str(row.get("roster_position") or "").strip().upper() or None
        pid = str(row["nba_player_id"]) if row.get("nba_player_id") else f"yahoo:{row.get('yahoo_player_id')}"
        teams.setdefault(row["team_key"], []).append(RosterPlayer(player_id=pid, name=row.get("player_name") or pid,
            positions=_payload_positions(row), saved_slot=slot, team_id=None, injury_slot=slot in INJURY_SLOTS))
    return teams


def _schedule(ds, player_id: str, cutoff: date, start: date, end: date):
    """Days in [start, end) on which the player's team as of the cutoff (last pre-cutoff log) has a counting game,
    with the opponent; plus the player's actual FP by day (box score present = appeared)."""
    from app.learning import models as m
    hist = m.history(ds, player_id, cutoff)
    team = hist[-1].team_id if hist else None
    games = {}
    if team:
        for g in ds.team_games.get(team, ()):
            if start <= g.game_date < end:
                games[g.game_date] = g.away_team_id if g.home_team_id == team else g.home_team_id
    actual = {r.game_date: r.fp for r in ds.by_player.get(player_id, ()) if start <= r.game_date < end
        and r.fp is not None}
    return team, games, actual


def window_inputs(ds, backtest_result: dict[str, Any], window_index: int, models: Sequence[str],
        player_ids: Iterable[str]):
    """Per model and day: predicted values, scheduled players and actual FP for the given players in one window."""
    from datetime import timedelta
    from app.learning import backtest as bt
    from app.learning import models as m
    win = backtest_result["windows"][window_index - 1]
    sel = bt.selected_from_json(win["selected"])
    cutoff, start = date.fromisoformat(win["cutoff"]), date.fromisoformat(win["start"])
    end = date.fromisoformat(win["end_exclusive"])
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    factors = m.opponent_factors(ds, cutoff)
    base = {model: {} for model in models}
    values = {model: {d: {} for d in days} for model in models}
    playing = {d: set() for d in days}
    actual = {d: {} for d in days}
    for pid in player_ids:
        if pid.startswith("yahoo:"):
            continue
        _team, games, fp = _schedule(ds, pid, cutoff, start, end)
        for day, opp in games.items():
            playing[day].add(pid)
        for day, value in fp.items():
            actual[day][pid] = value
        for model in models:
            b = bt.model_value(ds, sel, model, pid, cutoff)
            base[model][pid] = b
            for day, opp in games.items():
                values[model][day][pid] = bt.game_prediction(model, b, m.opponent_factor(factors, opp), sel)
    return {"days": days, "cutoff": cutoff, "end": end, "sel": sel, "base": base, "values": values,
        "playing": playing, "actual": actual}


def mask_to_common_coverage(values: Mapping[str, Mapping[str, float | None]], reference: str = "A"
        ) -> dict[str, dict[str, float | None]]:
    """Supplementary diagnostic: hide every model's value where the reference model has none, so both models rank
    exactly the same set of players (isolates ordering quality from coverage differences). Never zero-fills."""
    ref = values[reference]
    return {model: {pid: (v if ref.get(pid) is not None else None) for pid, v in vals.items()}
        for model, vals in values.items()}


def league_lineup_counterfactual(ds, extract: dict[str, Any], backtest_result: dict[str, Any], challenger: str,
        window_indexes: Sequence[int], common_coverage: bool = False) -> dict[str, Any]:
    slots = league_slots(extract)
    rosters = saved_rosters(extract)
    models = ("A", challenger)
    per_team = []
    totals = {model: {"realized_fp": 0.0, "expected_fp": 0.0, "usable_starts": 0, "missed_starts": 0,
        "regret": 0.0, "oracle_fp": 0.0} for model in models}
    diffs = []
    for index in window_indexes:
        for team_key, roster in sorted(rosters.items()):
            data = window_inputs(ds, backtest_result, index, models, [p.player_id for p in roster])
            if common_coverage:
                for day in data["days"]:
                    masked = mask_to_common_coverage({m_: data["values"][m_][day] for m_ in models})
                    for m_ in models:
                        data["values"][m_][day] = masked[m_]
            row = {"window": index, "team_key": team_key, "label": COUNTERFACTUAL_LABEL}
            for model in models:
                agg = {"realized_fp": 0.0, "expected_fp": 0.0, "usable_starts": 0, "missed_starts": 0, "regret": 0.0,
                    "oracle_fp": 0.0}
                for day in data["days"]:
                    out = lineup_day(slots, roster, data["values"][model][day], data["playing"][day],
                        data["actual"][day])
                    for key in agg:
                        agg[key] += out[key]
                row[model] = agg
                for key in agg:
                    totals[model][key] += agg[key]
            diffs.append(row[challenger]["realized_fp"] - row["A"]["realized_fp"])
            per_team.append(row)
    return {"label": COUNTERFACTUAL_LABEL, "slots": slots, "models": list(models), "windows": list(window_indexes),
        "coverage": "common (challenger values hidden where Model A has none)" if common_coverage else
            "native (each model ranks the players it can value)",
        "team_weeks": len(per_team), "totals": totals,
        "challenger_minus_a_realized_fp": sum(diffs),
        "team_weeks_challenger_better": sum(1 for d in diffs if d > 0),
        "team_weeks_challenger_worse": sum(1 for d in diffs if d < 0),
        "team_weeks_equal": sum(1 for d in diffs if d == 0), "per_team_week": per_team,
        "historical_outcome": historical_lineup_outcome(None)}


def pool_with_nba_ids(extract: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Unrostered pool rows usable by the counterfactual (an NBA id is required to see logs) and the count of rows
    excluded for lacking one (19-data-quality-review F9: reported, never silently dropped)."""
    rows = extract.get("unrostered_pool", [])
    pool = [r for r in rows if r.get("nba_player_id")]
    return pool, len(rows) - len(pool)


def transaction_counterfactual(ds, extract: dict[str, Any], backtest_result: dict[str, Any], challenger: str,
        window_indexes: Sequence[int], team_key: str, top_n: int = 5) -> dict[str, Any]:
    from app.learning import models as m
    slots = league_slots(extract)
    roster = saved_rosters(extract)[team_key]
    protected = frozenset(str(r["nba_player_id"]) for r in extract.get("rosters", [])
        if r["team_key"] == team_key and str(r.get("is_undroppable")) == "1" and r.get("nba_player_id"))
    pool, pool_excluded = pool_with_nba_ids(extract)
    out_windows = []
    for index in window_indexes:
        models = ("A", challenger)
        pool_ids = [str(r["nba_player_id"]) for r in pool]
        data = window_inputs(ds, backtest_result, index, models, [p.player_id for p in roster] + pool_ids)
        end = data["end"]
        model_rows = {}
        for model in models:
            ranked = sorted((v, pid) for pid, v in data["base"][model].items() if pid in set(pool_ids) and v is not None)
            ranked.sort(key=lambda t: (-t[0], t[1]))
            model_rows[model] = ranked
        add_ids = sorted({pid for model in models for _, pid in model_rows[model][:top_n]})
        by_id = {str(r["nba_player_id"]): r for r in pool}
        adds = [RosterPlayer(pid, by_id[pid].get("player_name") or pid, _payload_positions(by_id[pid]), None, None)
            for pid in add_ids]
        window = {"window": index, "label": COUNTERFACTUAL_LABEL, "candidate_adds": add_ids, "models": {}}
        for model in models:
            rest = {}
            for p in roster:
                hist = m.history(ds, p.player_id, data["cutoff"]) if not p.player_id.startswith("yahoo:") else ()
                team = hist[-1].team_id if hist else None
                rest[p.player_id] = sum(1 for g in ds.team_games.get(team, ()) if g.game_date >= end) if team else None
            top = model_rows[model][0] if model_rows[model] else None
            scenarios = transaction_scenarios(slots, roster, adds, data["days"], data["values"][model],
                data["playing"], data["actual"], model_values=data["base"][model], rest_games=rest,
                replacement=(top[1], by_id[top[1]].get("player_name"), top[0]) if top else None, protected=protected)
            rec = recommend(scenarios)
            window["models"][model] = {"scenarios": len(scenarios), "blocked": sum(1 for s in scenarios if s["blocked"]),
                "recommendation": rec}
        out_windows.append(window)
    return {"label": COUNTERFACTUAL_LABEL, "team_key": team_key, "protected": sorted(protected),
        "pool_note": "current unrostered pool held constant (historical waiver availability UNAVAILABLE)",
        "pool_players": len(pool), "pool_excluded_without_nba_player_id": pool_excluded,
        "windows": out_windows, "historical_outcome": historical_transaction_outcome(None)}
