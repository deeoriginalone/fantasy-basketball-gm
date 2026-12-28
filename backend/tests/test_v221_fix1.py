"""V2.2.1 fix round 1 (Guardian review-r1 conditions 1-10, QA 14 D1-D3).

FIX1-01  log_average is bit-exact (==) with statistics.mean on every input (ints, mixed, negatives, signed zero, large n).
FIX1-02  payload-level golden parity: transactions / board JSON with the old statistics.mean vs the new average.
FIX1-03  FBGM_WAIVER_CONTEXT_CACHE off switch (default on; 0 / false / off disable it).
FIX1-04  the bypass counter is incremented under the cache lock (CACHE.bypass()).
FIX1-05  rows blocked by a verified exhausted weekly limit say BLOCKED — WEEKLY ACQUISITION LIMIT REACHED; headline grammar.
FIX1-06  banned user-facing wording in lineup / waiver string literals (whole word, case-insensitive).
FIX1-07  owner_rule_add_limit = min(R, weekly adds remaining) when the owner rule applies (alternatives note input).
FIX1-08  the owner-observed explanation appears only in owner_observed_rule, once, and only when the rule applies.
FIX1-10  nits: one typing import in production.py; CACHE.bypass increments under the lock.
"""

import ast
import asyncio
import inspect
import math
import random
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.features.waivers import context_cache, production
from app.features.waivers import service as waiver_service
from app.features.waivers.production import log_average, numeric_stats
from app.features.waivers.service import analyze_transactions, build_board, load_context
from test_v221_il_rules import OWNER_RULE_TEXT, acq, capacity_for, owner_ctx
from test_waivers import SessionFactory, engine, persisted  # noqa: F401  (shared fixture world)

APP = Path(__file__).resolve().parents[1] / "app"
LIMIT_LABEL = "BLOCKED — WEEKLY ACQUISITION LIMIT REACHED"
USER_BANNED = [r"\ballowed\b", r"\blegal\b", r"\byahoo permits\b", r"\bsafe until\b", r"\bwill play\b",
    r"\bverified il holdover\b"]


def _log(**stats):
    return SimpleNamespace(stats_payload=stats)


def _old_average(logs):
    """The e886b63 implementation (statistics.mean), the golden reference."""
    if not logs:
        return {}
    fields = set.intersection(*(set(numeric_stats(row.stats_payload)) for row in logs))
    return {field: statistics.mean(float(row.stats_payload[field]) for row in logs) for field in fields}


def _same(a, b):
    """Bit-identical floats (==, plus the sign of zero, which JSON serialises differently)."""
    return a == b and math.copysign(1.0, a) == math.copysign(1.0, b)


# --- FIX1-01 -------------------------------------------------------------------------------------------------------

def _cases():
    rng = random.Random(20260509)
    cases = [
        [0.1, 0.2, 0.3], [0.1] * 10, [1e16, 1.0, -1e16], [1e308, 1e308, -1e308], [-0.0], [0.0, -0.0], [-0.0, -0.0],
        [5e-324, 5e-324, 5e-324], [2.0 ** 53, 1.0, 1.0], [2.0 ** 60, 3.0, -7.0], [-(2.0 ** 53), -1.0],
        [1 / 3] * 3, [31.5, 28.0, 33.25], [v / 7 for v in range(1, 83)],
    ]
    for _ in range(600):
        n = rng.choice([1, 2, 3, 5, 10, 40, 82, 500, 3000])
        kind = rng.choice(["int", "mixed", "float", "neg", "big", "tiny", "pct"])
        if kind == "int":
            values = [float(rng.randint(0, 60)) for _ in range(n)]
        elif kind == "mixed":
            values = [float(rng.randint(-5, 60)) if rng.random() < 0.5 else rng.uniform(-10, 60) for _ in range(n)]
        elif kind == "float":
            values = [rng.uniform(0, 60) for _ in range(n)]
        elif kind == "neg":
            values = [rng.uniform(-1e6, 1e6) for _ in range(n)]
        elif kind == "big":
            values = [rng.choice([-1, 1]) * rng.uniform(0, 1) * 10.0 ** rng.randint(0, 300) for _ in range(n)]
        elif kind == "tiny":
            values = [rng.uniform(-1, 1) * 10.0 ** -rng.randint(0, 300) for _ in range(n)]
        else:
            values = [round(rng.uniform(0, 1), 3) for _ in range(n)]
        cases.append(values)
    return cases


