"""V2.3.3.1 Fix Round 1 (Guardian M1, L1) - the compact PREDICTIONS EVALUATED text uses the evaluation block's own
counts, and validate() rejects a compact text that disagrees with them.

Expected strings are written out by hand from the Guardian reproduction; synthetic inputs only.
"""

import copy
import inspect

import pytest

from test_v233_summary_safety import _store
from test_v2331_safety import CREATED, NOW, _evaluation, _summary

from app.learning import learning_summary as ls

# Guardian reproduction: recorded 359 = 100 evaluated + 200 pending + 20 excluded + 39 participation only.
REPRO = dict(evaluated=100, pending=200, excluded=20, participation=39)


def _text(doc):
    return doc["compact"]["predictions_evaluated"]["text"]


def test_m1_compact_pending_is_the_evaluation_pending_not_recorded_minus_evaluated():
    doc = _summary(_evaluation(**REPRO))
    live = doc["live_predictions"]
    assert live["genuine_pending"] == 200
    assert _text(doc).endswith("genuine pregame: 100 evaluated, 200 pending, 20 excluded, 39 participation only")
    assert "259 pending" not in _text(doc)
    ls.validate(doc, now=NOW)


def test_m1_zero_case_text_is_unchanged_from_the_published_wording():
    # The published learning-summary-1 text (0 evaluated / 359 pending, nothing excluded) must not change.
    doc = _summary(_evaluation())
    assert _text(doc).endswith("genuine pregame: 0 evaluated, 359 pending")


@pytest.mark.parametrize("fragment", [
    "genuine pregame: 100 evaluated, 259 pending",                                  # the pre-fix arithmetic
    "genuine pregame: 100 evaluated, 200 pending",                                  # silently drops exclusions
    "genuine pregame: 101 evaluated, 200 pending, 20 excluded, 39 participation only",
    "genuine pregame: 100 evaluated, 200 pending, 20 excluded, 39 participation only (extra)",
])
def test_m1_validate_rejects_a_compact_text_inconsistent_with_the_genuine_counts(fragment):
    doc = _summary(_evaluation(**REPRO))
    tampered = copy.deepcopy(doc)
    item = tampered["compact"]["predictions_evaluated"]
    item["text"] = item["text"].split("genuine pregame:")[0] + fragment
    tampered["sha256"] = ls.checksum(tampered)
    with pytest.raises(ValueError):
        ls.validate(tampered, now=NOW)


def test_m1_without_replay_results_the_compact_text_still_carries_the_genuine_counts():
    inputs_without_replay = {}
    doc = ls.build_learning_summary(inputs_without_replay, _store(genuine=359, shadow=1436),
        created_at=CREATED, sources={}, evaluation=_evaluation(**REPRO), now=NOW)
    assert _text(doc).endswith("genuine pregame: 100 evaluated, 200 pending, 20 excluded, 39 participation only")


def test_l1_evaluated_count_is_a_count_not_a_slice_of_store_rows():
    source = inspect.getsource(ls.build_learning_summary)
    assert "genuine[:" not in source
