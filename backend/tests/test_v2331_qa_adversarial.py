"""V2.3.3.1 independent QA - adversarial tests (basketball-qa-test-engineer, 2026-12-29).

Written by independent QA, not by the implementer. Every expected value is derived in the test from the
owner prompt (sections 6-15) or from hand arithmetic on the fixture - never by calling the code under test to produce
the answer. Synthetic fixtures only: no provider, no database, no real prediction store is opened.

Tests marked `xfail(strict=True)` with a "QA-DEFECT" reason document a defect found by QA that the implementer has
not fixed; strict means the suite turns red if the behaviour silently changes, so the finding cannot go stale.
"""

import copy
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from test_v2331_evaluation import FIELDS, _a, _games, _logs, _set_predictions, _store
from test_v2331_store_selection import _identity, _reregister, _select, _write_chain, build
from test_v2331_safety import NOW as SUMMARY_NOW, _evaluation, _summary
from test_v233_summary_safety import _inputs, _store as _summary_store

from app.learning import capture as cap
from app.learning import freshness as fr
from app.learning import genuine_evaluation as ge
from app.learning import learning_summary as ls
from app.learning import status_semantics as st
from app.learning import store_selection as sel

UTC = timezone.utc
AT = datetime(2027, 3, 15, 19, 0, 0, tzinfo=UTC)          # an assessment instant unrelated to the real capture
RESULTS_AT = "2026-12-29T07:00:00+00:00"
RESULT_IMPORTED = "2026-12-29T06:30:00+00:00"
STORE2_SHA = "b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b"


def iso(dt):
    return dt.isoformat()


def sources(**over):
    """All four owner-required sync times one hour old, plus a row-change stamp; None removes a key."""
    base = {"league_settings": iso(AT - timedelta(hours=1)), "yahoo_player_status": iso(AT - timedelta(hours=1)),
        "nba_games": iso(AT - timedelta(hours=1)), "player_game_logs": iso(AT - timedelta(hours=1)),
        "player_identity": iso(AT - timedelta(days=90))}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


# =============================================================== Phase A - freshness (owner tests A-D)

def test_qa_a_row_change_time_cannot_substitute_for_a_missing_yahoo_sync_time():
    # the identity row changed 1 minute ago (very "fresh"), but there is no Yahoo player-pool import time at all
    out = fr.assess(sources(yahoo_player_status=None, player_identity=iso(AT - timedelta(minutes=1))), iso(AT))
    assert out["state"] == "SOURCE FRESHNESS UNVERIFIED"
    assert out["missing_required"] == ["yahoo_player_status"]
    assert out["sources"]["player_identity"]["age_hours"] is None


def test_qa_a_fresh_row_change_cannot_rescue_a_stale_yahoo_sync():
    stale_sync = iso(AT - timedelta(hours=30))                    # 30 h > 24 h Yahoo threshold
    out = fr.assess(sources(yahoo_player_status=stale_sync, player_identity=iso(AT)), iso(AT))
    assert out["state"] == "STALE"
    assert out["sources"]["yahoo_player_status"]["age_hours"] == pytest.approx(30.0)


def test_qa_b_row_change_under_an_unregistered_alias_is_not_accepted_as_a_sync_time():
    # a row-change stamp smuggled in under another name must not count as verified freshness
    for alias in ("players_updated_at", "identity_updated_at", "updated_at", "yahoo_sync"):
        out = fr.assess(sources(**{alias: iso(AT - timedelta(minutes=5))}), iso(AT))
        assert out["state"] == "SOURCE FRESHNESS UNVERIFIED", alias
        assert out["sources"][alias]["state"] == "SOURCE FRESHNESS UNVERIFIED"


@pytest.mark.parametrize("value", [None, 1735400000, "", "yesterday", "2027-03-15", "2027-03-15T18:00:00"])
def test_qa_c_required_key_present_but_not_a_timezone_aware_instant_is_unverified(value):
    srcs = sources()
    srcs["yahoo_player_status"] = value                            # key present, value unusable
    out = fr.assess(srcs, iso(AT))
    assert out["state"] == "SOURCE FRESHNESS UNVERIFIED"
    entry = out["sources"]["yahoo_player_status"]
    assert entry["age_hours"] is None and entry["state"] == "SOURCE FRESHNESS UNVERIFIED"


