"""V2.2.1 performance stabilization (PERF-02..PERF-05): fsum log averages and the bounded read-only context cache.

The waiver context cache reuses ONE `load_context` result across heavy reads (transactions, board, replacements and
lineup reads that call `load_context`). It is keyed on league, team, mode, the Pacific date, the model version, the
weights and a per-request DATA FINGERPRINT; it never caches failures or BLOCKED / undetermined capacity, it returns an
independent copy on every read, and an entry is valid only while every freshness label it computed is still true for
the current `now`.
"""

import asyncio
import inspect
import statistics
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import update

from app.features.players.models import RosterEntry
from app.features.waivers import context_cache
from app.features.waivers.production import freshness, freshness_validity, log_average, numeric_stats
from app.features.waivers.service import analyze_transactions, load_context
from test_waivers import SessionFactory, engine, persisted  # noqa: F401  (shared fixture world)


def _log(**stats):
    return SimpleNamespace(stats_payload=stats)


def _reference_average(logs):
    """The pre-V2.2.1 implementation (statistics.mean), kept here as the golden reference."""
    if not logs:
        return {}
    fields = set.intersection(*(set(numeric_stats(row.stats_payload)) for row in logs))
    return {field: statistics.mean(float(row.stats_payload[field]) for row in logs) for field in fields}


GOLDEN = [
    [],
    [_log(PTS=20, REB=10)],
    [_log(PTS=20, REB=10, AST=6), _log(PTS=10, REB=5), _log(PTS=0.1, REB=0.2)],
    [_log(PTS=0.1, MIN="31.5"), _log(PTS=0.2, MIN="28"), _log(PTS=0.3, MIN=33.25)],
    [_log(PTS=1e16, REB=1.0), _log(PTS=1.0, REB=1e-16), _log(PTS=-1e16, REB=3.0)],
    [_log(PTS=v / 7, REB=v * 1.1) for v in range(1, 83)],
    [_log(PTS=20, BAD=None), _log(PTS=12, BAD="x")],
]


def test_perf02_log_average_is_fast_and_bit_exact_with_golden_parity():
    """PERF-02 (fix round 1, Guardian 1): log_average no longer runs statistics.mean per field on finite data, and is
    bit-exact (==) with it: same keys, same None/missing behaviour, identical floats."""
    source = inspect.getsource(log_average)
    assert "exact_mean([float(" in source and "mean(float" not in source
    for logs in GOLDEN:
        got, expected = log_average(logs), _reference_average(logs)
        assert set(got) == set(expected), logs
        for key, value in expected.items():
            assert got[key] == value, (key, logs)
    assert log_average([_log(PTS=1.0), _log(PTS=2.0)]) == {"PTS": 1.5}
    assert log_average([_log(PTS=v) for v in (1, 2, 3, 4)])["PTS"] == statistics.mean([1.0, 2.0, 3.0, 4.0])
    assert log_average(GOLDEN[5])["PTS"] == statistics.mean(v / 7 for v in range(1, 83))


def test_perf03_freshness_validity_records_the_earliest_flip():
    """PERF-03: every 'available' freshness label records when it would turn stale; the earliest bounds the entry."""
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    with freshness_validity() as validity:
        assert freshness(now - timedelta(hours=2), now) == "available"
        assert freshness(now - timedelta(days=3), now, 7) == "available"
        assert freshness(now - timedelta(days=2), now) == "stale"
        assert freshness(None, now) == "missing"
    assert validity.valid_until == now - timedelta(hours=2) + timedelta(days=1)
    assert freshness(now, now) == "available", "outside a recording nothing is tracked"


def _ctx(shape="ADD_DROP", state="CLEAR"):
    eligibility = SimpleNamespace(state=state)
    return SimpleNamespace(roster_capacity=SimpleNamespace(transaction_shape=shape, transaction_eligibility=eligibility))


def test_perf03_blocked_or_undetermined_contexts_are_never_cacheable():
    """PERF-03: undetermined capacity or BLOCKED eligibility is never stored."""
    assert context_cache.cacheable(_ctx())
    assert context_cache.cacheable(_ctx(state="YAHOO_CHECK_REQUIRED"))
    assert not context_cache.cacheable(_ctx(shape="UNDETERMINED", state="BLOCKED"))
    assert not context_cache.cacheable(_ctx(state="BLOCKED"))
    assert not context_cache.cacheable(SimpleNamespace(roster_capacity=None))


