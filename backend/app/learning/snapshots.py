"""Versioned, append-only prediction snapshots (owner prompt section 12).

A snapshot is immutable once written: the store refuses a second record with the same prediction identity (kind,
model, player, game, creation instant, evidence cutoff, artifact version) whatever its values, and every JSONL line
carries the sha256 of its canonical record so later tampering is detected on read. Replayed historical predictions
are labelled BACKTEST REPLAY; a GENUINE FORECAST must be created before tipoff (or, without a tipoff, before the
game date starts in Pacific time) from evidence cut off before the game date, and its evidence cutoff must not be later
than its own creation instant (evidence_cutoff <= prediction_created_at < game start).

Lineage (19-data-quality-review F4): the evidence cutoff is EXCLUSIVE (a date cutoff means 00:00 Pacific of that day;
`evidence_through` = cutoff - 1 day is the last game date the evidence may contain). A replay records the real instant
it was produced (`replay_created_at`) separately from the simulated `prediction_created_at`, plus the real
`source_imported_at` of the evidence it used; `data_quality.state` is derived from those values, never hard-coded.

Tamper evidence (18-independent-qa F1): every record carries its 1-based `sequence` and the sha256 of the previous line
(`prev_record_sha256`, GENESIS for the first), and a sidecar head file (`<file>.head.json`) holds the record count and
the last line hash. Reading walks the whole chain and compares its end with the head, so an edited, deleted,
reordered or truncated line - and therefore a re-added identity after a deletion - is detected and refused. The chain is
not a signature: someone who rewrites the whole file AND the head consistently is not detected (owner-controlled disk).
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

SCHEMA_VERSION = "v232-prediction-snapshot-2"
GENESIS = "0" * 64
BACKTEST_REPLAY = "BACKTEST REPLAY"
GENUINE_FORECAST = "GENUINE FORECAST"
KINDS = (BACKTEST_REPLAY, GENUINE_FORECAST)
PACIFIC = ZoneInfo("America/Los_Angeles")


class SnapshotError(ValueError):
    pass


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def _instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise SnapshotError(f"timestamp without timezone: {value}")
    return parsed


def cutoff_instant(value: str) -> datetime:
    """An evidence cutoff as an instant: a bare date means 00:00 Pacific of that day (exclusive cutoff)."""
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time(0, 0), tzinfo=PACIFIC)
    return _instant(value)


def evidence_through(evidence_cutoff: str) -> str:
    return (date.fromisoformat(evidence_cutoff[:10]) - timedelta(days=1)).isoformat()


@dataclass(frozen=True)
class PredictionSnapshot:
    kind: str
    model_version: str
    player_id: str
    nba_game_id: str
    prediction_created_at: str
    evidence_cutoff: str
    game_date: str
    game_tipoff: str | None
    expected_fantasy_points: float | None
    expected_minutes: float | None
    matchup_adjustment: float | None
    availability_assumptions: dict[str, Any]
    uncertainty: dict[str, Any]
    data_quality: dict[str, Any]
    input_version: str
    model_artifact_version: str
    replay_created_at: str | None = None
    evidence_through: str | None = None
    source_imported_at: str | None = None

    @classmethod
    def create(cls, **values: Any) -> "PredictionSnapshot":
        values.setdefault("game_tipoff", None)
        if values.get("evidence_through") is None and values.get("evidence_cutoff"):
            values["evidence_through"] = evidence_through(values["evidence_cutoff"])
        return cls(**values)

    @property
    def prediction_id(self) -> str:
        identity = [self.kind, self.model_version, self.model_artifact_version, self.player_id, self.nba_game_id,
            self.prediction_created_at, self.evidence_cutoff]
        return hashlib.sha256(_canonical(identity)).hexdigest()[:32]

    def to_record(self) -> dict[str, Any]:
        return {"prediction_id": self.prediction_id, "schema_version": SCHEMA_VERSION, **asdict(self)}


def validate(snapshot: PredictionSnapshot) -> None:
    if snapshot.kind not in KINDS:
        raise SnapshotError(f"unknown snapshot kind {snapshot.kind!r}")
    if not snapshot.player_id or not snapshot.nba_game_id or not snapshot.model_version:
        raise SnapshotError("snapshot identity incomplete")
    if not (snapshot.availability_assumptions or {}).get("team_id"):
        raise SnapshotError("snapshot identity incomplete: team_id is required (participation cannot be inferred)")
    created = _instant(snapshot.prediction_created_at)
    game_day = date.fromisoformat(snapshot.game_date)
    cutoff = date.fromisoformat(snapshot.evidence_cutoff[:10])
    if cutoff > game_day:
        raise SnapshotError("evidence cutoff after the game date")
    if snapshot.evidence_through != evidence_through(snapshot.evidence_cutoff):
        raise SnapshotError("evidence_through must be the day before the (exclusive) evidence cutoff")
    if snapshot.source_imported_at is not None:
        _instant(snapshot.source_imported_at)
    if snapshot.kind == BACKTEST_REPLAY:
        if not snapshot.replay_created_at:
            raise SnapshotError("a backtest replay must record replay_created_at (the real replay instant)")
        _instant(snapshot.replay_created_at)
    if snapshot.kind == GENUINE_FORECAST:
        if snapshot.replay_created_at is not None:
            raise SnapshotError("a genuine forecast must not carry replay_created_at")
        if not cutoff < game_day:
            raise SnapshotError("a genuine forecast needs evidence cut off before the game date")
        if cutoff_instant(snapshot.evidence_cutoff) > created:
            raise SnapshotError("a genuine forecast cannot use an evidence cutoff later than its creation instant")
        deadline = (_instant(snapshot.game_tipoff) if snapshot.game_tipoff
            else datetime.combine(game_day, time(0, 0), tzinfo=PACIFIC))
        if not created < deadline:
            raise SnapshotError("a genuine forecast must be created before the game starts")


def derive_quality_state(expected_fp: float | None, evidence_cutoff: str, source_imported_at: str | None) -> str:
    """Derived data-quality state of one snapshot (no hard-coded value).

    NO_PREDICTION            the model produced no value
    SOURCE_AS_OF_UNKNOWN     the import instant of the evidence is not known
    REPLAY_USES_LATER_IMPORT evidence rows were (re)imported after the as-of cutoff: a live run at the cutoff could
                             have seen different or missing values (the replay assumes ideal freshness)
    AS_OF_CONSISTENT         every evidence row was imported no later than the cutoff instant
    """
    if expected_fp is None:
        return "NO_PREDICTION"
    if not source_imported_at:
        return "SOURCE_AS_OF_UNKNOWN"
    if _instant(source_imported_at) > cutoff_instant(evidence_cutoff):
        return "REPLAY_USES_LATER_IMPORT"
    return "AS_OF_CONSISTENT"


def replay_snapshot(prediction: dict[str, Any], *, params: dict[str, Any] | None, input_version: str,
        replay_created_at: str, source_imported_at: str | None,
        model_version: str | None = None) -> PredictionSnapshot:
    """One BACKTEST REPLAY snapshot from a backtest prediction row (prediction_created_at = simulated cutoff)."""
    model = prediction["model"]
    cutoff = prediction["cutoff"]
    return PredictionSnapshot.create(kind=BACKTEST_REPLAY,
        model_version=model_version or ("waiver-season-blend-phase8" if model == "A" else f"v232-model-{model}"),
        player_id=prediction["player_id"], nba_game_id=prediction["game_id"],
        prediction_created_at=f"{cutoff}T00:00:00-08:00", evidence_cutoff=cutoff, game_date=prediction["game_date"],
        game_tipoff=None, expected_fantasy_points=prediction["prediction"], expected_minutes=None,
        matchup_adjustment=prediction["opponent_factor"] if model == "E" else None,
        availability_assumptions={"team_id": prediction["team_id"], "included_in_expected_points": False,
            "note": "conditional on appearing"},
        uncertainty={"interval80_residual": prediction["interval80"], "current_games": prediction["current_games"]},
        data_quality={"state": derive_quality_state(prediction["prediction"], cutoff, source_imported_at),
            "replay_of_window": prediction["window"], "evidence_cutoff_exclusive": True},
        input_version=input_version,
        model_artifact_version=f"{model}@W{prediction['window']}:" + json.dumps(params or {}, sort_keys=True),
        replay_created_at=replay_created_at, source_imported_at=source_imported_at)


class SnapshotStore:
    """Append-only, hash-chained JSONL: one {"record": ..., "sha256": ...} per line plus a head file; never rewrites
    or deletes a line."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.head_path = self.path.with_name(self.path.name + ".head.json")

    def _head(self) -> dict[str, Any] | None:
        if not self.head_path.exists():
            return None
        head = json.loads(self.head_path.read_text())
        if not isinstance(head, dict) or not isinstance(head.get("count"), int) or "last_sha256" not in head:
            raise SnapshotError("snapshot head file is malformed")
        return head

    def records(self) -> Iterator[dict[str, Any]]:
        head = self._head()
        count, previous = 0, GENESIS
        at_head = GENESIS if head is not None and head["count"] == 0 else None
        if self.path.exists():
            with self.path.open() as handle:
                for number, line in enumerate(handle, start=1):
                    if not line.strip():
                        continue
                    doc = json.loads(line)
                    record = doc.get("record")
                    digest = hashlib.sha256(_canonical(record)).hexdigest()
                    if digest != doc.get("sha256"):
                        raise SnapshotError(f"checksum mismatch on line {number}: snapshot was modified")
                    count += 1
                    if record.get("sequence") != count or record.get("prev_record_sha256") != previous:
                        raise SnapshotError(f"hash chain broken on line {number}: a snapshot line was deleted, "
                            "reordered or inserted")
                    previous = digest
                    if head is not None and count == head["count"]:
                        at_head = digest
                    yield record
        if head is None:
            if count:
                raise SnapshotError("snapshot head file is missing: the store cannot be verified")
            return
        if head["count"] < count and at_head is not None and at_head == head["last_sha256"]:
            # data was appended and fsynced but the head was not replaced (crash between the two writes): the
            # store stays refused (fail-safe); recovery is an explicit operator step documented in 09.
            raise SnapshotError(f"snapshot head lags the file: interrupted append (head ends at record "
                f"{head['count']}, file has {count} valid chained records); see 09-prediction-snapshots.md recovery")
        if head["count"] != count or head["last_sha256"] != previous:
            raise SnapshotError(f"snapshot head mismatch: head says {head['count']} records ending "
                f"{str(head['last_sha256'])[:12]}, file has {count} ending {previous[:12]} (truncated or rewritten)")

    def ids(self) -> set[str]:
        return {record["prediction_id"] for record in self.records()}

    def append(self, snapshot: PredictionSnapshot) -> dict[str, Any]:
        return self.append_many([snapshot])[0]

    def append_many(self, snapshots: list[PredictionSnapshot]) -> list[dict[str, Any]]:
        existing: set[str] = set()
        count, previous = 0, GENESIS
        for record in self.records():  # verifies every line, the chain and the head before anything is appended
            existing.add(record["prediction_id"])
            count += 1
            previous = hashlib.sha256(_canonical(record)).hexdigest()
        records, lines = [], []
        for snapshot in snapshots:
            validate(snapshot)
            record = snapshot.to_record()
            if record["prediction_id"] in existing:
                raise SnapshotError(f"prediction {record['prediction_id']} already exists: snapshots are immutable")
            existing.add(record["prediction_id"])
            count += 1
            record = {**record, "sequence": count, "prev_record_sha256": previous}
            previous = hashlib.sha256(_canonical(record)).hexdigest()
            records.append(record)
            lines.append(json.dumps({"record": record, "sha256": previous}, sort_keys=True,
                separators=(",", ":")) + "\n")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as handle:
            handle.write("".join(lines))
            handle.flush()
            os.fsync(handle.fileno())
        tmp = self.head_path.with_name(self.head_path.name + ".tmp")
        tmp.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "count": count, "last_sha256": previous},
            sort_keys=True) + "\n")
        os.replace(tmp, self.head_path)
        return records