def test_qa_c_empty_or_missing_sources_never_default_to_fresh():
    for srcs in (None, {}, {"player_identity": iso(AT)}):
        out = fr.assess(srcs, iso(AT))
        assert out["state"] == "SOURCE FRESHNESS UNVERIFIED"
        assert sorted(out["missing_required"]) == sorted(
            ["league_settings", "yahoo_player_status", "nba_games", "player_game_logs"])


def test_qa_c_unverified_takes_precedence_over_stale():
    srcs = sources(nba_games=iso(AT - timedelta(days=30)), league_settings=None)   # one stale + one missing
    assert fr.assess(srcs, iso(AT))["state"] == "SOURCE FRESHNESS UNVERIFIED"


@pytest.mark.parametrize("name,age,expected", [
    # Yahoo family: 24 h. Exactly at the boundary is fresh; 1 microsecond past is stale (owner: canonical rule).
    ("yahoo_player_status", timedelta(0), "FRESH"),
    ("yahoo_player_status", timedelta(hours=23, minutes=59, seconds=59, microseconds=999999), "FRESH"),
    ("yahoo_player_status", timedelta(hours=24), "FRESH"),
    ("yahoo_player_status", timedelta(hours=24, microseconds=1), "STALE"),
    ("league_settings", timedelta(hours=24, microseconds=1), "STALE"),
    ("rosters", timedelta(hours=24, microseconds=1), "STALE"),                     # optional source, still judged
    # NBA family: 7 days = 168 h.
    ("nba_games", timedelta(hours=168), "FRESH"),
    ("nba_games", timedelta(hours=168, microseconds=1), "STALE"),
    ("player_game_logs", timedelta(days=6, hours=23), "FRESH"),
    ("player_game_logs", timedelta(days=7, seconds=1), "STALE"),
    ("player_game_logs_all_teams", timedelta(days=7, microseconds=1), "STALE"),
    ("nba_player_season_stats", timedelta(days=7, microseconds=1), "STALE"),
    ("nba_player_season_stats", timedelta(hours=30), "FRESH"),                    # 30 h is fine for NBA (7 d)
])
def test_qa_d_threshold_boundaries(name, age, expected):
    out = fr.assess(sources(**{name: iso(AT - age)}), iso(AT))
    assert out["state"] == expected
    assert out["sources"][name]["age_hours"] == pytest.approx(age.total_seconds() / 3600)


def test_qa_d_offset_notation_does_not_change_the_instant():
    pacific = timezone(timedelta(hours=-8))
    stamp = (AT - timedelta(hours=24)).astimezone(pacific).isoformat()            # same instant, -08:00 notation
    assert fr.assess(sources(yahoo_player_status=stamp), iso(AT))["state"] == "FRESH"
    stamp_z = (AT - timedelta(hours=24, microseconds=1)).isoformat().replace("+00:00", "Z")
    assert fr.assess(sources(yahoo_player_status=stamp_z), iso(AT))["state"] == "STALE"


def test_qa_d_sync_time_one_microsecond_after_the_assessment_is_unverified_not_fresh():
    out = fr.assess(sources(nba_games=iso(AT + timedelta(microseconds=1))), iso(AT))
    assert out["state"] == "SOURCE FRESHNESS UNVERIFIED"


# =============================================================== Phase B - status semantics (owner tests K-O)

IDENTITY = {"yahoo_player_id": "7001", "status": None, "team": "BOS", "player_name": "Qa Synthetic Center",
    "nba_player_id": "2001"}
NBA_PLAYERS = [{"nba_player_id": "2001", "player_name": "Qa Synthetic Center", "team_id": "T1",
    "team_abbreviation": "BOS"}]
ABBR = {"T1": "BOS", "T2": "LAL"}
POOL = iso(AT - timedelta(hours=2))


def observation(payload_extra=None, *, status=..., imported_at=POOL, league_key="478.l.50505"):
    payload = {"player_id": "7001", "editorial_team_abbr": "BOS", **(payload_extra or {})}
    if status is not ...:
        payload["status"] = status
    return {"payload": payload, "imported_at": imported_at, "league_key": league_key}


