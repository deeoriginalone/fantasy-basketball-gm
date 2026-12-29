"""V2.3.3.2 CLI glue (app.learning.v2332_cli): evaluation detail derivation, extract guards, command table.

SYNTHETIC TEST only. The real end-to-end run is evidenced under qa-work/v2332-genuine-evaluation/runs/.
"""

import json
from argparse import Namespace

import pytest

from test_v2331_safety import NOW, _evaluation, _summary
from test_v2332_fixtures import FIELDS, LEAGUE, OBSERVED, box, champion, game_for, identities_for, store

from app.learning import cli as base
from app.learning import learning_summary as ls
from app.learning import v2332_cli as cli
from app.learning import v2332_evaluation as ev


def _genuine_eval(evaluated=0, pending=359, mae=None, bias=None, last=None):
    return {"evaluation_version": ev.EVALUATION_VERSION, "label": ev.GENUINE_LABEL, "evidence_label": ev.GENUINE_LABEL,
        "genuine_recorded": 359, "genuine_evaluated": evaluated, "genuine_pending": pending,
        "genuine_excluded": 359 - evaluated - pending, "genuine_participation_only": 0,
        "last_evaluated_game_date": last, "comparisons": [{"status": "INSUFFICIENT EVIDENCE"}],
        "by_model": {"A": {"metrics": {"mae": mae, "bias": bias}}},
        "sections": {"shadow_model_comparison": {"counts": {"recorded": 1436, "evaluated": 0, "pending": 1436,
            "excluded": 0, "participation_only": 0}}},
        "source_freshness": {"state": "FRESH", "as_of": "2026-12-28T11:35:12+00:00",
            "assessed_at": "2026-12-29T02:39:00+00:00", "expires_at": "2026-12-29T11:35:12+00:00",
            "outcome_data_predates_tipoffs": True,
            "label": "SYNC FRESHNESS - outcome data predates all store-2 tipoffs"}}


PROTECTION = {"verdict": "KEEP CHAMPION", "promotion": ev.PROMOTION_NOT_JUSTIFIED}


def test_detail_from_a_pending_genuine_evaluation_validates_in_the_summary():
    detail = cli.evaluation_detail(_genuine_eval(), PROTECTION)
    assert detail["genuine"]["recorded"] == 359 and detail["genuine"]["evaluated"] == 0
    assert detail["genuine"]["pending"] == 359 and detail["genuine"]["mae"] is None
    assert detail["genuine"]["champion_status"] == "KEEP CHAMPION - PROMOTION NOT JUSTIFIED"
    assert detail["historical_backtest"]["label"] == ls.BACKTEST and detail["historical_backtest"]["champion_mae"] == 7.4432
    ls.validate(_summary(_evaluation(), evaluation_detail=detail), now=NOW)


def test_detail_carries_accuracy_only_when_rows_were_evaluated():
    detail = cli.evaluation_detail(_genuine_eval(100, 259, mae=6.5, bias=-0.25, last="2026-12-29"), PROTECTION)
    assert (detail["genuine"]["mae"], detail["genuine"]["bias"]) == (6.5, -0.25)
    assert detail["genuine"]["last_evaluated_game_date"] == "2026-12-29"
    ls.validate(_summary(_evaluation(evaluated=100, pending=259), evaluation_detail=detail), now=NOW)


def test_a_synthetic_evaluation_never_becomes_a_genuine_detail_block(tmp_path):
    chosen = store(tmp_path, shadow=True)
    game, logs = game_for(chosen, {r["player_id"]: box(pts=10, minutes=20) for r in champion(chosen)})
    out = ev.evaluate(chosen, [game], logs, FIELDS, observed_at=OBSERVED, result_input_version="s",
        league_key=LEAGUE, identities=identities_for(chosen))
    out["source_freshness"] = {"state": "FRESH", "as_of": OBSERVED}
    assert out["label"] == ev.SYNTHETIC_LABEL
    with pytest.raises(base.Refused):
        cli.evaluation_detail(out, PROTECTION)


def _extract_dir(tmp_path, snapshot):
    root = tmp_path / "extract"
    root.mkdir()
    for name in cli.EXTRACT_FILES:
        (root / f"{name}.json").write_text("[]\n")
    (root / "transaction-snapshot.txt").write_text(json.dumps(snapshot))
    (root / "read-started-at.txt").write_text("2026-12-29T03:39:00Z")
    (root / "read-finished-at.txt").write_text("2026-12-29T03:39:01Z")
    return root


def test_extract_must_come_from_one_repeatable_read_read_only_transaction(tmp_path):
    good = _extract_dir(tmp_path, {"isolation": "repeatable read", "read_only": "on"})
    tables, manifest = cli._extract(Namespace(extract=str(good)))
    assert manifest["read_finished_at"] == "2026-12-29T03:39:01Z" and set(tables) == set(cli.EXTRACT_FILES)
    (good / "transaction-snapshot.txt").write_text(json.dumps({"isolation": "read committed", "read_only": "off"}))
    with pytest.raises(base.Refused):
        cli._extract(Namespace(extract=str(good)))
    (good / "games.json").unlink()
    with pytest.raises(base.Refused):
        cli._extract(Namespace(extract=str(good)))


def test_league_and_settings_must_agree():
    with pytest.raises(base.Refused):
        cli._league({"league": [{"league_key": "478.l.50505"}], "league_settings": [{"league_key": "478.l.1"}]})
    assert cli._league({"league": [{"league_key": "478.l.50505"}],
        "league_settings": [{"league_key": "478.l.50505"}]}) == "478.l.50505"


def test_command_table_has_no_capture_refresh_or_promotion_command():
    assert set(cli.COMMANDS) == {"audit-store", "evaluate", "learning-summary"}
    parser = cli.parser()
    assert parser.parse_args(["evaluate", "--out", "/x"]).command == "evaluate"
    with pytest.raises(SystemExit):
        parser.parse_args(["reassess-store", "--out", "/x"])


def test_explicit_store_selection_is_required(tmp_path):
    with pytest.raises(base.Refused):
        cli._selected(Namespace(store_id=None, store_path=None, root=None), {"league": [], "league_settings": []})
