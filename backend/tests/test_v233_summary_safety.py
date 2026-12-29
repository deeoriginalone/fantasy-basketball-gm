"""V2.3.3 Phase M + safety - learning summary labels, read-only route, separation (tests AD, AE, AF, AG, AH)."""

import ast
import copy
import json
import pathlib

import pytest

from app.learning import learning_summary as ls

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
V233_MODULES = ("capture", "outcomes", "error_intelligence", "root_cause", "taxonomy", "experiments",
    "champion_challenger", "learning_cycle", "decision_history", "diagnostics", "learning_summary", "v233_cli")
CREATED = "2026-12-28T23:00:00+00:00"


def _store(genuine=3, shadow=12, observed=0):
    out = [{"classification": "GENUINE PREGAME", "model_id": "A", "outcome_status": "PENDING - OUTCOME NOT YET "
        "OBSERVED", "prediction_created_at": "2026-12-28T22:30:16+00:00", "scheduled_tipoff": "2026-12-29T00:30:00+00:00"}
        for _ in range(genuine)]
    out += [{**out[0], "classification": "SHADOW PREDICTION", "model_id": "E"} for _ in range(shadow)] if out else []
    return out


def _inputs():
    return {"error-intelligence": {"label": "HISTORICAL BACKTEST", "segments": [
                {"model": "A", "dimension": "overall", "value": "*", "n": 5000, "bias": 0.4, "mae": 7.44, "rmse": 9.9,
                 "label": "OBSERVED ERROR", "pattern": "CONSISTENT UNDERPREDICTION", "by_window": {}}],
            "findings": [{"model": "A", "dimension": "overall", "value": "*", "n": 5000, "label": "OBSERVED ERROR",
                "pattern": "CONSISTENT UNDERPREDICTION", "bias": 0.4}], "latest_game_date": "2026-12-27",
            "evaluation_windows": [4, 5, 6, 7, 8]},
        "experiments": {"experiments": [{"id": "X1", "promotion_verdict": "REJECTED", "hypothesis": "h",
            "result": {"mae_difference": 0.1}}]},
        "champion-challenger": {"verdict": {"verdict": "KEEP CHAMPION"}, "champion": "A", "metrics": {}}}


def test_ag_labels_and_live_prediction_states():
    none = ls.build_learning_summary(_inputs(), [], created_at=CREATED, sources={})
    assert none["live_predictions"]["status"] == ls.NO_LIVE
    pending = ls.build_learning_summary(_inputs(), _store(), created_at=CREATED, sources={})
    live = pending["live_predictions"]
    assert live["status"] == ls.LIVE_PENDING and live["genuine_recorded"] == 3 and live["genuine_evaluated"] == 0
    assert live["shadow_recorded"] == 12 and live["label"] == ls.GENUINE
    compact = pending["compact"]
    assert set(compact) == set(ls.COMPACT_KEYS)
    for item in compact.values():
        assert item["label"] in ls.LABELS
    assert compact["predictions_evaluated"]["label"] == ls.BACKTEST
    assert compact["active_champion"]["value"] == "A"
    assert compact["decision_outcome_coverage"]["text"] == ls.DECISION_NOT_VERIFIABLE
    assert set(ls.LABELS) == {"HISTORICAL BACKTEST", "GENUINE PREGAME", "SHADOW PREDICTION", "SYNTHETIC TEST",
        "INSUFFICIENT EVIDENCE"}
    ls.validate(pending)


def test_ag_synthetic_inputs_are_never_shown_as_nba_outcomes():
    doc = ls.build_learning_summary(_inputs(), _store(), created_at=CREATED, sources={}, synthetic=True)
    assert all(item["label"] == ls.SYNTHETIC for item in doc["compact"].values())
    assert doc["banner"] == ls.SYNTHETIC_BANNER
    ls.validate(doc)