def status_of(obs, **kw):
    return st.assess_status(obs, identity=kw.pop("identity", IDENTITY), nba_players=kw.pop("nba", NBA_PLAYERS),
        abbreviations=ABBR, assessed_at=kw.pop("at", iso(AT)), rosters_complete=kw.pop("rosters", True))


def test_qa_k_null_status_value_is_not_healthy():
    out = status_of(observation(status=None))          # key present, value null
    assert out["class"] == "MISSING STATUS EVIDENCE"
    assert out["class"] != "VERIFIED NO DESIGNATION" and out["health_claim"] is False


@pytest.mark.parametrize("obs", [None, {"payload": None}, {"payload": "status=None"}, {"imported_at": POOL}])
def test_qa_k_no_usable_observation_is_missing_evidence(obs):
    out = status_of(obs)
    assert out["class"] == "MISSING STATUS EVIDENCE" and out["health_claim"] is False and out["as_of"] is None


def test_qa_k_absent_status_with_incomplete_rosters_or_stale_pool_is_never_verified_no_designation():
    assert status_of(observation(), rosters=False)["class"] == "MISSING STATUS EVIDENCE"
    stale = status_of(observation(imported_at=iso(AT - timedelta(hours=24, microseconds=1))))
    assert stale["class"] == "STALE STATUS EVIDENCE"


@pytest.mark.parametrize("variant", ["absent", "null", "blank", "O", "Q", "XYZ", "stale", "wrong-id", "none"])
def test_qa_k_health_is_never_claimed_for_any_class(variant):
    obs = {"absent": observation(), "null": observation(status=None), "blank": observation(status=""),
        "O": observation(status="O"), "Q": observation(status="Q"), "XYZ": observation(status="XYZ"),
        "stale": observation(imported_at=iso(AT - timedelta(days=3))),
        "wrong-id": observation({"player_id": "7002"}), "none": None}[variant]
    out = status_of(obs)
    assert out["class"] in st.CLASSES and out["health_claim"] is False


def test_qa_o_explicit_out_for_a_different_yahoo_player_is_not_attributed_to_this_player():
    out = status_of(observation({"player_id": "7999"}, status="O"))
    assert out["class"] == "UNVERIFIED IDENTITY"


def test_qa_assessed_at_must_be_timezone_aware():
    with pytest.raises(ValueError):
        status_of(observation(), at="2027-03-15T19:00:00")


def test_qa_wrong_league_observation_is_not_verified_no_designation():
    out = status_of(observation(league_key="999.l.11111"))
    assert out["class"] != "VERIFIED NO DESIGNATION"


# =============================================================== Phase C - store selection (owner tests E-J)

def _store_path(root):
    return root / "store" / "pregame.jsonl"


def test_qa_h_exact_duplicate_line_is_rejected_even_with_a_matching_registry(tmp_path):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(lines + [lines[-1]]))                 # the last record appended twice
    head = json.loads(path.with_name(path.name + ".head.json").read_text())
    head["count"] += 1
    path.with_name(path.name + ".head.json").write_text(json.dumps(head))
    with pytest.raises(sel.StoreSelectionError):
        _select(root, _reregister(registry, path, count=len(lines) + 1))


def test_qa_h_truncated_last_line_is_rejected(tmp_path):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    data = path.read_bytes()
    path.write_bytes(data[:-40])                                     # torn final write
    with pytest.raises(sel.StoreSelectionError):
        _select(root, _reregister(registry, path))


def test_qa_h_reordered_records_are_rejected(tmp_path):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join([lines[1], lines[0]] + lines[2:]))
    with pytest.raises(sel.StoreSelectionError):
        _select(root, _reregister(registry, path))


