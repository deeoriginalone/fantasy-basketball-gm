"""V2.3.3 Phase N - disposable persistence prototype on throwaway PostgreSQL only (tests AA, AB).

The prototype's up/down SQL lives in tests/v233_persistence_prototype.py: never imported by the app, never part of
app.core.migrations.MIGRATIONS (initialize_schema() runs those at API startup). Each test creates and drops its own
database inside the isolated TEST_DATABASE_URL server.
"""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

import v233_persistence_prototype as proto

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="needs the isolated disposable TEST_DATABASE_URL")
# Fix Round 1 (Guardian F6): the prototype is only ever applied on the disposable harness PostgreSQL container
# (qa-work/weekly-points-maximizer-v2.2.1/harness: container fbgm-v221-db on the isolated fbgm-v221-net network).
DISPOSABLE_HOST = "fbgm-v221-db"


def _with_database(scenario):
    base = make_url(TEST_DATABASE_URL)
    if base.host != DISPOSABLE_HOST or "test" not in (base.database or "").lower():
        raise RuntimeError(f"refusing: the persistence prototype runs only on the disposable harness host "
            f"{DISPOSABLE_HOST} (test database), not {base.host}")
    name = f"v233_proto_{uuid4().hex[:10]}"
    admin = create_async_engine(base.set(database="postgres"), pool_pre_ping=True)
    engine = create_async_engine(base.set(database=name), pool_pre_ping=True)

    async def run():
        async with admin.connect() as c:
            await (await c.execution_options(isolation_level="AUTOCOMMIT")).exec_driver_sql(f'CREATE DATABASE "{name}"')
        try:
            await scenario(engine)
        finally:
            await engine.dispose()
            async with admin.connect() as c:
                await (await c.execution_options(isolation_level="AUTOCOMMIT")).exec_driver_sql(
                    f'DROP DATABASE IF EXISTS "{name}"')
            await admin.dispose()
    asyncio.run(run())


async def _tables(engine):
    async with engine.connect() as c:
        rows = await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1"))
        return [r[0] for r in rows]


def test_aa_up_down_up_is_idempotent_and_complete():
    async def scenario(engine):
        await proto.up(engine)
        await proto.up(engine)  # idempotent
        assert sorted(await _tables(engine)) == sorted(proto.TABLES)
        assert len(proto.TABLES) == 8
        await proto.down(engine)
        assert await _tables(engine) == []
        await proto.down(engine)  # idempotent
        await proto.up(engine)
        assert sorted(await _tables(engine)) == sorted(proto.TABLES)
    _with_database(scenario)


def _prediction(key="k1", pid="p1"):
    return {"prediction_id": pid, "idempotency_key": key, "model_id": "A", "model_version": "waiver-season-blend-phase8",
        "classification": "GENUINE PREGAME", "player_id": "1627751", "nba_game_id": "0022600458",
        "scheduled_tipoff": "2026-12-29T00:30:00+00:00", "prediction_created_at": "2026-12-28T22:30:16+00:00",
        "evidence_cutoff": "2026-12-28T22:29:15+00:00", "input_version": "sha256:x", "record_sha256": "a" * 64,
        "record": "{}"}


def test_ab_duplicates_rejected_predictions_immutable_corrections_append_only():
    async def scenario(engine):
        await proto.up(engine)
        await proto.insert_prediction(engine, _prediction())
        with pytest.raises(IntegrityError):
            await proto.insert_prediction(engine, _prediction(pid="p2"))      # same idempotency key
        with pytest.raises(IntegrityError):
            await proto.insert_prediction(engine, _prediction(key="k2"))      # same prediction id
        for statement in ("UPDATE learning_prediction_snapshots SET model_id='B'",
                "DELETE FROM learning_prediction_snapshots"):
            with pytest.raises(DBAPIError, match="immutable"):
                async with engine.begin() as c:
                    await c.execute(text(statement))
        first = await proto.insert_result(engine, prediction_id="p1", status="OBSERVED", actual_fp=26.0,
            observed_at="2026-12-29T06:00:00+00:00", supersedes=None)
        second = await proto.insert_result(engine, prediction_id="p1", status="LATE STAT CORRECTION", actual_fp=29.0,
            observed_at="2026-12-30T06:00:00+00:00", supersedes=first)
        with pytest.raises(IntegrityError):  # a correction supersedes one event at most once
            await proto.insert_result(engine, prediction_id="p1", status="LATE STAT CORRECTION", actual_fp=30.0,
                observed_at="2026-12-31T06:00:00+00:00", supersedes=first)
        with pytest.raises(IntegrityError):  # naive/unknown prediction id is refused by the foreign key
            await proto.insert_result(engine, prediction_id="nope", status="OBSERVED", actual_fp=1.0,
                observed_at="2026-12-29T06:00:00+00:00", supersedes=None)
        async with engine.connect() as c:
            current = await c.scalar(text("SELECT actual_fp FROM learning_current_results WHERE prediction_id='p1'"))
            pacific = await c.scalar(text("SELECT created_pacific_date::text FROM learning_prediction_snapshots"))
        assert current == 29.0 and second != first
        assert pacific == "2026-12-28"
    _with_database(scenario)


def test_fix1_qa_f7_only_model_a_may_be_genuine_in_the_prototype():
    async def scenario(engine):
        await proto.up(engine)
        with pytest.raises(IntegrityError, match="genuine_champion_only"):
            await proto.insert_prediction(engine, {**_prediction(key="kb", pid="pb"), "model_id": "B"})
        await proto.insert_prediction(engine, {**_prediction(key="kb", pid="pb"), "model_id": "B",
            "classification": "SHADOW PREDICTION"})
        await proto.insert_prediction(engine, _prediction())
    _with_database(scenario)


def _decision(kind, source, record_id):
    return {"record_id": record_id.ljust(32, "0"), "decision_id": "dec-1", "kind": kind, "source": source,
        "source_reference": "tr.1", "recorded_at": "2026-12-01T18:00:00+00:00",
        "evidence_cutoff": "2026-12-01T17:30:00+00:00"}


@pytest.mark.parametrize("table,kind,good,bad", [
    ("learning_lineup_decision_snapshots", "OWNER SAVED LINEUP", "owner", "model"),
    ("learning_lineup_decision_snapshots", "YAHOO OBSERVED LINEUP", "yahoo", "owner"),
    ("learning_transaction_decision_snapshots", "MODEL RECOMMENDED TRANSACTION", "model", "yahoo"),
    ("learning_transaction_decision_snapshots", "YAHOO CONFIRMED TRANSACTION", "yahoo", "owner"),
    ("learning_transaction_decision_snapshots", "ACTUAL TRANSACTION OUTCOME", "observed", "model"),
])
def test_fix1_qa_f8_decision_source_is_tied_to_kind(table, kind, good, bad):
    async def scenario(engine):
        await proto.up(engine)
        with pytest.raises(IntegrityError, match="source_kind"):
            await proto.insert_decision(engine, table, _decision(kind, bad, "r1"))
        await proto.insert_decision(engine, table, _decision(kind, good, "r2"))
    _with_database(scenario)
