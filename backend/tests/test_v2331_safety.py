"""V2.3.3.1 Phase J summary contract + safety (owner tests Y, Z, AD, AE, AF, AG, AH, AI, AJ).

Static checks pin the files whose behaviour must not change and scan every new V2.3.3.1 module for provider,
database, Yahoo-write and git usage. Summary tests use synthetic inputs only.
"""

import copy
import hashlib
import inspect
import pathlib
import re
from datetime import datetime, timezone

import pytest

from test_v233_summary_safety import _inputs, _store

from app.learning import learning_summary as ls

BACKEND = pathlib.Path(__file__).resolve().parents[1]
APP = BACKEND / "app"
CREATED = "2026-12-29T03:00:00+00:00"
NOW = datetime(2026, 12, 29, 3, 5, tzinfo=timezone.utc)   # fixed validation clock (tests must not depend on today)
NEW_MODULES = ("freshness", "status_semantics", "store_selection", "genuine_evaluation", "v2331_cli")
# sha256 at the V2.3.3.1 baseline (qa-work/v2331-learning-validation/baseline): these files must stay byte-identical.
PINNED = {
    "app/features/waivers/production.py": "49ba5dfd0dd56128c9453f9ec0616ceb893168340c2b88dcdaad36f2356b5f16",
    "app/features/waivers/service.py": "17abd170fa3e5208ea98777e692319c144d1f1415960dfd977be28cc2caf7bc7",
    "app/features/waivers/transaction_gate.py": "3738acea50b2a034a7917daa122473ca5aa387b8896f78f6d29c2cd0795dcb5b",
    "app/features/lineup/optimizer.py": "378155f0f1d24ffb561e808a6e6c87a7533daf015e3bd5f4599dd64ab8115c07",
    "app/services/draft/player_status.py": "52e130d78060f09cd6fad7d06cf07e945548c7b1e3169bfe85deb50195afdc7b",
    "app/core/migrations.py": "86264929bf564dffdfe98bcffa18f7bb0e21a74d58a3dd523a736716a1526fa4",
}
STORE_ID = "v233-pregame-store-2"
STORE_SHA = "b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b"


def _evaluation(recorded=359, evaluated=0, pending=359, excluded=0, participation=0, **over):
    doc = {"store_id": STORE_ID, "store_path": "qa-work/v233-learning-from-mistakes/runs/pregame-store-2/pregame.jsonl",
        "store_sha256": STORE_SHA, "label": ls.GENUINE, "evaluation_cutoff": "2026-12-29T02:00:00+00:00",
        "genuine_recorded": recorded, "genuine_evaluated": evaluated, "genuine_pending": pending,
        "genuine_excluded": excluded, "genuine_participation_only": participation}
    doc.update(over)
    return doc


def _summary(evaluation=None, store=None, **kw):
    return ls.build_learning_summary(_inputs(), _store(genuine=359, shadow=1436) if store is None else store,
        created_at=CREATED, sources={}, evaluation=evaluation, now=NOW, **kw)


# ---------------------------------------------------------------- Y / Z. labels and pending display (summary)

def test_z_zero_genuine_outcomes_are_recorded_pending_never_evaluated():
    doc = _summary(_evaluation())
    live = doc["live_predictions"]
    assert live["genuine_recorded"] == 359 and live["genuine_evaluated"] == 0 and live["genuine_pending"] == 359
    assert live["genuine_excluded"] == 0 and live["status"] == ls.LIVE_PENDING
    assert live["evaluated_text"] == "0 GENUINE PREDICTIONS EVALUATED"
    assert live["headline"] == "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED"
    assert live["evaluation"]["store_sha256"] == STORE_SHA and live["evaluation"]["store_id"] == STORE_ID
    ls.validate(doc, now=NOW)


def test_y_replay_accuracy_stays_historical_backtest_and_challenger_promotion_is_pending():
    doc = _summary(_evaluation())
    assert doc["compact"]["recent_prediction_error"]["label"] == ls.BACKTEST
    assert doc["compact"]["predictions_evaluated"]["label"] == ls.BACKTEST
    assert "PROMOTION PENDING DECISION VALIDATION" in doc["compact"]["challenger_status"]["text"]
    assert doc["live_predictions"]["label"] == ls.GENUINE