@pytest.mark.parametrize("damage", ["missing", "not-json", "wrong-count", "wrong-last", "wrong-schema", "symlink"])
def test_qa_h_damaged_head_file_is_rejected(tmp_path, damage):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    head_path = path.with_name(path.name + ".head.json")
    head = json.loads(head_path.read_text())
    if damage == "missing":
        head_path.unlink()
    elif damage == "not-json":
        head_path.write_text("{not json")
    elif damage == "wrong-count":
        head_path.write_text(json.dumps({**head, "count": head["count"] + 1}))
    elif damage == "wrong-last":
        head_path.write_text(json.dumps({**head, "last_sha256": "f" * 64}))
    elif damage == "wrong-schema":
        head_path.write_text(json.dumps({**head, "schema_version": "v233-pregame-capture-1"}))
    else:
        real = head_path.with_name("real-head.json")
        os.rename(head_path, real)
        os.symlink(real, head_path)
    with pytest.raises(sel.StoreSelectionError):
        _select(root, registry)


def test_qa_h_utf8_garbage_is_rejected(tmp_path):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    path.write_bytes(path.read_bytes() + b"\xff\xfe\n")
    with pytest.raises(sel.StoreSelectionError):
        _select(root, _reregister(registry, path))


def test_qa_i_real_registry_never_falls_back_to_store1_or_a_newer_file(tmp_path):
    """A fake repository root: store-2 is absent, store-1 is present with valid bytes, a newer file sits next to
    store-2's registered path. Selecting store-2 must fail naming store-2 only; store-1 can never be selected."""
    root, registry, _ = build(tmp_path)
    good = _store_path(root).read_bytes()
    s1 = tmp_path / "fake" / sel.REGISTRY["v233-pregame-store-1"].relative_path
    s2 = tmp_path / "fake" / sel.REGISTRY["v233-pregame-store-2"].relative_path
    s1.parent.mkdir(parents=True)
    s2.parent.mkdir(parents=True)
    s1.write_bytes(good)
    newer = s2.with_name("pregame-newest.jsonl")
    newer.write_bytes(good)
    os.utime(newer, (2_100_000_000, 2_100_000_000))
    with pytest.raises(sel.StoreSelectionError) as err:
        sel.select_store("v233-pregame-store-2", s2, root=tmp_path / "fake")
    assert "v233-pregame-store-2" in str(err.value)
    assert "store-1" not in str(err.value) and "newest" not in str(err.value)
    with pytest.raises(sel.StoreSelectionError, match="not approved"):
        sel.select_store("v233-pregame-store-1", s1, root=tmp_path / "fake")
    with pytest.raises(sel.StoreSelectionError):                    # store-2 id pointing at the newer file
        sel.select_store("v233-pregame-store-2", newer, root=tmp_path / "fake")
    # a byte copy at store-2's registered path is refused on checksum (it is not the approved store)
    s2.write_bytes(good)
    s2.with_name("pregame.jsonl.head.json").write_bytes(_store_path(root).with_name("pregame.jsonl.head.json")
        .read_bytes())
    with pytest.raises(sel.StoreSelectionError, match="sha256"):
        sel.select_store("v233-pregame-store-2", s2, root=tmp_path / "fake")


@pytest.mark.parametrize("store_id", ["V233-PREGAME-STORE-2", " v233-pregame-store-2", "v233-pregame-store-2/",
    "v233-pregame-store-3", "store-2", "*", 2])
def test_qa_f_near_miss_store_ids_are_refused(tmp_path, store_id):
    root, registry, _ = build(tmp_path)
    with pytest.raises(sel.StoreSelectionError):
        sel.select_store(store_id, _store_path(root), root=root)


def test_qa_f_relative_path_traversal_to_the_registered_file_is_equivalent_but_a_sibling_is_not(tmp_path):
    root, registry, _ = build(tmp_path)
    # ../store/pregame.jsonl normalises to the registered file: allowed (same file, not a fallback)
    chosen = sel.select_store("synthetic-store", root / "store" / ".." / "store" / "pregame.jsonl", root=root,
        registry=registry)
    assert chosen.provenance["path"] == "store/pregame.jsonl"
    with pytest.raises(sel.StoreSelectionError):
        sel.select_store("synthetic-store", root / "store" / "pregame.jsonl.head.json", root=root, registry=registry)


@pytest.mark.parametrize("case", ["artifact-missing", "artifact-symlink", "artifact-swapped", "unknown-model",
    "challenger-genuine", "challenger-wrong-version"])