def test_ah_validator_rejects_fabricated_or_inconsistent_claims():
    doc = ls.build_learning_summary(_inputs(), _store(), created_at=CREATED, sources={})
    ls.validate(doc)

    def broken(mutate):
        bad = copy.deepcopy(doc)
        mutate(bad)
        bad["sha256"] = ls.checksum(bad)
        with pytest.raises(ValueError):
            ls.validate(bad)
    broken(lambda d: d["compact"]["active_champion"].update(value="E"))
    broken(lambda d: d["live_predictions"].update(genuine_evaluated=5))          # more evaluated than recorded
    broken(lambda d: d["live_predictions"].update(status=ls.LIVE_EVALUATED))     # evaluated without outcomes
    broken(lambda d: d["compact"]["decision_outcome_coverage"].update(text="Decisions improved by 12%"))
    broken(lambda d: d["details"]["experiment_results"][0].update(promotion_verdict="PROMOTED"))
    broken(lambda d: d["compact"]["recent_prediction_error"].update(label="LIVE"))
    tampered = copy.deepcopy(doc)
    tampered["compact"]["recent_prediction_error"]["value"] = 1.0
    with pytest.raises(ValueError):
        ls.validate(tampered)  # checksum


def test_ag_route_is_read_only_fail_closed_and_fixed_path(tmp_path):
    from app.features.learning_report import router as lr
    assert lr.load_learning_summary(None)["status"] == "NOT CONFIGURED"
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT
    doc = ls.build_learning_summary(_inputs(), _store(), created_at=CREATED, sources={})
    (tmp_path / ls.SUMMARY_FILE).write_bytes(ls.summary_bytes(doc))
    ok = lr.load_learning_summary(str(tmp_path))
    assert ok["status"] == "AVAILABLE" and ok["summary"]["sha256"] == doc["sha256"]
    bad = json.loads((tmp_path / ls.SUMMARY_FILE).read_text())
    bad["compact"]["active_champion"]["value"] = "E"
    (tmp_path / ls.SUMMARY_FILE).write_text(json.dumps(bad))
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT
    (tmp_path / ls.SUMMARY_FILE).write_text("{not json")
    assert lr.load_learning_summary(str(tmp_path))["summary"] is None
    routes = [r for r in lr.router.routes if getattr(r, "path", "").endswith("/learning-summary")]
    assert len(routes) == 1 and routes[0].methods == {"GET"}


def _source(name):
    return (APP / "learning" / f"{name}.py").read_text()


def test_ad_af_no_database_write_or_transaction_path_in_v233_modules():
    forbidden = ("AsyncSession", "create_engine", "create_async_engine", "session.add", ".commit(", "app.core.database",
        "INSERT INTO", "UPDATE ", "DELETE FROM", "alembic", "migration", "get_session", "add_drop_transaction",
        "submit_transaction", "transactions/", "oauth")
    for name in V233_MODULES:
        text = _source(name)
        for token in forbidden:
            assert token not in text, f"{name} contains {token}"


def test_ae_no_provider_refresh_or_network_imports_in_v233_modules():
    banned_prefixes = ("httpx", "requests", "urllib", "socket", "http", "nba_api", "app.services", "app.features.yahoo",
        "app.integrations", "aiohttp")
    for name in V233_MODULES:
        tree = ast.parse(_source(name))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            for imported in names:
                assert not imported.startswith(banned_prefixes), f"{name} imports {imported}"


def test_ad_persistence_prototype_is_not_part_of_the_app_or_its_ordered_revisions():
    from app.core import migrations
    assert list(migrations.MIGRATIONS) == ["0001_draft_persistence", "0002_internal_mock_drafts",
        "0003_mock_lifecycle_and_practice", "0004_draft_sync_reconciliation", "0005_progressive_live_draft_order",
        "0006_observer_connections"]
    for path in APP.rglob("*.py"):
        assert "v233_persistence_prototype" not in path.read_text(), path
    assert not list((APP / "learning").glob("*persistence*"))
