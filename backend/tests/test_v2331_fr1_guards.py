"""V2.3.3.1 Fix Round 1 - implementer-side guard tests for QA-L1, QA-L2 and QA-L3 (complementing QA's pinned
adversarial tests in test_v2331_qa_adversarial.py). All inputs are SYNTHETIC TEST fixtures."""

import copy

import pytest

from test_v2331_evaluation import _store
from test_v2331_qa_adversarial import observation, status_of
from test_v2331_safety import NOW, _evaluation, _summary
from test_v233_summary_safety import _inputs, _store as _summary_store

from app.learning import genuine_evaluation as ge
from app.learning import learning_summary as ls
from app.learning import store_selection as sel

ENTRY_ID = "fr1-synthetic-genuine"


def _register(monkeypatch, chosen):
    entry = sel.ApprovedStore(store_id=ENTRY_ID, relative_path="synthetic/pregame.jsonl", sha256="f" * 64,
        count=len(chosen.records), head_last_sha256=chosen.provenance["head_last_sha256"], schema_version="synthetic",
        artifacts_dir="synthetic", artifacts={}, evidence_label=sel.GENUINE_PREGAME, approved=True, note="test only")
    monkeypatch.setitem(sel.REGISTRY, ENTRY_ID, entry)
    return {"store_id": ENTRY_ID, "sha256": entry.sha256, "count": entry.count}


# ---------------------------------------------------------------- QA-L3: provenance is not trusted on its own

def test_l3_positive_control_untampered_records_matching_the_registry_pass(tmp_path, monkeypatch):
    chosen = _store(tmp_path)
    prov = _register(monkeypatch, chosen)
    assert ge._guard_label(sel.SelectedStore(records=chosen.records, provenance=prov,
        evidence_label=sel.GENUINE_PREGAME)) == sel.GENUINE_PREGAME


@pytest.mark.parametrize("tamper", ["edit", "reorder", "drop_and_duplicate", "not_a_list"])
def test_l3_records_with_the_registered_count_but_altered_content_are_refused(tmp_path, monkeypatch, tamper):
    chosen = _store(tmp_path)
    prov = _register(monkeypatch, chosen)
    records = copy.deepcopy(chosen.records)
    assert len(records) >= 2
    if tamper == "edit":
        key = next(k for k in records[0] if k not in ("sequence", "prev_record_sha256"))
        records[0][key] = "tampered"
    elif tamper == "reorder":
        records[0], records[1] = records[1], records[0]
    elif tamper == "drop_and_duplicate":
        records[-1] = copy.deepcopy(records[-2])
    else:
        records = tuple(records)
    with pytest.raises(sel.StoreSelectionError):
        ge._guard_label(sel.SelectedStore(records=records, provenance=prov, evidence_label=sel.GENUINE_PREGAME))


def test_l3_synthetic_label_path_is_unchanged(tmp_path):
    chosen = _store(tmp_path)
    assert ge._guard_label(chosen) == sel.SYNTHETIC_TEST


# ---------------------------------------------------------------- QA-L1: league identity of a status observation

def test_l1_matching_league_and_absent_league_key_are_still_evidence():
    assert status_of(observation(league_key="478.l.50505"))["class"] == "VERIFIED NO DESIGNATION"
    assert status_of(observation(league_key=None))["class"] == "VERIFIED NO DESIGNATION"     # extract rows


def test_l1_foreign_league_observation_is_missing_evidence_with_a_reason():
    out = status_of(observation(league_key="999.l.11111"))
    assert out["class"] == "MISSING STATUS EVIDENCE" and out["as_of"] is None and out["health_claim"] is False
    assert "999.l.11111" in out["reason"]


# ---------------------------------------------------------------- QA-L2: synthetic summaries never carry genuine

def test_l2_build_refuses_synthetic_with_an_evaluation_block():
    with pytest.raises(ValueError):
        _summary(_evaluation(), synthetic=True)


def test_l2_synthetic_summary_live_label_is_synthetic_and_validates():
    doc = ls.build_learning_summary(_inputs(), _summary_store(genuine=3, shadow=12), created_at="2026-12-28T23:00:00"
        "+00:00", sources={}, synthetic=True, now=NOW)
    assert doc["live_predictions"]["label"] == ls.SYNTHETIC
    ls.validate(doc, now=NOW)


@pytest.mark.parametrize("mutate", ["add_evaluation", "genuine_label"])
def test_l2_validate_rejects_a_tampered_synthetic_document(mutate):
    doc = copy.deepcopy(_summary(_evaluation()))           # a valid genuine (non-synthetic) summary
    ls.validate(doc, now=NOW)
    doc["synthetic"] = True
    doc["compact"] = {k: {**v, "label": ls.SYNTHETIC} for k, v in doc["compact"].items()}
    if mutate == "genuine_label":
        doc["live_predictions"].pop("evaluation")
        doc["live_predictions"]["label"] = ls.GENUINE
    doc["sha256"] = ls.checksum(doc)
    with pytest.raises(ValueError, match="synthetic summary"):
        ls.validate(doc, now=NOW)