def test_qa_j_model_artifact_identity_mismatches_are_refused(tmp_path, case):
    root, registry, records = build(tmp_path)
    entry = registry["synthetic-store"]
    path = _store_path(root)
    if case == "artifact-missing":
        (root / "artifacts" / entry.artifacts["B"]).unlink()
        reg = registry
    elif case == "artifact-symlink":
        real = root / "artifacts" / entry.artifacts["A"]
        moved = real.with_name("moved-" + real.name)
        os.rename(real, moved)
        os.symlink(moved, real)
        reg = registry
    elif case == "artifact-swapped":                 # A's records checked against B's (valid) artifact file
        reg = _reregister(registry, path, artifacts={"A": entry.artifacts["B"], "B": entry.artifacts["A"]})
    else:
        changed = copy.deepcopy(records)
        b_index = next(i for i, r in enumerate(changed) if r["model_id"] == "B")
        if case == "unknown-model":
            changed[b_index].update({"model_id": "F", "model_version": "v232-model-F"})
        elif case == "challenger-genuine":
            changed[b_index].update({"classification": cap.GENUINE_PREGAME, "role": "champion"})
        else:
            changed[b_index]["model_version"] = "v232-model-C"
        changed[b_index] = _identity(changed[b_index])
        _write_chain(path, changed)
        reg = _reregister(registry, path)
    with pytest.raises(sel.StoreSelectionError):
        _select(root, reg)


def test_qa_e_selection_twice_gives_identical_provenance_and_leaves_bytes_unchanged(tmp_path):
    root, registry, _ = build(tmp_path)
    path = _store_path(root)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    one, two = _select(root, registry), _select(root, registry)
    assert one.provenance == two.provenance and one.provenance["sha256"] == digest
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert sorted(p.name for p in path.parent.iterdir()) == ["pregame.jsonl", "pregame.jsonl.head.json",
        "pregame.jsonl.lock"] or sorted(p.name for p in path.parent.iterdir()) == ["pregame.jsonl",
        "pregame.jsonl.head.json"]


# =============================================================== Phases D-F - evaluation (owner tests P-X)

def _eval(chosen, games, logs, observed_at=RESULTS_AT, previous=None):
    return ge.evaluate(chosen, games, logs, FIELDS, observed_at=observed_at, result_input_version="qa-results",
        previous=previous)


def _row(out, player_id, model="A"):
    return next(r for r in out["rows"] if r["player_id"] == player_id and r["model_id"] == model)


def test_qa_s_v_dnp_versus_missing_result_depends_on_the_players_own_team_logs(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    team_x = a[0]["team_id"]
    on_x = [r for r in a if r["team_id"] == team_x]
    on_y = [r for r in a if r["team_id"] != team_x]
    assert on_x and len(on_y) >= 2
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0} for r in a})
    # only team Y has a box score; one Y player has no log (DNP); team X has no logs at all (MISSING RESULT)
    played = {r["player_id"]: 26.0 for r in on_y[1:]}
    out = _eval(chosen, _games(chosen), _logs(chosen, played))
    for r in on_x:
        row = _row(out, r["player_id"])
        assert row["bucket"] == ge.EXCLUDED and row["reason"] == "MISSING RESULT" and row["error"] is None
        assert row["participation"] is None              # never inferred as did-not-play
    dnp = _row(out, on_y[0]["player_id"])
    assert dnp["bucket"] == ge.PARTICIPATION and dnp["status"] == "DNP" and dnp["error"] is None
    metrics = out["by_model"]["A"]["metrics"]
    assert metrics["n"] == len(on_y) - 1
    assert metrics["mae"] == pytest.approx(6.0) and metrics["bias"] == pytest.approx(6.0)   # 26 - 20, DNP not 0-20
    assert out["counts"] == {"recorded": len(a), "evaluated": len(on_y) - 1, "participation_only": 1,
        "pending": 0, "excluded": len(on_x)}