def test_fix1_01_log_average_is_bit_exact_with_statistics_mean():
    """FIX1-01 (Guardian 1): == statistics.mean on random ints, mixed, floats, negatives, huge/tiny and large n."""
    for values in _cases():
        logs = [_log(PTS=value) for value in values]
        got, expected = log_average(logs)["PTS"], statistics.mean(values)
        assert _same(got, expected), (values[:5], len(values), got, expected)
    # Same keys and None / missing / non-numeric behaviour as the reference.
    for logs in ([], [_log(PTS=20, BAD=None), _log(PTS=12, BAD="x")], [_log(PTS=1, MIN="31.5"), _log(PTS=2, MIN="28")],
            [_log(PTS=1, REB=2), _log(PTS=3)]):
        got, expected = log_average(logs), _old_average(logs)
        assert set(got) == set(expected)
        assert all(_same(got[key], expected[key]) for key in expected)


# --- FIX1-02 -------------------------------------------------------------------------------------------------------

def _payloads(f, monkeypatch, average, now):
    monkeypatch.setattr(production, "log_average", average)
    monkeypatch.setattr(waiver_service, "log_average", average)
    context_cache.CACHE.clear()

    async def run():
        async with SessionFactory() as session:
            ctx = await load_context(session, f.league, f.team1, "this_week", now=now)
            tx = analyze_transactions(ctx).model_dump(mode="json")
            ctx = await load_context(session, f.league, f.team1, "this_week", now=now)
            board = build_board(ctx, f.league, f.team1, "this_week", None).model_dump(mode="json")
        return tx, board
    try:
        tx, board = asyncio.run(run())
    finally:
        asyncio.run(engine.dispose())
    context_cache.CACHE.clear()
    for data in (tx, board):
        data.pop("generated_at", None)
    return tx, board


def test_fix1_02_payload_golden_parity_old_mean_vs_new_average(persisted, monkeypatch):  # noqa: F811
    """FIX1-02 (Guardian 1): the transactions and board JSON are identical with statistics.mean and the new average."""
    new = log_average
    now = datetime.now(timezone.utc)
    old_tx, old_board = _payloads(persisted, monkeypatch, _old_average, now)
    new_tx, new_board = _payloads(persisted, monkeypatch, new, now)
    assert old_tx == new_tx
    assert old_board == new_board

    def one_ulp_off(logs):
        return {key: math.nextafter(value, math.inf) for key, value in _old_average(logs).items()}
    off_tx, off_board = _payloads(persisted, monkeypatch, one_ulp_off, now)
    # The comparison is sensitive: a single-ulp change in every average changes the serialised payload.
    assert (off_tx, off_board) != (old_tx, old_board)


# --- FIX1-03 / FIX1-04 ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [(None, True), ("", True), ("1", True), ("true", True), ("on", True),
    ("0", False), ("false", False), ("off", False), ("OFF", False), (" False ", False)])
def test_fix1_03_env_flag_parsing(monkeypatch, value, expected):
    """FIX1-03 (Guardian 2): FBGM_WAIVER_CONTEXT_CACHE defaults to enabled; 0 / false / off disable it."""
    if value is None:
        monkeypatch.delenv("FBGM_WAIVER_CONTEXT_CACHE", raising=False)
    else:
        monkeypatch.setenv("FBGM_WAIVER_CONTEXT_CACHE", value)
    assert context_cache.enabled() is expected


def _load(f):
    async def run():
        async with SessionFactory() as session:
            return await load_context(session, f.league, f.team1, "this_week")
    try:
        return asyncio.run(run())
    finally:
        asyncio.run(engine.dispose())


