"""Champion/challenger verdict, exactly the rules pre-registered in 04a (champion = Model A).

Statuses: CHALLENGER ELIGIBLE FOR OWNER REVIEW only when all ten criteria hold; criterion 7 (decision validation)
needs HISTORICAL lineup and add/drop outcomes, which are UNAVAILABLE, so the best attainable status in V2.3.2 is
CHALLENGER PENDING VALIDATION. A significantly worse challenger (paired dMAE CI lower bound > 0) is REJECTED;
anything else keeps the champion. Nothing here promotes a model: promotion is an owner action on an artifact.
"""

from __future__ import annotations

from typing import Any

KEEP = "KEEP CHAMPION"
REJECT = "REJECT CHALLENGER"
PENDING = "CHALLENGER PENDING VALIDATION"
ELIGIBLE = "CHALLENGER ELIGIBLE FOR OWNER REVIEW"
CHAMPION = "A"
MAX_WALL_SECONDS = 600.0
MAX_RSS_BYTES = int(1.5 * 2 ** 30)


def _criterion(cid: int, rule: str, passed: bool, evidence: str) -> dict[str, Any]:
    return {"id": cid, "rule": rule, "passed": bool(passed), "evidence": evidence}


def evaluate(summary: dict[str, Any], *, leakage_passed: bool, performance: dict[str, Any], reproducible: bool,
        decision_validation: dict[str, Any] | None = None) -> dict[str, Any]:
    mae_a = summary.get("pooled_mae_a")
    delta = summary.get("delta_mae")
    ci = summary.get("delta_mae_ci95") or [None, None]
    criteria = []
    ok1 = (delta is not None and ci[1] is not None and mae_a is not None and ci[1] <= -0.10 and delta <= -0.01 * mae_a)
    criteria.append(_criterion(1, "paired dMAE 95% CI upper <= -0.10 FP/game and point <= -1.0% of A's MAE", ok1,
        f"dMAE={delta} CI95={ci} A MAE={mae_a} (-1% = {(-0.01 * mae_a) if mae_a is not None else None})"))
    wins = summary.get("window_mae") or {}
    wins_a = summary.get("window_mae_a") or {}
    better = sorted(k for k in wins if wins[k] is not None and wins_a.get(k) is not None and wins[k] < wins_a[k])
    criteria.append(_criterion(2, "challenger MAE lower than A in >= 4 of 5 evaluation windows", len(better) >= 4,
        f"lower in {len(better)} windows: {better}"))
    pci = summary.get("delta_pairwise_ci95") or [None, None]
    criteria.append(_criterion(3, "d pairwise ordering accuracy 95% CI lower >= -0.005",
        pci[0] is not None and pci[0] >= -0.005, f"CI95={pci}"))
    bias = summary.get("bias")
    criteria.append(_criterion(4, "|bias| <= 0.75 FP/game", bias is not None and abs(bias) <= 0.75, f"bias={bias}"))
    cov = summary.get("coverage_pooled")
    covw = summary.get("coverage_by_window") or {}
    ok5 = (cov is not None and 0.75 <= cov <= 0.85 and len(covw) > 0
        and all(v is not None and 0.70 <= v <= 0.90 for v in covw.values()))
    criteria.append(_criterion(5, "80% coverage in [0.75,0.85] pooled and [0.70,0.90] every window", ok5,
        f"pooled={cov} by window={covw}"))
    n, players = summary.get("n") or 0, summary.get("players") or 0
    criteria.append(_criterion(6, ">= 3,000 evaluation player-games and >= 200 players", n >= 3000 and players >= 200,
        f"player-games={n} players={players}"))
    dv = decision_validation or {}
    ok7 = bool(dv.get("historical") and dv.get("lineup_not_worse") and dv.get("add_drop_not_worse"))
    evidence7 = ("historical decision validation supplied" if ok7 else
        "UNAVAILABLE: historical rosters, lineups and waiver pools are not persisted (02); counterfactual fixtures "
        f"cannot satisfy this criterion (supplied: {dv or 'none'})")
    criteria.append(_criterion(7, "decision validation complete (historical lineup and add/drop not worse)", ok7,
        evidence7))
    criteria.append(_criterion(8, "all leakage tests pass", leakage_passed, f"leakage_passed={leakage_passed}"))
    wall = performance.get("wall_seconds")
    rss = performance.get("peak_rss_bytes")
    single = performance.get("single_process")
    ok9 = wall is not None and rss is not None and wall <= MAX_WALL_SECONDS and rss <= MAX_RSS_BYTES and bool(single)
    criteria.append(_criterion(9, "full backtest <= 10 min wall, peak RSS <= 1.5 GiB, single process", ok9,
        f"wall={wall}s peak_rss={rss}B single_process={single}"))
    criteria.append(_criterion(10, "re-run produces byte-identical artifacts", reproducible,
        f"reproducible={reproducible}"))
    by_id = {c["id"]: c["passed"] for c in criteria}
    if ci[0] is not None and ci[0] > 0:
        status = REJECT
    elif all(by_id.values()):
        status = ELIGIBLE
    elif all(passed for cid, passed in by_id.items() if cid != 7):
        status = PENDING
    else:
        status = KEEP
    return {"model": summary.get("model"), "pooled_mae": summary.get("pooled_mae"), "status": status,
        "criteria": criteria}


def overall_verdict(evaluations: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [{"model": e["model"], "status": e["status"], "pooled_mae": e.get("pooled_mae")} for e in evaluations]
    for status in (ELIGIBLE, PENDING):
        qualifying = [e for e in evaluations if e["status"] == status]
        if qualifying:
            best = min(qualifying, key=lambda e: (e["pooled_mae"], e["model"]))
            return {"verdict": status, "challenger": best["model"], "champion": CHAMPION, "challengers": rows,
                "champion_changed": False, "note": "promotion requires an explicit owner action"}
    return {"verdict": KEEP, "challenger": None, "champion": CHAMPION, "challengers": rows, "champion_changed": False}