def test_qa_t_postponed_game_with_stray_logs_is_never_scored(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    out = _eval(chosen, _games(chosen, status="PPD"), _logs(chosen, {r["player_id"]: 30.0 for r in a}))
    assert out["counts"]["evaluated"] == 0
    assert out["by_model"]["A"]["exclusion_reasons"] == {"POSTPONED": len(a)}
    assert all(r["error"] is None and r["actual_fp"] is None for r in out["rows"])


def test_qa_t_postponed_known_before_tipoff_is_postponed_not_pending(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    out = _eval(chosen, _games(chosen, status="Postponed"), [], observed_at="2026-12-29T00:00:00+00:00")
    assert out["counts"]["pending"] == 0
    assert set(out["by_model"]["A"]["exclusion_reasons"]) == {"POSTPONED"}


def test_qa_u_stat_correction_replaces_never_double_counts_and_same_payload_is_not_a_correction(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    n = len(a)
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0} for r in a})
    first = _eval(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 22.0 for r in a}))
    assert first["by_model"]["A"]["metrics"]["mae"] == pytest.approx(2.0)
    same = _eval(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 22.0 for r in a}),
        previous=first["observations"])
    assert {r["status"] for r in same["rows"]} == {"OBSERVED"}
    assert all(r["previous_actual_fp"] is None for r in same["rows"])
    corrected = {r["player_id"]: 22.0 for r in a}
    corrected[a[0]["player_id"]] = 10.0                               # error -10 after correction
    second = _eval(chosen, _games(chosen), _logs(chosen, corrected), previous=first["observations"])
    row = _row(second, a[0]["player_id"])
    assert row["status"] == "LATE STAT CORRECTION" and row["previous_actual_fp"] == pytest.approx(22.0)
    m = second["by_model"]["A"]["metrics"]
    assert m["n"] == n                                                # replaced, not added
    assert m["mae"] == pytest.approx((10.0 + 2.0 * (n - 1)) / n)
    assert m["bias"] == pytest.approx((-10.0 + 2.0 * (n - 1)) / n)
    assert m["rmse"] == pytest.approx(((100.0 + 4.0 * (n - 1)) / n) ** 0.5)


def test_qa_q_result_imported_exactly_at_tipoff_is_rejected_one_microsecond_later_is_accepted(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    tipoff = datetime.fromisoformat(a[0]["scheduled_tipoff"].replace("Z", "+00:00"))
    players = {r["player_id"]: 30.0 for r in a}
    at = _eval(chosen, _games(chosen), _logs(chosen, players, imported_at=iso(tipoff)))
    assert at["counts"]["evaluated"] == 0
    assert set(at["by_model"]["A"]["exclusion_reasons"]) == {ge.EX_RESULT_BEFORE_TIPOFF}
    later = _eval(chosen, _games(chosen), _logs(chosen, players, imported_at=iso(tipoff + timedelta(microseconds=1))))
    assert later["counts"]["evaluated"] == len(a)


def test_qa_r_duplicate_game_rows_or_wrong_game_date_never_evaluate(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    logs = _logs(chosen, {r["player_id"]: 30.0 for r in a})
    games = _games(chosen)
    dup = _eval(chosen, games + games, logs)
    assert dup["counts"]["evaluated"] == 0 and dup["counts"]["excluded"] == len(a)
    moved = _eval(chosen, [{**games[0], "game_date": "2026-12-30"}], logs)
    assert moved["counts"]["evaluated"] == 0


def test_qa_x_hand_computed_metrics_for_a_known_error_vector(tmp_path):
    chosen = _store(tmp_path, games=2, shadow=False)
    a = _a(chosen)
    k = len(a)
    # errors +6, -2, +0.5, -4.5, then 0 for the rest (hand arithmetic below)
    errors = ([6.0, -2.0, 0.5, -4.5] + [0.0] * k)[:k]
    _set_predictions(chosen, {r["player_id"]: {"A": 18.0} for r in a})
    out = _eval(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 18.0 + e for r, e in zip(a, errors)}))
    m = out["by_model"]["A"]["metrics"]
    assert m["n"] == k
    assert m["mae"] == pytest.approx(13.0 / k)                        # 6 + 2 + 0.5 + 4.5
    assert m["bias"] == pytest.approx(0.0)                             # 6 - 2 + 0.5 - 4.5
    assert m["rmse"] == pytest.approx((60.5 / k) ** 0.5)               # 36 + 4 + 0.25 + 20.25


