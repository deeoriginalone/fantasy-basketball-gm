"""V2.3.3 Phase N - DISPOSABLE persistence prototype (raw SQL up/down).

This module is NOT part of the application. It is not imported by app code, not listed in
app.core.migrations.MIGRATIONS (initialize_schema() runs those at API startup), and has no ORM models on the app
metadata. It is applied only by tests/test_v233_persistence.py, to throwaway databases created inside the isolated
TEST_DATABASE_URL server.

Naming follows the repository's migrations: snake_case tables, TIMESTAMPTZ, JSONB evidence, CHECK constraints and
uq_/ix_ index names. All tables use a learning_ prefix so they cannot collide with draft tables.

Design summary (see qa-work/v233-learning-from-mistakes/16-persistence-prototype.md):
- Stable IDs: content-derived prediction_id and idempotency_key.
- Immutability: BEFORE UPDATE/DELETE/TRUNCATE triggers on every table.
- UTC timestamps, plus a Pacific display date derived on insert.
- Corrections: a new event that supersedes exactly one earlier event (UNIQUE supersedes_event_id).
- Current view: events that nothing supersedes.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

TABLES = ("learning_prediction_snapshots", "learning_actual_result_events", "learning_prediction_error_events",
    "learning_model_experiments", "learning_model_evaluations", "learning_roster_snapshots",
    "learning_lineup_decision_snapshots", "learning_transaction_decision_snapshots")

_IMMUTABLE_FN = """
CREATE OR REPLACE FUNCTION learning_refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is immutable (append-only learning record)', TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END
$$
"""
_PACIFIC_FN = """
CREATE OR REPLACE FUNCTION learning_set_pacific_date() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.created_pacific_date := (NEW.prediction_created_at AT TIME ZONE 'America/Los_Angeles')::date;
    RETURN NEW;
