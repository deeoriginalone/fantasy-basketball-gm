"""V2.3.3 Phase H/I/O - decision history, decision learning, IL holdover (tests T, U, V, W, X, Y, Z)."""

import copy
from datetime import date

import pytest

from app.learning import decision_history as dh
from app.learning import decisions as dec

P = dec.RosterPlayer
D1, D2 = date(2026, 12, 1), date(2026, 12, 2)
AT = "2026-12-01T18:00:00+00:00"
CUTOFF = "2026-12-01T17:30:00+00:00"
ROSTER = [{"player_id": "a", "slot": "PG", "positions": ["PG", "Util"], "status": None},
    {"player_id": "b", "slot": "C", "positions": ["C", "Util"], "status": None},
    {"player_id": "g", "slot": "IL", "positions": ["PG", "Util"], "status": None}]  # IL holdover, now healthy


def _rec(kind, payload=None, *, decision_id="dec-1", source=None, recorded_at=AT, reference=None, roster=ROSTER):
    return dh.decision_record(kind, decision_id=decision_id, team_key="478.l.50505.t.9", fantasy_date="2026-12-01",
        recorded_at=recorded_at, evidence_cutoff=CUTOFF, model_version="waiver-season-blend-phase8",
        roster_state=roster, payload=payload or {"add": "h", "drop": "b"}, source=source or dh.SOURCE_OF[kind],
        source_reference=reference, context={"window": "this_week"})


# ---------------------------------------------------------------- T identity

def test_t_recommendation_identity_is_stable_and_records_are_immutable(tmp_path):
    a = _rec(dh.MODEL_TRANSACTION)
    b = _rec(dh.MODEL_TRANSACTION)
    assert a["record_id"] == b["record_id"] and len(a["record_id"]) == 32
    other = dh.decision_record(dh.MODEL_TRANSACTION, decision_id="dec-1", team_key="478.l.50505.t.9",
        fantasy_date="2026-12-01", recorded_at=AT, evidence_cutoff="2026-12-01T17:00:00+00:00",
        model_version="waiver-season-blend-phase8", roster_state=ROSTER, payload={"add": "h", "drop": "b"},
        source="model", source_reference=None, context={})
    assert other["record_id"] != a["record_id"]
    assert a["recorded_pacific_date"] == "2026-12-01" and a["recorded_at"].endswith("+00:00")
    ledger = dh.DecisionLedger(tmp_path / "decisions.jsonl")
    ledger.append_many([a])
    with pytest.raises(dh.DecisionError):
        ledger.append_many([b])  # duplicate event
    tampered = copy.deepcopy(a)
    tampered["payload"]["add"] = "z"
    with pytest.raises(dh.DecisionError):
        ledger.append_many([tampered])  # record_id no longer matches its content
    assert [r["record_id"] for r in ledger.records()] == [a["record_id"]]


def test_t_naive_timestamps_and_unknown_kinds_are_rejected():
    with pytest.raises(dh.DecisionError):
        _rec(dh.MODEL_TRANSACTION, recorded_at="2026-12-01T18:00:00")
    with pytest.raises(dh.DecisionError):
        _rec("SOMETHING ELSE", source="model")


# ---------------------------------------------------------------- U owner action vs recommendation

def test_u_owner_action_is_never_inferred_from_a_recommendation_or_a_roster_change():
    later_roster = [r for r in ROSTER if r["player_id"] != "b"] + [{"player_id": "h", "slot": "BN",
        "positions": ["C"], "status": None}]
    records = [_rec(dh.MODEL_TRANSACTION), _rec(dh.MODEL_LINEUP, {"starters": ["a", "b"]}, roster=later_roster)]
    state = dh.decision_state(records, "dec-1")
    assert state["model_recommended"] == dh.RECORDED
    assert state["owner_executed"] == dh.NOT_RECORDED and state["followed"] == dh.UNKNOWN
    owner = _rec(dh.OWNER_TRANSACTION, {"add": "h", "drop": "a"})
    state = dh.decision_state(records + [owner], "dec-1")
    assert state["owner_executed"] == dh.RECORDED and state["followed"] == "NO"
    same = _rec(dh.OWNER_TRANSACTION)
    assert dh.decision_state(records + [same], "dec-1")["followed"] == "YES"


# ---------------------------------------------------------------- V Yahoo confirmation

def test_v_yahoo_confirmation_is_a_separate_state_with_its_own_source():
    owner = _rec(dh.OWNER_TRANSACTION)
    state = dh.decision_state([_rec(dh.MODEL_TRANSACTION), owner], "dec-1")
    assert state["yahoo_confirmed"] == dh.NOT_CONFIRMED
    with pytest.raises(dh.DecisionError):
        _rec(dh.YAHOO_TRANSACTION, source="owner", reference="478.l.50505.tr.1")
    with pytest.raises(dh.DecisionError):
        _rec(dh.YAHOO_TRANSACTION, reference=None)  # Yahoo-confirmed needs the Yahoo transaction reference
    yahoo = _rec(dh.YAHOO_TRANSACTION, reference="478.l.50505.tr.1")
    assert dh.decision_state([owner, yahoo], "dec-1")["yahoo_confirmed"] == dh.CONFIRMED
    for kinds in (dh.LINEUP_KINDS, dh.TRANSACTION_KINDS):
        assert len(kinds) == 4 and len({dh.SOURCE_OF[k] for k in kinds}) == 4


# ---------------------------------------------------------------- W hold-roster counterfactual