def _cmp_rows(champ_err, chall_err, keys, *, champ_only=(), chall_only=()):
    rows = []
    for (player, game), ec, eh in zip(keys, champ_err, chall_err):
        rows.append({"model_id": "A", "player_id": player, "game_id": game, "bucket": ge.EVALUATED, "error": ec})
        rows.append({"model_id": "B", "player_id": player, "game_id": game, "bucket": ge.EVALUATED, "error": eh})
    for player, game, e in champ_only:
        rows.append({"model_id": "A", "player_id": player, "game_id": game, "bucket": ge.EVALUATED, "error": e})
    for player, game, e in chall_only:
        rows.append({"model_id": "B", "player_id": player, "game_id": game, "bucket": ge.EVALUATED, "error": e})
    return rows


def _keys(n, players):
    return [(f"P{i % players}", f"00226{i:05d}") for i in range(n)]


def test_qa_w_unequal_samples_cannot_create_a_challenger_advantage():
    keys = _keys(100, 20)
    # identical rows: A |3|, B |4| -> champion better. A also has 20 extra rows with |30| errors that B lacks:
    # A's own-sample MAE = (100*3 + 20*30)/120 = 7.5 > B's own-sample 4.0, which must NOT be reported.
    extra = [(f"P{i}", f"00227{i:05d}", 30.0) for i in range(20)]
    out = ge._compare(_cmp_rows([3.0] * 100, [-4.0] * 100, keys, champ_only=extra), "B")
    assert out["n_identical_rows"] == 100 and out["players"] == 20
    assert out["champion_mae"] == pytest.approx(3.0) and out["challenger_mae"] == pytest.approx(4.0)
    assert out["mae_difference"] == pytest.approx(1.0)
    assert out["verdict"] == ge.KEEP_CHAMPION and out["promotion"] == ge.NO_PROMOTION


def test_qa_w_identical_row_minimum_boundaries():
    better = lambda n, p: ge._compare(_cmp_rows([5.0] * n, [1.0] * n, _keys(n, p)), "B")
    assert better(100, 20)["status"] == ge.AVAILABLE                       # exactly the minimum
    assert better(99, 20)["status"] == ge.INSUFFICIENT_EVIDENCE
    assert better(100, 19)["status"] == ge.INSUFFICIENT_EVIDENCE
    assert better(99, 20)["verdict"] == ge.KEEP_CHAMPION


def test_qa_w_ah_af_better_challenger_is_only_pending_review_never_promoted():
    out = ge._compare(_cmp_rows([6.0] * 200, [1.0] * 200, _keys(200, 40)), "B")
    assert out["status"] == ge.AVAILABLE and out["mae_difference"] == pytest.approx(-5.0)
    assert out["verdict"] == "PROMOTION PENDING DECISION VALIDATION"
    assert out["promotion"] == "NONE - promotion is an explicit owner action"


def test_qa_w_rows_outside_evaluated_bucket_never_enter_the_comparison():
    keys = _keys(100, 20)
    rows = _cmp_rows([2.0] * 100, [2.0] * 100, keys)
    for row in rows[:20]:
        row["bucket"] = ge.PARTICIPATION                                    # 10 A + 10 B rows become DNP
    out = ge._compare(rows, "B")
    assert out["n_identical_rows"] == 90 and out["status"] == ge.INSUFFICIENT_EVIDENCE


def test_qa_af_evaluate_writes_nothing_and_never_promotes(tmp_path):
    chosen = _store(tmp_path)
    a = _a(chosen)
    _set_predictions(chosen, {r["player_id"]: {"A": 10.0, "B": 30.0} for r in a})
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    out = _eval(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 30.0 for r in a}))
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before
    assert out["champion"] == "A" and out["promotion"] == ge.NO_PROMOTION
    assert all(c["promotion"] == ge.NO_PROMOTION for c in out["comparisons"])


# =============================================================== Y / Z - synthetic never genuine