def test_perf03_cache_is_bounded_and_expires():
    """PERF-03 / PERF-08 (server): at most MAX_ENTRIES entries, TTL <= 120 s."""
    assert context_cache.TTL_SECONDS <= 120
    assert 1 <= context_cache.MAX_ENTRIES <= 8
    cache = context_cache.ContextCache(ttl_seconds=60, max_entries=2)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    for index in range(4):
        cache.put(("k", index), b"payload", stored_at=now, valid_until=now + timedelta(days=1))
    assert len(cache) == 2
    assert cache.get(("k", 3), now=now + timedelta(seconds=30)) == b"payload"
    assert cache.get(("k", 3), now=now + timedelta(seconds=61)) is None, "expired by TTL"
    cache.put(("v",), b"p", stored_at=now, valid_until=now + timedelta(seconds=10))
    assert cache.get(("v",), now=now + timedelta(seconds=11)) is None, "a freshness label would have flipped"


async def _load(f, mode="this_week", now=None):
    async with SessionFactory() as session:
        return await load_context(session, f.league, f.team1, mode, now=now)


def load(f, mode="this_week", now=None):
    try:
        return asyncio.run(_load(f, mode, now))
    finally:
        asyncio.run(engine.dispose())


def _strip(analysis):
    data = analysis.model_dump(mode="json")
    data.pop("generated_at", None)
    return data


def test_perf04_second_read_is_a_cache_hit_and_identical(persisted):  # noqa: F811
    """PERF-04: the second heavy read reuses the context; the analyses are identical; ctx.now is the request's now."""
    f = persisted
    context_cache.CACHE.clear()
    first_now = datetime.now(timezone.utc)
    first = load(f, now=first_now)
    stats = dict(context_cache.CACHE.stats)
    second_now = first_now + timedelta(seconds=5)
    second = load(f, now=second_now)
    assert context_cache.CACHE.stats["hits"] == stats["hits"] + 1
    assert second.now == second_now and first.now == first_now
    assert second is not first and second.players is not first.players
    assert _strip(analyze_transactions(first)) == _strip(analyze_transactions(second))


def test_perf04_cached_context_is_immutable_to_callers(persisted):  # noqa: F811
    """PERF-04: mutating one caller's context never leaks into the next read."""
    f = persisted
    context_cache.CACHE.clear()
    first = load(f)
    baseline = _strip(analyze_transactions(load(f)))
    for row in first.players.values():
        row.player_name = "MUTATED"
        row.reasons.append("MUTATED")
    first.roster_capacity.transaction_eligibility.state = "BLOCKED"
    first.roster_ids.clear()
    third = load(f)
    assert all(row.player_name != "MUTATED" for row in third.players.values())
    assert third.roster_ids
    assert _strip(analyze_transactions(third)) == baseline


def test_perf05_a_new_import_changes_the_fingerprint_and_misses(persisted):  # noqa: F811
    """PERF-05: any write to a table load_context reads (even an in-place update) misses the cache."""
    f = persisted
    context_cache.CACHE.clear()
    load(f)
    misses = context_cache.CACHE.stats["misses"]

    async def touch():
        async with SessionFactory() as session, session.begin():
            await session.execute(update(RosterEntry).where(RosterEntry.team_key == f.team1)
                .values(imported_at=datetime.now(timezone.utc)))
    asyncio.run(touch())
    asyncio.run(engine.dispose())
    load(f)
    assert context_cache.CACHE.stats["misses"] == misses + 1

    async def in_place():
        async with SessionFactory() as session, session.begin():
            await session.execute(update(RosterEntry).where(RosterEntry.team_key == f.team1)
                .values(roster_position="BN"))
    asyncio.run(in_place())
    asyncio.run(engine.dispose())
    changed = load(f)
    assert context_cache.CACHE.stats["misses"] == misses + 2
    assert all(row.roster_slot == "BN" for row in changed.roster_capacity.assignments)


def test_perf05_stale_evidence_is_never_presented_as_fresh(persisted):  # noqa: F811
    """PERF-05: once the earliest freshness flip has passed, the cached entry is not reused."""
    f = persisted
    context_cache.CACHE.clear()
    now = datetime.now(timezone.utc)
    fresh = load(f, now=now)
    assert fresh.quality["roster"].state == "available"
    entry = next(iter(context_cache.CACHE._entries.values()))
    assert entry.valid_until is not None and entry.valid_until <= now + timedelta(days=1)
    entry.valid_until = now  # the earliest freshness label flips right after `now`
    later = load(f, now=now + timedelta(seconds=1))
    assert context_cache.CACHE.stats["hits"] == 0


def test_perf05_failures_are_never_cached(persisted):  # noqa: F811
    f = persisted
    context_cache.CACHE.clear()

    async def missing():
        async with SessionFactory() as session:
            return await load_context(session, "no.such.league", f.team1, "this_week")
    with pytest.raises(HTTPException):
        asyncio.run(missing())
    asyncio.run(engine.dispose())
    assert len(context_cache.CACHE) == 0


def test_perf05_lineup_reads_share_the_waiver_context_loader():
    """PERF-05: the lineup service reads its context through load_context, so it shares the cache."""
    from app.features.lineup import service as lineup_service
    assert "load_context(" in inspect.getsource(lineup_service._load_checked_context)
