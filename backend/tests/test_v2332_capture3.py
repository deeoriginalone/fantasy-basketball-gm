"""V2.3.3.2 Phase M - next-capture schema (owner section 18; adversarial cases AI, AJ; DQ F5/F7, Guardian L5).

Disposable storage only (tmp_path). No real capture is run; store-2 is never opened for writing and remains readable.
"""

import copy
import json

import pytest

from test_v2331_store_selection import build
from test_v2332_fixtures import LEAGUE

from app.learning import capture as cap
from app.learning import status_semantics as ss
from app.learning import store_selection as sel
from app.learning import v2332_capture_schema as c3

AS_OF = "2026-12-28T11:35:41+00:00"
STALE_AT = "2026-12-25T11:35:41+00:00"          # > 24 h before the 2026-12-28T22:40Z evidence cutoff


def _raw(record, klass=ss.VERIFIED_NO_DESIGNATION):
    """Raw Yahoo/identity/NBA inputs that the canonical interpreter maps to `klass` (Fix Round 1, DQ L2: the class
    is computed from raw inputs, never supplied)."""
    payload = {"player_id": "6001", "player_key": "478.p.6001", "editorial_team_abbr": "BOS"}
    imported = AS_OF
    if klass == ss.EXPLICIT_STATUS:
        payload["status"] = "O"
    elif klass == ss.UNRECOGNIZED_STATUS:
        payload["status"] = "GTD"
    elif klass == ss.STALE_STATUS_EVIDENCE:
        imported = STALE_AT
    elif klass == ss.UNVERIFIED_IDENTITY:
        payload.update(player_id="9999", player_key=None)
    observation = None if klass == ss.MISSING_STATUS_EVIDENCE else {"payload": payload, "imported_at": imported,
        "league_key": LEAGUE}
    return {"observation": observation, "identity": {"yahoo_player_id": "6001", "status": None, "team": "BOS",
        "player_name": "Synthetic Guard", "nba_player_id": record["player_id"]},
        "nba_players": [{"nba_player_id": record["player_id"], "player_name": "Synthetic Guard", "team_id": "T1",
            "team_abbreviation": "BOS"}], "abbreviations": {"T1": "BOS"}, "rosters_complete": True}


def _up(record, klass=ss.VERIFIED_NO_DESIGNATION, **kw):
    return c3.upgrade(record, league_key=kw.pop("league_key", LEAGUE), **{**_raw(record, klass), **kw})


def _v2_records(tmp_path, shadow=True):
    _, _, records = build(tmp_path, shadow=shadow)
    return [{k: v for k, v in r.items() if k not in ("sequence", "prev_record_sha256")} for r in records]


def _v3(tmp_path, klass=ss.VERIFIED_NO_DESIGNATION):
    return [_up(r, klass) for r in _v2_records(tmp_path)]


# ---------------------------------------------------------------- AI. schema version

def test_ai_new_schema_version_is_bumped_and_distinct():
    assert c3.SCHEMA_VERSION == "v2332-pregame-capture-3"
    assert c3.SCHEMA_VERSION != cap.SCHEMA_VERSION == "v233-pregame-capture-2"
    assert c3.PREVIOUS_SCHEMA_VERSIONS == ("v233-pregame-capture-1", "v233-pregame-capture-2")


def test_ai_upgrade_records_league_status_class_and_freshness_policy(tmp_path):
    record = _v3(tmp_path)[0]
    assert record["schema_version"] == c3.SCHEMA_VERSION and record["league_key"] == LEAGUE
    evidence = record["availability"]["status_evidence"]
    assert evidence["class"] == ss.VERIFIED_NO_DESIGNATION and evidence["policy_version"] == ss.POLICY_VERSION
    assert evidence["as_of"] == AS_OF and evidence["health_claim"] is False and evidence["source"] == ss.SOURCE
    assert record["source_freshness"]["policy_version"] == "v2331-source-freshness-1"
    assert record["field_semantics"]["source_freshness"].startswith("v2331-source-freshness-1")
    c3.validate_record3(record)


def test_ai_upgrade_never_mutates_the_input(tmp_path):
    records = _v2_records(tmp_path)
    frozen = copy.deepcopy(records)
    [_up(r) for r in records]
    assert records == frozen


@pytest.mark.parametrize("version", ["v233-pregame-capture-2", "v233-pregame-capture-1", "v9", None])
def test_ai_validator_rejects_other_schema_versions(tmp_path, version):
    record = _v3(tmp_path)[0]
    record["schema_version"] = version
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(record)


def test_ai_missing_league_key_is_rejected(tmp_path):
    record = _v3(tmp_path)[0]
    del record["league_key"]
    with pytest.raises(cap.CaptureError, match="league"):
        c3.validate_record3(record)


def test_ai_wrong_league_cannot_be_upgraded(tmp_path):
    with pytest.raises(cap.CaptureError):
        _up(_v2_records(tmp_path)[0], league_key="")


