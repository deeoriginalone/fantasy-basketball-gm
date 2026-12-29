"""V2.3.3 Phase J - narrow, reusable recommendation diagnostics (owner prompt section 16).

For an add/drop estimate shown by the existing lineup scenario API this module documents:
- the responsible model and the original evidence cutoff;
- whether the figure can be reproduced;
- the main inputs, HOLD versus SWAP, and champion versus challenger where supported;
- uncertainty, and the future outcome evidence needed.

It never tunes, re-weights or excludes players. The scenario figure is a historical-rate estimate, not a captured
pregame prediction.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

FIELDS = ("case", "recommendation", "responsible_model", "original_evidence_cutoff", "reproducibility",
    "main_inputs", "hold_vs_swap", "champion_vs_challenger", "uncertainty", "missing_data",
    "future_outcome_evidence_needed", "prediction_class", "tuning_performed", "player_exclusions", "defects")
NOT_REPRODUCIBLE = "ORIGINAL SNAPSHOT NOT REPRODUCIBLE"
REPRODUCED = "REPRODUCED FROM ARCHIVED SNAPSHOT"
MATCHES_WITHIN_ROUNDING = "CURRENT RECOMPUTATION MATCHES THE SHOWN FIGURE (one-decimal rounding)"
DIFFERS = "CURRENT RECOMPUTATION DIFFERS FROM THE SHOWN FIGURE"
NOT_SUPPORTED = "NOT SUPPORTED"
CLASS = "HISTORICAL-RATE SCENARIO ESTIMATE (not a captured pregame prediction)"
MODELS = ("A", "B", "C", "D", "E")


def _matches(delta: float, claimed: float) -> bool:
    return f"{delta:.1f}" == f"{claimed:.1f}" or abs(delta - claimed) <= 0.05 + 1e-6


def diagnose_case(case: Mapping[str, Any], scenario: Mapping[str, Any], *, model_inputs: Mapping[str, Any],
        per_game: Mapping[str, Mapping[str, float | None]], archived_original: bool) -> dict[str, Any]:
    estimate = scenario.get("historical_rate_estimate") or {}
    delta = estimate.get("delta")
    days = list(scenario.get("days") or [])
    by_day = [{"date": d["date"], "add_starts": d.get("add_starts"), "drop_starts": d.get("drop_starts"),
        "swap_minus_hold": (d["scenario_value_total"] - d["baseline_value_total"])
            if d.get("scenario_value_total") is not None and d.get("baseline_value_total") is not None else None,
        "usable_starts_delta": (d.get("scenario_usable_starts") or 0) - (d.get("baseline_usable_starts") or 0)}
        for d in days]
    claimed = case.get("claimed_delta")
    recomputation = (MATCHES_WITHIN_ROUNDING if delta is not None and claimed is not None and _matches(delta, claimed)
        else DIFFERS)
    defects = []
    first_day = by_day[0] if by_day else None
    label = str(case.get("claimed_label", ""))
    if (scenario.get("window") == "this_week" and first_day and first_day["swap_minus_hold"] is not None
            and any(token in label.lower() for token in ("dec", "december")) and delta is not None
            and abs(first_day["swap_minus_hold"] - delta) > 0.05):
        defects.append({"severity": "LABEL/INTERPRETATION", "finding": f"the shown {claimed} is the rolling "
            f"{scenario.get('window_start')}..{scenario.get('window_end')} window delta ({delta:.2f}), not the "
            f"{first_day['date']} single-day delta ({first_day['swap_minus_hold']:.2f})"})
    per_model: dict[str, Any] = {}
    for model in sorted(set(per_game.get("add", {})) | set(per_game.get("drop", {}))):
        a, d = per_game.get("add", {}).get(model), per_game.get("drop", {}).get(model)
        per_model[model] = ({"add": a, "drop": d, "add_minus_drop": a - d} if a is not None and d is not None
            else {"status": NOT_SUPPORTED, "reason": "a side has no prediction for this model (never zero-filled)"})
    swap_minus_hold = (estimate.get("scenario") - estimate.get("baseline")) if estimate.get("scenario") is not None \
        and estimate.get("baseline") is not None else delta
    totals = scenario.get("totals") or {}
    return {"case": case.get("case"),
        "recommendation": {"add": scenario.get("add_player_name") or case.get("add"),
            "drop": scenario.get("drop_player_name") or case.get("drop"), "shown_delta": claimed,
            "shown_label": case.get("claimed_label"), "executable": scenario.get("executable", False)},
        "responsible_model": {"valuation": scenario.get("valuation_model_version"),
            "scenario": scenario.get("model_version"), "lineup": scenario.get("lineup_model_version"),
            "basis": "Model A (champion) historical FP/G rate through the existing lineup scenario path"},
        "original_evidence_cutoff": {"status": "NOT ARCHIVED", "detail": "the response shown to the owner was not "
            "stored; the recomputation was generated at " + str(scenario.get("generated_at"))},
        "reproducibility": {"status": REPRODUCED if archived_original else NOT_REPRODUCIBLE,
            "current_recomputation": recomputation, "current_delta": delta, "shown_delta": claimed,
            "generated_at": scenario.get("generated_at")},
        "main_inputs": dict(model_inputs),
        "hold_vs_swap": {"hold": estimate.get("baseline"), "swap": estimate.get("scenario"),
            "swap_minus_hold": swap_minus_hold, "window": scenario.get("window"),
            "window_start": scenario.get("window_start"), "window_end": scenario.get("window_end"),
            "days_add_starts": sum(1 for d in by_day if d["add_starts"]),
            "days_drop_starts": sum(1 for d in by_day if d["drop_starts"]),
            "usable_starts_delta": totals.get("usable_starts_delta"), "by_day": by_day,
            "verdict": ("HOLD" if swap_minus_hold is None or swap_minus_hold <= 0 else
                "SWAP ESTIMATED BETTER ON HISTORICAL RATES (not executed; permanent-drop and Yahoo checks are "
                "owner steps)")},
        "champion_vs_challenger": {"window_estimate": {"status": NOT_SUPPORTED, "reason": "the scenario API values "
            "players with Model A only; challenger window totals would need the lineup optimizer re-run per model"},
            "per_game": per_model},
        "uncertainty": list(scenario.get("uncertainty") or []) + list(scenario.get("limitations") or []),
        "missing_data": ["original response snapshot (not archived)", "dated availability/injury evidence",
            "expected minutes (Model A has no minutes output)"],
        "future_outcome_evidence_needed": ["box scores for every window game of both players (NBA refresh, owner "
            "authorised)", "the owner's actual decision (OWNER EXECUTED record) and Yahoo confirmation",
            "realized started points for HOLD vs SWAP over the same window"],
        "prediction_class": CLASS, "tuning_performed": False, "player_exclusions": [], "defects": defects}


def _identity_map(extract: Mapping[str, Any]) -> dict[str, str]:
    out = {}
    for key in ("rosters", "unrostered_pool"):
        for row in extract.get(key, []) or []:
            if row.get("player_identity_id") is not None and row.get("nba_player_id"):
                out[str(row["player_identity_id"])] = str(row["nba_player_id"])
    return out


def _inputs_for(data, nba_id: str | None) -> dict[str, Any]:
    if nba_id is None:
        return {"status": "UNAVAILABLE", "reason": "no NBA identity mapping"}
    games = [g for g in data.by_player.get(nba_id, ()) if g.fp is not None]
    if not games:
        return {"nba_player_id": nba_id, "games": 0, "status": "NO GAMES IN EXTRACT"}
    minutes = [g.minutes for g in games if g.minutes is not None]
    last5 = games[-5:]
    return {"nba_player_id": nba_id, "games": len(games), "season_fp_per_game": round(sum(g.fp for g in games)
        / len(games), 3), "last5_fp_per_game": round(sum(g.fp for g in last5) / len(last5), 3),
        "mean_minutes": round(sum(minutes) / len(minutes), 2) if minutes else None,
        "last_game_date": games[-1].game_date.isoformat()}


def _per_game(store: Sequence[Mapping[str, Any]] | None, nba_id: str | None) -> dict[str, Any]:
    if not store or nba_id is None:
        return {}
    mine = [r for r in store if str(r.get("player_id")) == nba_id]
    if not mine:
        return {m: None for m in MODELS}
    first = min(r["nba_game_date"] for r in mine)
    return {m: next((r["expected_fantasy_points"] for r in mine if r["model_id"] == m and r["nba_game_date"] == first),
        None) for m in MODELS} | {"_game_date": first}


CASES = ({"case": "CASE A", "add_identity": "10467", "drop_identity": "10540", "add": "Yves Missi",
    "drop": "Khaman Maluach", "claimed_delta": 4.6, "claimed_label": "December 28 historical-rate estimate"},
    {"case": "CASE B", "add_identity": "10193", "drop_identity": "10262", "add": "Kevin Porter Jr.",
     "drop": "Quentin Grimes", "claimed_delta": 1.9, "claimed_label": "December 28 historical-rate estimate"})


def diagnose_cases(data, extract: Mapping[str, Any], inputs: Mapping[str, Any], *, backtest=None,
        store: Sequence[Mapping[str, Any]] | None = None, cases: Sequence[Mapping[str, Any]] = CASES
        ) -> dict[str, Any]:
    ids = _identity_map(extract)
    out = []
    for case in cases:
        results = {}
        for window in ("this_week", "today"):
            doc = inputs.get(f"scenarios-{window}") or {}
            for r in doc.get("results", []):
                if str(r.get("add_player_id")) == case["add_identity"] and \
                        str(r.get("drop_player_id")) == case["drop_identity"]:
                    results[window] = r.get("scenario")
        add_id, drop_id = ids.get(case["add_identity"]), ids.get(case["drop_identity"])
        pg_add, pg_drop = _per_game(store, add_id), _per_game(store, drop_id)
        per_game = {"add": {m: v for m, v in pg_add.items() if m in MODELS},
            "drop": {m: v for m, v in pg_drop.items() if m in MODELS}}
        model_inputs = {"add": _inputs_for(data, add_id), "drop": _inputs_for(data, drop_id),
            "per_game_dates": {"add": pg_add.get("_game_date"), "drop": pg_drop.get("_game_date")}}
        primary = results.get("this_week")
        if primary is None:
            out.append({"case": case["case"], "status": "SCENARIO NOT AVAILABLE", "tuning_performed": False,
                "player_exclusions": []})
            continue
        diag = diagnose_case(case, primary, model_inputs=model_inputs, per_game=per_game, archived_original=False)
        today = results.get("today")
        if today is not None:
            est = today.get("historical_rate_estimate") or {}
            diag["single_day_today"] = {"window_start": today.get("window_start"), "delta": est.get("delta"),
                "matches_shown_figure": est.get("delta") is not None and _matches(est["delta"], case["claimed_delta"])}
        out.append(diag)
    return {"label": CLASS, "cases": out, "tuning_performed": False, "player_exclusions": [],
        "note": "diagnostic only: no weights, thresholds, eligibility or player lists were changed"}


__all__ = ["diagnose_case", "diagnose_cases", "FIELDS", "NOT_REPRODUCIBLE", "MATCHES_WITHIN_ROUNDING", "DIFFERS",
    "NOT_SUPPORTED"]
