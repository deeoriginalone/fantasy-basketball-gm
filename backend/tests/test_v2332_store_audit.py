"""V2.3.3.2 Phase C - immutable prediction-store audit (owner section 8; adversarial cases N, O, Q, R, S, T, U).

Synthetic stores are written to tmp_path (SYNTHETIC TEST). The audit reuses store_selection.select_store /
verify_records (no second integrity implementation) and stops the evaluation on any failure.
"""

import copy

import pytest

from test_v2331_store_selection import _identity, _select, build
from test_v2332_fixtures import LEAGUE, scheduled_game, with_records

from app.learning import capture as cap
from app.learning import store_selection as sel
from app.learning import v2332_store_audit as audit

STORE_ID = "synthetic-store"


def _setup(tmp_path, shadow=True):
    root, registry, _ = build(tmp_path, shadow=shadow)
    chosen = _select(root, registry)
    rec = next(r for r in chosen.records if r["model_id"] == "A")
    home = rec["team_id"] if rec["home"] else rec["opponent_id"]
    away = rec["opponent_id"] if rec["home"] else rec["team_id"]
    games = [scheduled_game(rec["nba_game_id"], home, away)]
    identities = [{"id": i + 1, "nba_player_id": p} for i, p in
        enumerate(sorted({r["player_id"] for r in chosen.records}))]
    return root, registry, chosen, games, identities


def _audit(chosen, registry, games, identities, league_key=LEAGUE):
    return audit.audit(chosen, games=games, identities=identities, league_key=league_key, registry=registry)


def _failed(out):
    return {c["check"] for c in out["checks"] if not c["passed"]}