END
$$
"""

UP: tuple[str, ...] = (
    _IMMUTABLE_FN,
    _PACIFIC_FN,
    """
    CREATE TABLE IF NOT EXISTS learning_prediction_snapshots (
        prediction_id VARCHAR(64) PRIMARY KEY,
        idempotency_key VARCHAR(64) NOT NULL,
        model_id VARCHAR(8) NOT NULL,
        model_version VARCHAR(120) NOT NULL,
        classification VARCHAR(30) NOT NULL CHECK (classification IN
            ('GENUINE PREGAME', 'BACKTEST REPLAY', 'SHADOW PREDICTION', 'LATE OR INVALID')),
        player_id VARCHAR(20) NOT NULL,
        nba_game_id VARCHAR(20) NOT NULL,
        scheduled_tipoff TIMESTAMPTZ,
        prediction_created_at TIMESTAMPTZ NOT NULL,
        created_pacific_date DATE,
        evidence_cutoff TIMESTAMPTZ NOT NULL,
        input_version VARCHAR(80) NOT NULL,
        record_sha256 CHAR(64) NOT NULL,
        record JSONB NOT NULL,
        stored_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT uq_learning_prediction_snapshots_idempotency UNIQUE (idempotency_key),
        CONSTRAINT ck_learning_prediction_genuine_before_tipoff CHECK (classification <> 'GENUINE PREGAME'
            OR (scheduled_tipoff IS NOT NULL AND prediction_created_at < scheduled_tipoff
                AND evidence_cutoff <= prediction_created_at)),
        -- Fix Round 1 (QA F7): only the champion model id may be GENUINE PREGAME; challengers are SHADOW
        CONSTRAINT ck_learning_prediction_genuine_champion_only CHECK (classification <> 'GENUINE PREGAME'
            OR model_id = 'A')
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_learning_prediction_snapshots_game ON learning_prediction_snapshots "
    "(nba_game_id, model_id)",
    """
    CREATE TABLE IF NOT EXISTS learning_actual_result_events (
        event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        prediction_id VARCHAR(64) NOT NULL REFERENCES learning_prediction_snapshots(prediction_id),
        status VARCHAR(40) NOT NULL CHECK (status IN ('OBSERVED', 'DNP', 'POSTPONED', 'CANCELLED',
            'MISSING RESULT', 'LATE STAT CORRECTION', 'UNKNOWN TEAM MEMBERSHIP')),
        actual_fp DOUBLE PRECISION,
        observed_at TIMESTAMPTZ NOT NULL,
        result_source_imported_at TIMESTAMPTZ,
        supersedes_event_id BIGINT REFERENCES learning_actual_result_events(event_id),
        evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
        CONSTRAINT uq_learning_actual_result_events_supersedes UNIQUE (supersedes_event_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_prediction_error_events (
        error_event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        prediction_id VARCHAR(64) NOT NULL REFERENCES learning_prediction_snapshots(prediction_id),
        result_event_id BIGINT NOT NULL REFERENCES learning_actual_result_events(event_id),
        error DOUBLE PRECISION NOT NULL,
        abs_error DOUBLE PRECISION NOT NULL CHECK (abs_error >= 0),
        squared_error DOUBLE PRECISION NOT NULL CHECK (squared_error >= 0),
        computed_at TIMESTAMPTZ NOT NULL,
        CONSTRAINT uq_learning_prediction_error_events_result UNIQUE (result_event_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_model_experiments (
        experiment_id VARCHAR(80) PRIMARY KEY,
        spec_sha256 CHAR(64) NOT NULL,
        preregistration_sha256 CHAR(64) NOT NULL,
        promotion_verdict VARCHAR(40) NOT NULL CHECK (promotion_verdict IN
            ('REJECTED', 'CHALLENGER PENDING VALIDATION')),
        result JSONB NOT NULL,
        run_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_model_evaluations (
        evaluation_id VARCHAR(64) PRIMARY KEY,
        champion VARCHAR(8) NOT NULL CHECK (champion = 'A'),
        rules_sha256 CHAR(64) NOT NULL,
        verdict VARCHAR(60) NOT NULL,
        evaluations JSONB NOT NULL,
        evaluated_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_roster_snapshots (
        roster_snapshot_id VARCHAR(64) PRIMARY KEY,
        team_key VARCHAR(100) NOT NULL,
        as_of TIMESTAMPTZ NOT NULL,
        source VARCHAR(40) NOT NULL,
        roster JSONB NOT NULL,
        CONSTRAINT uq_learning_roster_snapshots_team_as_of UNIQUE (team_key, as_of, source)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_lineup_decision_snapshots (
        record_id CHAR(32) PRIMARY KEY,
        decision_id VARCHAR(80) NOT NULL,
        kind VARCHAR(40) NOT NULL CHECK (kind IN ('MODEL RECOMMENDED LINEUP', 'OWNER SAVED LINEUP',
            'YAHOO OBSERVED LINEUP', 'ACTUAL STARTING OUTCOME')),
        source VARCHAR(20) NOT NULL,
        -- Fix Round 1 (QA F8): the decision source is tied to its kind (never a model row labelled owner/yahoo)
        CONSTRAINT ck_learning_lineup_source_kind CHECK (
            (kind = 'MODEL RECOMMENDED LINEUP' AND source = 'model') OR (kind = 'OWNER SAVED LINEUP' AND source = 'owner')
            OR (kind = 'YAHOO OBSERVED LINEUP' AND source = 'yahoo')
            OR (kind = 'ACTUAL STARTING OUTCOME' AND source = 'observed')),
        source_reference VARCHAR(120),
        recorded_at TIMESTAMPTZ NOT NULL,
        evidence_cutoff TIMESTAMPTZ NOT NULL CHECK (evidence_cutoff <= recorded_at),
        roster_snapshot_id VARCHAR(64) REFERENCES learning_roster_snapshots(roster_snapshot_id),
        record JSONB NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS learning_transaction_decision_snapshots (
        record_id CHAR(32) PRIMARY KEY,
        decision_id VARCHAR(80) NOT NULL,
        kind VARCHAR(40) NOT NULL CHECK (kind IN ('MODEL RECOMMENDED TRANSACTION', 'OWNER EXECUTED TRANSACTION',
            'YAHOO CONFIRMED TRANSACTION', 'ACTUAL TRANSACTION OUTCOME')),
        source VARCHAR(20) NOT NULL,
        CONSTRAINT ck_learning_transaction_source_kind CHECK (
            (kind = 'MODEL RECOMMENDED TRANSACTION' AND source = 'model')
            OR (kind = 'OWNER EXECUTED TRANSACTION' AND source = 'owner')
            OR (kind = 'YAHOO CONFIRMED TRANSACTION' AND source = 'yahoo')
            OR (kind = 'ACTUAL TRANSACTION OUTCOME' AND source = 'observed')),
        source_reference VARCHAR(120),
        recorded_at TIMESTAMPTZ NOT NULL,
        evidence_cutoff TIMESTAMPTZ NOT NULL CHECK (evidence_cutoff <= recorded_at),
        roster_snapshot_id VARCHAR(64) REFERENCES learning_roster_snapshots(roster_snapshot_id),
        record JSONB NOT NULL,
        CONSTRAINT ck_learning_transaction_yahoo_reference CHECK (kind <> 'YAHOO CONFIRMED TRANSACTION'
            OR source_reference IS NOT NULL)
    )
    """,
    """
    CREATE OR REPLACE VIEW learning_current_results AS
    SELECT e.* FROM learning_actual_result_events e
    WHERE NOT EXISTS (SELECT 1 FROM learning_actual_result_events s WHERE s.supersedes_event_id = e.event_id)
    """,
    "DROP TRIGGER IF EXISTS trg_learning_prediction_pacific ON learning_prediction_snapshots",
    "CREATE TRIGGER trg_learning_prediction_pacific BEFORE INSERT ON learning_prediction_snapshots "
    "FOR EACH ROW EXECUTE FUNCTION learning_set_pacific_date()",
) + tuple(statement for table in TABLES for statement in (
    f"DROP TRIGGER IF EXISTS trg_{table}_immutable ON {table}",
    f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
    "FOR EACH ROW EXECUTE FUNCTION learning_refuse_change()",
    f"DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON {table}",
    f"CREATE TRIGGER trg_{table}_no_truncate BEFORE TRUNCATE ON {table} "
    "FOR EACH STATEMENT EXECUTE FUNCTION learning_refuse_change()"))