def test_qa_y_synthetic_store_with_evaluated_rows_still_reports_zero_genuine(tmp_path):
    chosen = _store(tmp_path)
    a = _a(chosen)
    out = _eval(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 30.0 for r in a}))
    assert out["counts"]["evaluated"] >= len(a)
    assert out["label"] == "SYNTHETIC TEST"
    assert out["genuine_evaluated"] == 0 and out["genuine_recorded"] == 0 and out["genuine_pending"] == 0
    assert "not genuine evidence" in out["headline"] and "0 GENUINE PREDICTIONS EVALUATED" in out["headline"]


@pytest.mark.parametrize("label", ["HISTORICAL BACKTEST", "SHADOW PREDICTION", "", None, "genuine pregame"])
def test_qa_y_unknown_evidence_labels_are_refused(tmp_path, label):
    chosen = _store(tmp_path)
    forged = sel.SelectedStore(records=chosen.records, provenance=chosen.provenance, evidence_label=label)
    with pytest.raises(sel.StoreSelectionError):
        _eval(forged, _games(chosen), [])


def test_qa_y_genuine_label_with_store1_or_wrong_checksum_provenance_is_refused(tmp_path):
    chosen = _store(tmp_path)
    for prov in ({"store_id": "v233-pregame-store-1", "sha256": sel.REGISTRY["v233-pregame-store-1"].sha256,
            "count": 1795}, {"store_id": "v233-pregame-store-2", "sha256": "0" * 64, "count": 1795},
            {"store_id": "v233-pregame-store-2", "sha256": STORE2_SHA, "count": 1794}):
        forged = sel.SelectedStore(records=chosen.records, provenance=prov, evidence_label="GENUINE PREGAME")
        with pytest.raises(sel.StoreSelectionError):
            _eval(forged, _games(chosen), [])


def test_qa_y_forged_selected_store_with_store2_provenance_is_refused(tmp_path):
    chosen = _store(tmp_path)
    a = _a(chosen)
    forged = sel.SelectedStore(records=chosen.records, provenance={"store_id": "v233-pregame-store-2",
        "sha256": STORE2_SHA, "count": 1795}, evidence_label="GENUINE PREGAME")
    with pytest.raises(sel.StoreSelectionError):
        out = _eval(forged, _games(chosen), _logs(chosen, {r["player_id"]: 30.0 for r in a}))
        # what happens today: synthetic rows become "genuine evaluated" (recorded for the QA report)
        assert out["genuine_evaluated"] == 0


def test_qa_z_summary_from_real_evaluation_shape_is_consistent_and_rejects_store1_or_inflated_counts():
    doc = _summary(_evaluation())
    live = doc["live_predictions"]
    assert (live["genuine_recorded"], live["genuine_evaluated"], live["genuine_pending"]) == (359, 0, 359)
    assert live["shadow_recorded"] == 1436 and live["evaluated_text"] == "0 GENUINE PREDICTIONS EVALUATED"
    assert doc["compact"]["predictions_evaluated"]["label"] == "HISTORICAL BACKTEST"
    with pytest.raises(ValueError):
        _summary(_evaluation(store_id="v233-pregame-store-1",
            store_sha256=sel.REGISTRY["v233-pregame-store-1"].sha256))
    with pytest.raises(ValueError):                                   # evaluated claimed without counts adding up
        _summary(_evaluation(evaluated=359, pending=359))
    with pytest.raises(ValueError):
        _summary(_evaluation(evaluated=True, pending=359))           # bool is not a count


def test_qa_y_synthetic_summary_cannot_carry_a_genuine_evaluation_block():
    """A synthetic (demonstration) summary must never present GENUINE PREGAME evaluation counts."""
    try:
        doc = ls.build_learning_summary(_inputs(), _summary_store(genuine=359, shadow=1436),
            created_at="2026-12-29T03:00:00+00:00", sources={}, synthetic=True, now=SUMMARY_NOW,
            evaluation=_evaluation())
    except ValueError:
        return                                                         # refused: acceptable
    live = doc["live_predictions"]
    assert live.get("label") != "GENUINE PREGAME" or "evaluation" not in live, \
        "synthetic summary accepted with a GENUINE PREGAME evaluation block"
