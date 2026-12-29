"""V2.3.3 Phase F - the controlled offline learning cycle (owner prompt section 12), steps 1-10.

Each step reports what was actually done from the supplied artefacts; nothing is inferred. Genuine pregame outcomes
are only "observed" once an authorised NBA refresh has imported the box scores, so while they are pending, step 3
is PENDING and genuine-prediction learning cannot proceed. Retraining needs at least MIN_NEW_OUTCOMES newly
observed outcomes (never a single game), challengers are fitted chronologically, and nothing is promoted.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

COMPLETED = "COMPLETED"
PENDING = "PENDING"
NOT_RUN = "NOT RUN"
NO_PROMOTION = "NO PROMOTION - champion A unchanged; promotion is an explicit owner action"
CHAMPION = "A"
MIN_NEW_OUTCOMES = 1000  # pre-declared: roughly two weeks of league-wide player-games, never a single game
GENUINE = "GENUINE PREGAME"


def retrain_allowed(*, new_observed_outcomes: int) -> bool:
    return new_observed_outcomes >= MIN_NEW_OUTCOMES


def _step(n: int, name: str, status: str, detail: str, rule: str) -> dict[str, Any]:
    return {"step": n, "name": name, "status": status, "detail": detail, "rule": rule}


def run_cycle(loaded: Mapping[str, Any], store: Sequence[Mapping[str, Any]] | None, *,
        sources: Mapping[str, Any]) -> dict[str, Any]:
    store = list(store or [])
    by_class: dict[str, int] = {}
    for r in store:
        by_class[r["classification"]] = by_class.get(r["classification"], 0) + 1
    genuine = [r for r in store if r["classification"] == GENUINE]
    observed = [r for r in genuine if str(r.get("outcome_status", "")).startswith("OBSERVED")]
    pending = len(genuine) - len(observed)
    ei, ex, cc = loaded.get("error-intelligence"), loaded.get("experiments"), loaded.get("champion-challenger")
    causes = loaded.get("root-causes")
    steps = [
        _step(1, "Generate predictions", COMPLETED if store else NOT_RUN,
            f"capture store records by class: {by_class or 'none'}",
            "predictions come from the existing model functions; nothing is re-fitted"),
        _step(2, "Freeze predictions before games", COMPLETED if genuine else NOT_RUN,
            f"{len(genuine)} GENUINE PREGAME records frozen in the append-only hash chain before tipoff",
            "genuine only if created before verified tipoff and every source import <= evidence cutoff"),
        _step(3, "Observe actual results", PENDING if pending else (COMPLETED if observed else NOT_RUN),
            f"{pending} genuine predictions PENDING - OUTCOME NOT YET OBSERVED (needs an authorised NBA refresh); "
            f"{len(observed)} observed. Replay outcomes for W4-W8 come from the V2.3.2 backtest.",
            "never mark observed before the game is complete and the box score is imported"),
        _step(4, "Measure prediction errors", COMPLETED if ei else NOT_RUN,
            (f"HISTORICAL BACKTEST: {sum(s['n'] for s in ei['segments'] if s['dimension'] == 'overall')} replay "
             "predictions (all models) scored; genuine errors pending") if ei else "error intelligence not supplied",
            "error = actual - predicted"),
        _step(5, "Identify systematic mistakes", COMPLETED if ei else NOT_RUN,
            f"finding labels: {ei['label_counts']}" if ei else "not supplied",
            "pre-declared minimum sample and repetition; single games never qualify"),
        _step(6, "Determine candidate model components", COMPLETED if causes is not None else NOT_RUN,
            f"{len(causes['records'])} root-cause records (candidate causes, none asserted)" if causes else
            "root-cause records not supplied", "no uncalibrated confidence numbers; causes are candidates"),
        _step(7, "Train challengers on chronologically eligible evidence", COMPLETED if ex else NOT_RUN,
            f"{len(ex['experiments'])} pre-registered experiments, {ex['parameter_combinations']} parameter "
            "combinations" if ex else "experiments not supplied",
            "chronological only: each window sees strictly earlier windows; selection on tuning W1-W3"),
        _step(8, "Evaluate challengers on unseen data", COMPLETED if ex else NOT_RUN,
            "held-out W4-W8: " + ", ".join(f"{e['id']} dMAE {e['result']['mae_difference']:+.4f}"
                for e in ex["experiments"]) if ex else "not supplied",
            "evaluation windows never used for selection"),
        _step(9, "Compare against the champion", COMPLETED if cc else NOT_RUN,
            f"04a verdict: {cc['overall']['verdict']}" if cc else "champion-challenger not supplied",
            "04a rules unchanged; paired comparison on the same player-games"),
        _step(10, "Accept or reject the challenger", COMPLETED if (ex or cc) else NOT_RUN,
            "; ".join(f"{e['id']}: {e['promotion_verdict']}" for e in (ex or {}).get("experiments", []))
                or "no experiment verdicts", "pre-declared gates; no automatic promotion"),
    ]
    return {"steps": steps, "champion": CHAMPION, "promotion": NO_PROMOTION,
        "retrain": {"allowed": retrain_allowed(new_observed_outcomes=len(observed)),
            "new_observed_outcomes": len(observed), "minimum": MIN_NEW_OUTCOMES},
        "sources": dict(sources)}


__all__ = ["run_cycle", "retrain_allowed", "COMPLETED", "PENDING", "NOT_RUN", "NO_PROMOTION", "MIN_NEW_OUTCOMES"]