@pytest.mark.parametrize("bad", [
    {"genuine_pending": 358},                                     # counts do not add up
    {"genuine_evaluated": -1, "genuine_pending": 360},
    {"genuine_evaluated": 1.5},
    {"store_sha256": "b3d7"},
    {"label": ls.SYNTHETIC},                                      # a synthetic evaluation in a real summary
    {"label": ls.BACKTEST},
    {"evaluation_cutoff": "2027-06-01T00:00:00+00:00"},           # after the summary creation
    {"genuine_recorded": 300, "genuine_pending": 300},            # disagrees with the store's 359 records
])
def test_y_malformed_or_inconsistent_evaluation_blocks_are_rejected(bad):
    doc = _summary()
    good = _evaluation()
    doc["live_predictions"].update({"evaluation": {k: good[k] for k in ("store_id", "store_path", "store_sha256",
        "label", "evaluation_cutoff")}, "genuine_pending": 359, "genuine_excluded": 0,
        "genuine_participation_only": 0, "evaluated_text": "0 GENUINE PREDICTIONS EVALUATED",
        "headline": "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED"})
    doc["sha256"] = ls.checksum(doc)
    ls.validate(doc, now=NOW)                                              # the hand-assembled good block is valid
    broken = copy.deepcopy(doc)
    for key, value in bad.items():
        if key in ("store_sha256", "label", "evaluation_cutoff", "store_id"):
            broken["live_predictions"]["evaluation"][key] = value
        else:
            broken["live_predictions"][key] = value
    broken["sha256"] = ls.checksum(broken)
    with pytest.raises(ValueError):
        ls.validate(broken, now=NOW)
    with pytest.raises(ValueError):
        _summary(_evaluation(**bad))


def test_z_evaluated_genuine_predictions_drop_the_refresh_headline():
    doc = _summary(_evaluation(evaluated=300, pending=40, excluded=15, participation=4))
    live = doc["live_predictions"]
    assert live["status"] == ls.LIVE_EVALUATED and live["evaluated_text"] == "300 GENUINE PREDICTIONS EVALUATED"
    assert "REFRESH" not in live["headline"]
    ls.validate(doc, now=NOW)
    tampered = copy.deepcopy(doc)
    tampered["live_predictions"]["headline"] = "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED"
    tampered["sha256"] = ls.checksum(tampered)
    with pytest.raises(ValueError):
        ls.validate(tampered, now=NOW)


def test_z_summaries_without_an_evaluation_block_stay_valid():
    doc = _summary()
    assert "evaluation" not in doc["live_predictions"]
    ls.validate(doc, now=NOW)
    assert ls.SCHEMA == "v233-learning-summary-1" and len(ls.COMPACT_KEYS) == 8


# ---------------------------------------------------------------- AD / AE. no ranking changes, Model A unchanged

@pytest.mark.parametrize("relative,expected", sorted(PINNED.items()))
def test_ad_ae_ranking_gate_optimizer_status_model_a_and_migrations_are_byte_identical(relative, expected):
    assert hashlib.sha256((BACKEND / relative).read_bytes()).hexdigest() == expected


def test_ae_model_a_identity_and_migrations_are_unchanged():
    from app.core import migrations
    from app.learning import capture as cap
    assert cap.MODEL_VERSIONS["A"] == "waiver-season-blend-phase8"
    assert [key[:4] for key in migrations.MIGRATIONS] == ["0001", "0002", "0003", "0004", "0005", "0006"]


# ---------------------------------------------------------------- AF..AJ static safety of the new modules

def _source(name):
    return (APP / "learning" / f"{name}.py").read_text()


def _code(name):
    """Source without docstrings/comments (so a sentence like 'no Yahoo transactions' is not a finding)."""
    text = re.sub(r'"""[\s\S]*?"""', "", _source(name))
    return re.sub(r"#.*", "", text)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ag_no_provider_refresh_or_import_endpoint(name):
    code = _code(name)
    for token in ("app.services.yahoo", "app.services.nba.client", "app.services.nba.importer",
            "waivers.refresh", "waivers import refresh", "fetch_nba_data", "persist_nba_data", "YahooFantasyClient",
            "import_manager_leagues", "httpx", "requests", "urllib", "aiohttp", "socket"):
        assert token not in code, (name, token)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ah_no_database_access(name):
    code = _code(name)
    for token in ("AsyncSession", "create_async_engine", "create_engine", "SessionFactory", "sqlalchemy",
            "psycopg", "asyncpg", ".execute(", ".commit(", "DATABASE_URL"):
        assert token not in code, (name, token)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ai_no_yahoo_transaction_or_lineup_write(name):
    code = _code(name)
    assert not re.search(r"\.(post|put|patch|delete)\(|/transactions|roster/players|add_drop|submit_", code), name


@pytest.mark.parametrize("name", NEW_MODULES)
def test_aj_no_git_or_shell(name):
    code = _code(name)
    for token in ("subprocess", "os.system", "popen", "Popen", "\"git", "'git"):
        assert token not in code, (name, token)


def test_y_summary_store_registry_mirrors_the_store_selection_registry():
    from app.learning import store_selection as sel
    for store_id, entry in ls.REGISTERED_STORES.items():
        assert sel.REGISTRY[store_id].approved and sel.REGISTRY[store_id].sha256 == entry["sha256"]


def test_af_no_promotion_anywhere_in_the_new_modules():
    for name in NEW_MODULES:
        code = _code(name)
        for token in ("promote(", "set_champion", "Registry(", "write_artifact"):
            assert token not in code, (name, token)
    doc = _summary(_evaluation())
    assert doc["champion"] == "A" and doc["promotion"].startswith("NONE")