def _hold_vs_swap(drop_value=5.0, protected=frozenset()):
    roster = [P("a", "A", ("PG", "Util"), "PG", "T1"), P("b", "B", ("C", "Util"), "C", "T2")]
    values = {D1: {"a": 30.0, "b": drop_value, "h": 15.0}, D2: {"a": 30.0, "b": drop_value, "h": 15.0}}
    playing = {D1: {"a", "b", "h"}, D2: {"a", "h"}}
    actual = {D1: {"a": 25.0, "b": 40.0, "h": 10.0}, D2: {"a": 25.0, "h": 12.0}}
    return dh.hold_vs_swap(["PG", "C", "UTIL"], roster, P("h", "H", ("C", "Util"), None, "T3"), "b", [D1, D2],
        values, playing, actual, model_values={"a": 30.0, "b": drop_value, "h": 15.0},
        rest_games={"a": 40, "b": 40, "h": 40}, replacement=("r", "R", 18.0), protected=protected)


def test_w_hold_is_always_the_comparison_baseline():
    out = _hold_vs_swap()
    # hold: day1 a30+b5, day2 a30 = 65 ; swap: day1 a30+h15, day2 a30+h15 = 90 (independent arithmetic)
    assert out["hold"]["expected"] == pytest.approx(65.0) and out["swap"]["expected"] == pytest.approx(90.0)
    assert out["net_expected_gain"] == pytest.approx(25.0) and out["label"] == dec.COUNTERFACTUAL_LABEL
    assert out["hold"]["realized"] == pytest.approx(90.0) and out["swap"]["realized"] == pytest.approx(72.0)
    assert out["verdict"] == "SWAP PREFERRED BY MODEL (COUNTERFACTUAL)"


# ---------------------------------------------------------------- X missing / later evidence

def test_x_missing_or_later_historical_evidence_is_not_verifiable():
    rec = _rec(dh.MODEL_TRANSACTION)
    assert dh.evaluate_transaction_decision(rec, None)["status"] == dh.NOT_VERIFIABLE
    today = {"roster_as_of": "2026-12-28T11:35:41+00:00", "pool_as_of": "2026-12-28T11:35:41+00:00"}
    out = dh.evaluate_transaction_decision(rec, today)
    assert out["status"] == dh.NOT_VERIFIABLE and "later" in out["reason"]
    hist = {"roster_as_of": "2026-12-01T17:00:00+00:00", "pool_as_of": "2026-12-01T17:00:00+00:00"}
    out = dh.evaluate_transaction_decision(rec, hist)
    assert out["status"] == dh.NOT_VERIFIABLE and "confirm" in out["reason"].lower()  # not executed -> never success
    lineup = _rec(dh.MODEL_LINEUP, {"starters": ["a", "b"]})
    assert dh.evaluate_lineup_decision(lineup, None)["status"] == dh.NOT_VERIFIABLE
    assert dh.evaluate_lineup_decision(lineup, {"roster_as_of": "2026-12-28T11:35:41+00:00"})["status"] == \
        dh.NOT_VERIFIABLE


def test_x_complete_historical_evidence_evaluates_without_calling_a_hypothetical_a_success():
    rec = _rec(dh.MODEL_TRANSACTION)
    hist = {"roster_as_of": "2026-12-01T17:00:00+00:00", "pool_as_of": "2026-12-01T17:00:00+00:00",
        "yahoo_confirmed": True, "points_with_move": 72.0, "points_hold_counterfactual": 90.0}
    out = dh.evaluate_transaction_decision(rec, hist)
    assert out["status"] == dh.EVALUATED and out["realized_gain_vs_hold"] == pytest.approx(-18.0)
    assert out["outcome"] == "POOR OUTCOME" and "wrong" not in out["outcome"].lower()


# ---------------------------------------------------------------- Y IL holdover

def test_y_il_holdover_is_preserved_never_activated_and_needs_a_yahoo_check():
    rec = _rec(dh.MODEL_LINEUP, {"starters": ["a", "b"]})
    assert [r for r in rec["roster_state"] if r["player_id"] == "g"][0]["slot"] == "IL"
    review = dh.il_holdover_review(ROSTER, as_of=AT)
    [g] = review
    assert g["roster_state"] == "IL SLOT (PRESERVED)" and g["transaction_eligibility"] == dh.YAHOO_CHECK_REQUIRED
    assert g["activation"] == "NOT ACTIVATED - OWNER DECISION"
    assert g["lineup_analysis"].startswith("NOT A STARTER")
    for effect in ("available_roster_capacity", "future_lineup_opportunities", "add_drop_restrictions",
            "activation_timing", "long_term_roster_value"):
        assert effect in g["effects"]
    roster = [P("g", "G", ("PG", "Util"), "IL", "T1", injury_slot=True), P("a", "A", ("PG", "Util"), "BN", "T2")]
    assert dec.lineup_day(["PG", "UTIL"], roster, {"g": 100.0, "a": 1.0}, {"g", "a"}, {"g": 90.0})["starters"] == ["a"]


# ---------------------------------------------------------------- Z permanent drop

def test_z_permanent_drop_gate_blocks_and_protected_players_are_never_dropped():
    out = _hold_vs_swap(drop_value=20.0)
    # drop 20 vs replacement 18: excess 2.0 x (40 - 1 window game) = 78 > window gain -> blocked by the existing gate
    assert out["permanent_drop"]["permanent_cost"] == 78.0 and out["blocked"] is True
    assert out["verdict"] == "HOLD (PERMANENT-DROP GATE)"
    with pytest.raises(dh.DecisionError):
        _hold_vs_swap(protected=frozenset({"b"}))