def test_fix1_03_cache_disabled_never_stores_or_hits(persisted, monkeypatch):  # noqa: F811
    """FIX1-03: off -> every read builds (no store, no hit, no fingerprint query); on -> the second read is a hit."""
    f = persisted
    monkeypatch.setenv("FBGM_WAIVER_CONTEXT_CACHE", "off")
    context_cache.CACHE.clear()
    calls = []
    original = context_cache.fingerprint

    async def counting(session):
        calls.append(1)
        return await original(session)
    monkeypatch.setattr(context_cache, "fingerprint", counting)
    _load(f)
    _load(f)
    assert context_cache.CACHE.stats["hits"] == 0 and context_cache.CACHE.stats["stores"] == 0
    assert len(context_cache.CACHE) == 0 and not calls
    monkeypatch.setenv("FBGM_WAIVER_CONTEXT_CACHE", "1")
    _load(f)
    _load(f)
    assert context_cache.CACHE.stats["stores"] == 1 and context_cache.CACHE.stats["hits"] == 1
    context_cache.CACHE.clear()


def test_fix1_04_bypass_counter_is_incremented_under_the_lock():
    """FIX1-04 (nit): CACHE.bypass() increments under the lock; load_context never mutates stats directly."""
    cache = context_cache.ContextCache()

    class Spy:
        held = 0

        def __enter__(self):
            Spy.held += 1

        def __exit__(self, *exc):
            return False
    cache._lock = Spy()
    cache.bypass()
    assert cache.stats["bypasses"] == 1 and Spy.held == 1
    assert 'stats["bypasses"]' not in inspect.getsource(waiver_service.load_context)


# --- FIX1-05 -------------------------------------------------------------------------------------------------------

def test_fix1_05_exhausted_limit_rows_say_blocked_not_unverified():
    """FIX1-05 (Guardian 5): every gated row / option / aggregate names the verified weekly limit; fail closed."""
    eligibility = capacity_for(open_regular=1, acquisition=acq(remaining=0)).transaction_eligibility
    assert eligibility.headline == "Yahoo reports the weekly acquisition limit is reached; no add is actionable this week."
    ctx = owner_ctx(remaining=0, pool=((11, "C", 90), (12, "PG", 88)))
    analysis = analyze_transactions(ctx)
    board = build_board(ctx, "fixture", "t1", ctx.mode, None)
    texts = [analysis.action_label]
    for fill in analysis.add_only_recommendations:
        assert fill.decision != "ADD" and fill.transaction_basis is None
        texts += [fill.label, fill.add_player.action_label, fill.add_player.verdict_text]
    for row in board.candidates:
        if row.model_recommended_action is not None:
            assert row.recommended_action != "ADD"
            texts += [row.action_label, row.verdict_text]
    if board.decision_support is not None:
        assert board.decision_support.state != "SUPPORTED_ACTION"
        for option in board.decision_support.options:
            if option.model_classification is not None:
                texts += [option.headline or "", option.reason, option.user_action or ""]
        if board.decision_support.state == "HYPOTHETICAL_YAHOO_CHECK":
            texts.append(board.decision_support.headline)
    assert len(texts) > 1
    for text in texts:
        assert LIMIT_LABEL in text, text
        assert "not verified" not in text.lower(), text
    assert board.best_add_for_team_id is None and board.transaction_basis is None


# --- FIX1-06 -------------------------------------------------------------------------------------------------------

