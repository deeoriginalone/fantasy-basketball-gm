"""V2.3.3.2 Phase K - MODEL PERFORMANCE evaluation sections (owner section 16; adversarial cases AA, AB, AC, AD).

The summary gains an optional `evaluation_detail` block with three separately labelled sections: HISTORICAL BACKTEST,
GENUINE PREGAME EVALUATION and SHADOW MODEL COMPARISON. Older summaries (no block) still validate unchanged.
"""

import copy

import pytest

from test_v2331_safety import NOW, _evaluation, _summary

from app.learning import learning_summary as ls


def _detail(**over):
    doc = {
        "evaluation_version": "v2332-genuine-evaluation-1",
        "historical_backtest": {"label": ls.BACKTEST, "champion_mae": 7.4432,
            "note": "Model A replay W4-W8 - historical backtest, not genuine pregame accuracy"},
        "genuine": {"label": ls.GENUINE, "recorded": 359, "evaluated": 0, "pending": 359, "excluded": 0,
            "participation_only": 0, "mae": None, "bias": None, "last_evaluated_game_date": None,
            "source_freshness": {"state": "FRESH", "as_of": "2026-12-28T11:35:12+00:00",
                "assessed_at": "2026-12-29T02:39:00+00:00", "expires_at": "2026-12-29T11:35:12+00:00",
                "outcome_data_predates_tipoffs": True,
                "label": "SYNC FRESHNESS - outcome data predates all store-2 tipoffs"},
            "champion_status": "KEEP CHAMPION - PROMOTION NOT JUSTIFIED"},
        "shadow": {"label": ls.SHADOW, "recorded": 1436, "evaluated": 0, "pending": 1436, "excluded": 0,
            "participation_only": 0, "comparison_status": "INSUFFICIENT EVIDENCE",
            "promotion": ls.NO_PROMOTION},
    }
    for key, value in over.items():
        section, _, field = key.partition("__")
        if field:
            doc[section][field] = value
        else:
            doc[section] = value
    return doc


def test_ac_pending_outcomes_display_359_recorded_0_evaluated_359_pending():
    doc = _summary(_evaluation(), evaluation_detail=_detail())
    block = doc["evaluation_detail"]
    assert (block["genuine"]["recorded"], block["genuine"]["evaluated"], block["genuine"]["pending"]) == (359, 0, 359)
    assert block["genuine"]["mae"] is None and block["genuine"]["bias"] is None
    assert block["historical_backtest"]["label"] == ls.BACKTEST
    assert block["shadow"]["label"] == ls.SHADOW
    ls.validate(doc, now=NOW)


def test_old_summary_without_the_block_still_validates():
    doc = _summary(_evaluation())
    assert "evaluation_detail" not in doc
    ls.validate(doc, now=NOW)


@pytest.mark.parametrize("over", [
    {"genuine__mae": 7.1},                                   # accuracy for unevaluated predictions
    {"genuine__bias": 0.4},
    {"genuine__last_evaluated_game_date": "2026-12-28"},
    {"genuine__pending": 358},                               # disagrees with the live counts
    {"genuine__recorded": 360},
    {"genuine__label": ls.BACKTEST},                          # historical shown as genuine
    {"historical_backtest__label": ls.GENUINE},
    {"shadow__label": ls.GENUINE},
    {"shadow__recorded": 1435},                              # disagrees with shadow_recorded
    {"shadow__evaluated": 2, "shadow__pending": 1436},          # shadow counts do not add up
    {"genuine__champion_status": "PROMOTED B"},
    {"shadow__promotion": "B PROMOTED"},
    {"evaluation_version": ""},
    {"genuine__source_freshness": {"state": 3}},
    {"historical_backtest__champion_mae": float("nan")},
])
def test_ad_aa_inconsistent_or_promoting_detail_is_rejected(over):
    with pytest.raises(ValueError):
        _summary(_evaluation(), evaluation_detail=_detail(**over))


def test_ab_synthetic_summary_cannot_carry_an_evaluation_detail():
    with pytest.raises(ValueError):
        _summary(None, synthetic=True, evaluation_detail=_detail())


def test_detail_requires_the_genuine_evaluation_block():
    with pytest.raises(ValueError):
        _summary(None, evaluation_detail=_detail())


def test_evaluated_detail_requires_mae_bias_and_last_date():
    ev = _evaluation(evaluated=100, pending=259)
    good = _detail(genuine__evaluated=100, genuine__pending=259, genuine__mae=7.0, genuine__bias=0.2,
        genuine__last_evaluated_game_date="2026-12-29")
    ls.validate(_summary(ev, evaluation_detail=good), now=NOW)
    with pytest.raises(ValueError):
        _summary(ev, evaluation_detail=_detail(genuine__evaluated=100, genuine__pending=259))


def test_tampered_published_detail_fails_the_checksum():
    doc = copy.deepcopy(_summary(_evaluation(), evaluation_detail=_detail()))
    doc["evaluation_detail"]["genuine"]["mae"] = 1.0
    with pytest.raises(ValueError):
        ls.validate(doc, now=NOW)