# ---------------------------------------------------------------- AJ. Yahoo status evidence class

@pytest.mark.parametrize("klass", list(ss.CLASSES))
def test_aj_every_canonical_class_is_storable(tmp_path, klass):
    record = _up(_v2_records(tmp_path)[0], klass)
    c3.validate_record3(record)
    assert record["availability"]["status_evidence"]["class"] == klass


@pytest.mark.parametrize("change", [{"class": "HEALTHY"}, {"class": None}, {"health_claim": True},
    {"policy_version": "other-policy"}, {"as_of": "2026-12-28T23:30:00+00:00"},
    {"class": ss.EXPLICIT_STATUS, "status": None}, {"class": ss.VERIFIED_NO_DESIGNATION, "as_of": None},
    {"source": ""}])
def test_aj_invalid_status_evidence_is_rejected(tmp_path, change):
    record = _up(_v2_records(tmp_path)[0])
    record["availability"]["status_evidence"].update(change)      # tampered after the canonical computation
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(record)


def test_aj_missing_status_evidence_block_is_rejected(tmp_path):
    record = _v3(tmp_path)[0]
    del record["availability"]["status_evidence"]
    with pytest.raises(cap.CaptureError, match="status evidence"):
        c3.validate_record3(record)


def test_aj_missing_status_is_never_a_health_claim(tmp_path):
    record = _up(_v2_records(tmp_path)[0], ss.MISSING_STATUS_EVIDENCE)
    assert record["availability"]["status_evidence"]["health_claim"] is False
    assert record["availability"]["status_evidence"]["status"] is None


def test_aj_assessment_comes_from_the_canonical_interpreter_shape():
    assert set(c3.STATUS_EVIDENCE_FIELDS) == {"class", "policy_version", "status", "as_of", "source", "health_claim",
        "reason"}
    assert c3.STATUS_POLICY_VERSION == ss.POLICY_VERSION


# ---------------------------------------------------------------- disposable store

def test_capture3_store_appends_verifies_and_refuses_duplicates(tmp_path):
    records = _v3(tmp_path)
    path = tmp_path / "disposable" / "pregame3.jsonl"
    store = c3.CaptureStore3(path)
    written = store.append_many(records)
    assert len(written) == len(records)
    head = json.loads(path.with_name(path.name + ".head.json").read_text())
    assert head["schema_version"] == c3.SCHEMA_VERSION and head["count"] == len(records)
    assert len(list(store.records())) == len(records)
    with pytest.raises(cap.CaptureError):
        store.append_many(records[:1])
    with pytest.raises(cap.CaptureError):
        store.append_many([_v2_records(tmp_path / "x")[0]])           # a v2 record cannot enter a v3 store


def test_capture3_genuine_only_for_champion(tmp_path):
    record = next(r for r in _v3(tmp_path) if r["model_id"] == "B")
    record["classification"] = cap.GENUINE_PREGAME
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(record)


def test_capture3_store_is_selectable_through_the_registry_contract(tmp_path):
    records = _v3(tmp_path)
    root = tmp_path / "root3"
    (root / "artifacts").mkdir(parents=True)
    src = tmp_path / "root" / "artifacts"
    for item in src.iterdir():
        (root / "artifacts" / item.name).write_bytes(item.read_bytes())
    path = root / "store" / "pregame.jsonl"
    c3.CaptureStore3(path).append_many(records)
    import hashlib
    entry = sel.ApprovedStore(store_id="synthetic-3", relative_path="store/pregame.jsonl",
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), count=len(records),
        head_last_sha256=json.loads(path.with_name("pregame.jsonl.head.json").read_text())["last_sha256"],
        schema_version=c3.SCHEMA_VERSION, artifacts_dir="artifacts",
        artifacts={p.name.split("_")[0]: p.name for p in (root / "artifacts").iterdir()},
        evidence_label=sel.SYNTHETIC_TEST, approved=True, note="disposable v3 store")
    chosen = sel.select_store("synthetic-3", path, root=root, registry={"synthetic-3": entry})
    assert chosen.provenance["schema_version"] == c3.SCHEMA_VERSION and len(chosen.records) == len(records)


def test_store2_reading_path_is_unchanged(tmp_path):
    root, registry, records = build(tmp_path)
    chosen = sel.select_store("synthetic-store", root / "store" / "pregame.jsonl", root=root, registry=registry)
    assert chosen.provenance["schema_version"] == cap.SCHEMA_VERSION == "v233-pregame-capture-2"
    assert sel.REGISTRY["v233-pregame-store-2"].schema_version == "v233-pregame-capture-2"


def test_no_real_capture_entrypoint_and_no_scheduler():
    source = open(c3.__file__).read()
    for forbidden in ("schedule", "cron", "apscheduler", "fetch_", "httpx", "requests", "sqlalchemy", "asyncpg",
            "pregame-store-2"):
        assert forbidden not in source.lower().replace("scheduled_tipoff", "").replace("schedule_input_version", "")