def _user_strings(path: Path):
    """Every string literal (f-string parts included) except docstrings."""
    tree = ast.parse(path.read_text())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    return [node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


@pytest.mark.parametrize("module", ["features/lineup/service.py", "features/lineup/router.py",
    "features/lineup/contracts.py", "features/waivers/capacity.py", "features/waivers/transaction_gate.py",
    "features/waivers/contracts.py"])
def test_fix1_06_no_banned_wording_in_user_facing_strings(module):
    """FIX1-06 (Guardian 6 / QA D1): scenario limitations, 422 texts and eligibility strings never say 'allowed',
    'legal', 'Yahoo permits', 'safe until', 'will play' or 'VERIFIED IL HOLDOVER' (whole word, case-insensitive).
    Internal identifiers (e.g. the Literal 'VERIFIED_IL_HOLDOVER', never produced) do not match the spaced phrase."""
    for text in _user_strings(APP / module):
        for pattern in USER_BANNED:
            assert not re.search(pattern, text, re.IGNORECASE), (module, pattern, text)


def test_fix1_06_scenario_parsers_raise_neutral_422_texts():
    from fastapi import HTTPException

    from app.features.lineup.service import parse_scenario_pairs
    details = []
    for pairs in ([(1, 2)] * 2, [(i, i + 100) for i in range(9)]):
        with pytest.raises(HTTPException) as raised:
            parse_scenario_pairs(pairs)
        details.append(raised.value.detail)
    for detail in details:
        assert not re.search(r"\ballowed\b|\blegal\b", detail, re.IGNORECASE), detail


# --- FIX1-07 / FIX1-08 ---------------------------------------------------------------------------------------------

def test_fix1_07_owner_rule_add_limit_is_min_open_spots_and_adds_remaining():
    """FIX1-07 (Guardian 7 / QA D2): the alternatives cap; null unless ADD_ONLY rests on the owner rule."""
    assert capacity_for(open_regular=1).transaction_eligibility.owner_rule_add_limit == 1
    assert capacity_for(open_regular=2).transaction_eligibility.owner_rule_add_limit == 2
    assert capacity_for(open_regular=2, acquisition=acq(remaining=1)).transaction_eligibility.owner_rule_add_limit == 1
    assert capacity_for(open_regular=0).transaction_eligibility.owner_rule_add_limit is None
    assert capacity_for(open_regular=1, holdover="eligible").transaction_eligibility.owner_rule_add_limit is None
    pool = ((11, "C", 90), (12, "PG", 88), (13, "SF", 86), (14, "C", 84))
    ctx = owner_ctx(open_regular=1, pool=pool)
    board = build_board(ctx, "fixture", "t1", ctx.mode, None)
    owners = [row for row in board.candidates if row.transaction_basis == "OWNER_OBSERVED_RULE"]
    assert board.transaction_eligibility.owner_rule_add_limit == 1
    assert len(owners) >= 1  # alternatives; the frontend strip shows one "Up to 1 add(s) ... choose one" note
    analysis = analyze_transactions(owner_ctx(open_regular=1, pool=pool))
    assert sum(fill.transaction_basis == "OWNER_OBSERVED_RULE" for fill in analysis.add_only_recommendations) <= 1


@pytest.mark.parametrize("open_regular", [0, 1, 2])
def test_fix1_08_owner_explanation_only_once_and_only_when_applied(open_regular):
    """FIX1-08 (Guardian 8): holdover reasons and capacity warnings are short and neutral; the owner explanation is
    only eligibility.owner_observed_rule, set only when ADD_ONLY is OWNER_OBSERVED_RULE (never for R = 0)."""
    capacity = capacity_for(open_regular=open_regular)
    eligibility = capacity.transaction_eligibility
    applied = open_regular >= 1
    assert (eligibility.owner_observed_rule == OWNER_RULE_TEXT) is applied
    assert (eligibility.owner_observed_rule is None) is (not applied)
    outside = [*capacity.warnings, *eligibility.reasons, eligibility.headline,
        *[reason for row in eligibility.by_transaction_type for reason in row.reasons]]
    for text in outside:
        assert "owner-observed (not provider-verified)" not in text.lower(), text
        assert "activation is not required" not in text.lower(), text
    assert any("possible IL holdover" in text for text in eligibility.reasons)
    dumped = capacity.model_dump_json()
    assert dumped.count("Owner-observed (not provider-verified)") == (1 if applied else 0)


# --- FIX1-10 -------------------------------------------------------------------------------------------------------

def test_fix1_10_single_typing_import_in_production():
    tree = ast.parse(inspect.getsource(production))
    typing_imports = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == "typing"]
    assert len(typing_imports) == 1