def test_c_clean_synthetic_store_passes_every_required_check(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    out = _audit(chosen, registry, games, identities)
    assert out["passed"] is True and _failed(out) == set()
    assert {c["check"] for c in out["checks"]} >= set(audit.REQUIRED_CHECKS)
    assert set(audit.REQUIRED_CHECKS) == {"registered store checksum", "complete hash chain", "record count",
        "unique prediction identity", "model artifact identity", "league identity", "player identity",
        "nba game identity", "team membership", "prediction timestamp", "evidence cutoff", "source timestamps",
        "tipoff timestamp", "prediction classification", "no double-counted player-game"}
    assert out["counts"] == {"records": 12, "genuine": 6, "shadow": 6, "other": 0}
    assert out["store"]["sha256"] == registry[STORE_ID].sha256


def test_q_tampered_in_memory_record_fails_the_chain(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[2]["expected_fantasy_points"] += 1.0
    out = _audit(with_records(chosen, records), registry, games, identities)
    assert out["passed"] is False and "complete hash chain" in _failed(out)
    with pytest.raises(audit.AuditFailed):
        audit.require_passed(out)


def test_c_provenance_checksum_must_be_the_registered_one(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    forged = type(chosen)(records=chosen.records, provenance={**chosen.provenance, "sha256": "0" * 64},
        evidence_label=chosen.evidence_label)
    assert "registered store checksum" in _failed(_audit(forged, registry, games, identities))


def test_o_duplicate_records_fail(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    out = _audit(with_records(chosen, chosen.records + [copy.deepcopy(chosen.records[0])]), registry, games,
        identities)
    assert {"unique prediction identity", "no double-counted player-game", "record count"} <= _failed(out)


def test_n_wrong_league_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    assert "league identity" in _failed(_audit(chosen, registry, games, identities, league_key="999.l.1"))


def test_l_unresolved_player_identity_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    assert "player identity" in _failed(_audit(chosen, registry, games, identities[1:]))
    assert "player identity" in _failed(_audit(chosen, registry, games, identities + [dict(identities[0], id=77)]))


def test_k_game_missing_or_with_other_teams_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    assert "nba game identity" in _failed(_audit(chosen, registry, [], identities))
    moved = [dict(games[0], home_team_id="T8")]
    assert "nba game identity" in _failed(_audit(chosen, registry, moved, identities))


def test_t_recorded_tipoff_must_equal_the_source_tipoff(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    later = copy.deepcopy(games)
    later[0]["source_payload"].update({"gameTimeEst": "1900-01-01T22:00:00Z", "gameTimeUTC": "1900-01-01T03:00:00Z",
        "gameDateTimeUTC": "2026-12-29T03:00:00Z"})
    assert "tipoff timestamp" in _failed(_audit(chosen, registry, later, identities))


def test_t_prediction_after_tipoff_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[0]["prediction_created_at"] = "2026-12-29T00:45:00+00:00"
    out = _audit(with_records(chosen, records), registry, games, identities)
    assert "prediction timestamp" in _failed(out) and out["passed"] is False


def test_u_source_after_cutoff_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[1]["source_import_timestamps"]["player_game_logs"] = "2026-12-28T23:00:00+00:00"
    assert "source timestamps" in _failed(_audit(with_records(chosen, records), registry, games, identities))


def test_cutoff_after_creation_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[1]["evidence_cutoff"] = "2026-12-28T23:00:00+00:00"
    assert "evidence cutoff" in _failed(_audit(with_records(chosen, records), registry, games, identities))


def test_shadow_labelled_genuine_fails_classification(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    shadow = next(r for r in records if r["model_id"] == "B")
    shadow["classification"] = cap.GENUINE_PREGAME
    assert "prediction classification" in _failed(_audit(with_records(chosen, records), registry, games, identities))


def test_unconfirmed_membership_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[0]["team_membership"]["status"] = cap.UNKNOWN_TEAM_MEMBERSHIP
    assert "team membership" in _failed(_audit(with_records(chosen, records), registry, games, identities))


def test_artifact_version_mismatch_fails(tmp_path):
    _, registry, chosen, games, identities = _setup(tmp_path)
    records = copy.deepcopy(chosen.records)
    records[0]["model_artifact_version"] = "waiver-season-blend-phase8@sha256:0000000000000000"
    assert "model artifact identity" in _failed(_audit(with_records(chosen, records), registry, games, identities))


# ---------------------------------------------------------------- R/S. selection

def test_r_incorrect_store_path_is_refused(tmp_path):
    root, registry, *_ = build(tmp_path)
    other = root / "store" / "other.jsonl"
    other.write_bytes((root / "store" / "pregame.jsonl").read_bytes())
    with pytest.raises(sel.StoreSelectionError):
        audit.select_and_audit(STORE_ID, other, root=root, registry=registry, games=[], identities=[],
            league_key=LEAGUE)


@pytest.mark.parametrize("store_id", ["v233-pregame-store-1", "latest", None, ""])
def test_s_legacy_store_or_newest_fallback_is_refused(tmp_path, store_id):
    root, registry, *_ = build(tmp_path)
    with pytest.raises(sel.StoreSelectionError):
        audit.select_and_audit(store_id, root / "store" / "pregame.jsonl", root=root,
            registry={**registry, **{k: v for k, v in sel.REGISTRY.items() if k == "v233-pregame-store-1"}},
            games=[], identities=[], league_key=LEAGUE)


def test_store1_is_never_auditable_even_when_explicitly_registered_entry_exists():
    assert sel.REGISTRY["v233-pregame-store-1"].approved is False
    assert audit.EVALUABLE_STORE_IDS == ("v233-pregame-store-2",)


def test_audit_never_writes(tmp_path):
    root, registry, chosen, games, identities = _setup(tmp_path)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    _audit(chosen, registry, games, identities)
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_identity_helper_is_the_capture_one():
    rec = {"model_id": "A", "model_version": "v", "model_artifact_version": "x", "player_id": "1",
        "nba_game_id": "0022600001", "prediction_created_at": "t", "evidence_cutoff": "c", "input_version": "i"}
    assert _identity(dict(rec))["prediction_id"] == cap.prediction_identity(rec)