DOWN: tuple[str, ...] = ("DROP VIEW IF EXISTS learning_current_results",) + tuple(
    f"DROP TABLE IF EXISTS {table} CASCADE" for table in reversed(TABLES)) + (
    "DROP FUNCTION IF EXISTS learning_refuse_change()", "DROP FUNCTION IF EXISTS learning_set_pacific_date()")


async def up(engine: AsyncEngine) -> None:
    async with engine.begin() as c:
        for statement in UP:
            await c.execute(text(statement))


async def down(engine: AsyncEngine) -> None:
    async with engine.begin() as c:
        for statement in DOWN:
            await c.execute(text(statement))


def _ts(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("naive timestamps are refused (UTC offset required)")
    return parsed


async def insert_prediction(engine: AsyncEngine, row: Mapping[str, Any]) -> None:
    row = {**row, **{k: _ts(row.get(k)) for k in ("scheduled_tipoff", "prediction_created_at", "evidence_cutoff")}}
    async with engine.begin() as c:
        await c.execute(text("""
            INSERT INTO learning_prediction_snapshots (prediction_id, idempotency_key, model_id, model_version,
                classification, player_id, nba_game_id, scheduled_tipoff, prediction_created_at, evidence_cutoff,
                input_version, record_sha256, record)
            VALUES (:prediction_id, :idempotency_key, :model_id, :model_version, :classification, :player_id,
                :nba_game_id, :scheduled_tipoff, :prediction_created_at,
                :evidence_cutoff, :input_version, :record_sha256, CAST(:record AS JSONB))
            """), dict(row))


async def insert_result(engine: AsyncEngine, *, prediction_id: str, status: str, actual_fp: float | None,
        observed_at: str, supersedes: int | None, evidence: Mapping[str, Any] | None = None) -> int:
    async with engine.begin() as c:
        return int(await c.scalar(text("""
            INSERT INTO learning_actual_result_events (prediction_id, status, actual_fp, observed_at,
                supersedes_event_id, evidence)
            VALUES (:prediction_id, :status, :actual_fp, :observed_at, :supersedes,
                CAST(:evidence AS JSONB))
            RETURNING event_id
            """), {"prediction_id": prediction_id, "status": status, "actual_fp": actual_fp,
            "observed_at": _ts(observed_at), "supersedes": supersedes, "evidence": json.dumps(evidence or {})}))


async def insert_decision(engine: AsyncEngine, table: str, row: Mapping[str, Any]) -> None:
    """Insert one lineup/transaction decision snapshot (Fix Round 1 QA F8 tests)."""
    if table not in ("learning_lineup_decision_snapshots", "learning_transaction_decision_snapshots"):
        raise ValueError("unknown decision table")
    values = {**row, "recorded_at": _ts(row["recorded_at"]), "evidence_cutoff": _ts(row["evidence_cutoff"]),
        "record": json.dumps(row.get("record") or {})}
    async with engine.begin() as c:
        await c.execute(text(f"""
            INSERT INTO {table} (record_id, decision_id, kind, source, source_reference, recorded_at,
                evidence_cutoff, roster_snapshot_id, record)
            VALUES (:record_id, :decision_id, :kind, :source, :source_reference, :recorded_at, :evidence_cutoff,
                NULL, CAST(:record AS JSONB))
            """), values)
