"""V2.3.3 Phase B - genuine pregame prediction capture (local prototype; owner prompt section 8).

A captured record keeps every section-8 field and is classified by its own timestamps, never by assertion:

    GENUINE PREGAME     champion (Model A) record with a VERIFIED scheduled tipoff and
                        every source_available_at <= evidence_cutoff <= prediction_created_at < scheduled tipoff
    SHADOW PREDICTION   the same timing rules hold, but the model is a challenger (never used for decisions)
    LATE OR INVALID     any rule fails, the tipoff or a source timestamp is unverified, or a timestamp has no zone
    BACKTEST REPLAY     a replayed historical prediction; never reclassified (V2.3.2 snapshots stay replays)

Tipoff verification (AC): `nba_games.source_payload` carries gameDateEst + gameTimeEst (Eastern wall clock written with
a misleading `Z`) and gameTimeUTC (UTC time of day on a dummy 1900 date) and, when present, gameDateTimeUTC. The
Eastern wall clock is localised with America/New_York and converted to UTC; the result must agree with gameTimeUTC
(and gameDateTimeUTC). Missing fields, a TBD status or any disagreement -> UNVERIFIED -> never genuine.

Fix Round 1 (2026-12-28/29, reviews 20/21/22):
  * DQ C1: only regular-season games (game id prefix `002`) whose row status and payload status are a scheduled
    Eastern clock time ("7:30 pm ET") can have a VERIFIED tipoff; PPD/postponed/cancelled/final/TBD or any other
    season type (e.g. `006` NBA Cup final, `005` play-in) -> UNVERIFIED -> never genuine.
  * DQ C2: schema v233-pregame-capture-2 records the team membership (last-log team cross-checked with the Yahoo
    player_identity team, both with their as-of time) and the Yahoo availability status with its as-of time; a
    mismatch or a missing identity -> UNKNOWN TEAM MEMBERSHIP -> LATE OR INVALID. Version-1 records (the 1,795 records
    already in runs/pregame-store) lack these fields; they are read and verified unchanged, never rewritten.
  * DQ #8: every record stores the sha256 of the schedule rows passed to the capture - the upcoming games already
    filtered by the caller, not the extract file (schedule_input_version) - and of its own row.
  * QA F7: GENUINE PREGAME requires the champion model id (A); every other model is SHADOW PREDICTION.
  * Guardian F5: one writer at a time (fcntl.flock on `<store>.lock`, non-blocking: a second writer is refused).

Model values are the V2.3.2 functions (Model A = canonical production.player_value via `models.model_a`; challengers
via `backtest.model_value` / `game_prediction` with already selected parameters). The model date is the Pacific date
of the evidence cutoff: evidence = Final games strictly before that date. Storage reuses the V2.3.2 hash chain
(`snapshots.SnapshotStore.records` verification, same line format and head file); appends re-validate each record.
Outcomes are never observed here: every capture starts as OUTCOME NOT YET OBSERVED.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from app.learning import backtest as bt
from app.learning import models as m
from app.learning import snapshots as snap
from app.learning.dataset import Dataset
from app.learning.freshness import assess as source_assessment

SCHEMA_VERSION = "v233-pregame-capture-2"
LEGACY_SCHEMA_VERSIONS = ("v233-pregame-capture-1",)  # read/verified unchanged; no new appends
MEMBERSHIP_CONFIRMED = "CONFIRMED"
UNKNOWN_TEAM_MEMBERSHIP = "UNKNOWN TEAM MEMBERSHIP"
REGULAR_SEASON_PREFIX = "002"
SCHEDULED_STATUS = re.compile(r"^\s*\d{1,2}:\d{2}\s*[ap]m\s+ET\s*$", re.IGNORECASE)
# Yahoo/ESPN-style abbreviations -> NBA abbreviations (used only to compare a last-log team with the Yahoo team)
TEAM_ALIASES = {"PHO": "PHX", "GS": "GSW", "NY": "NYK", "SA": "SAS", "NO": "NOP", "NOR": "NOP", "UTAH": "UTA",
    "UTH": "UTA", "WSH": "WAS", "BKN": "BKN", "BRK": "BKN", "CHO": "CHA"}
GENUINE_PREGAME = "GENUINE PREGAME"
BACKTEST_REPLAY = snap.BACKTEST_REPLAY
SHADOW_PREDICTION = "SHADOW PREDICTION"
LATE_OR_INVALID = "LATE OR INVALID"
CLASSES = (GENUINE_PREGAME, BACKTEST_REPLAY, SHADOW_PREDICTION, LATE_OR_INVALID)
CHAMPION_ROLE = "champion"
CHALLENGER_ROLE = "challenger"
VERIFIED = "VERIFIED"
UNVERIFIED = "UNVERIFIED"
OUTCOME_PENDING = "PENDING - OUTCOME NOT YET OBSERVED"
FRESHNESS_HOURS = 36  # pre-declared: a source older than this at capture time is reported STALE (not invalid)
EASTERN = ZoneInfo("America/New_York")
PACIFIC = ZoneInfo("America/Los_Angeles")
CHAMPION_MODEL = "A"
SECTION8_FIELDS = ("prediction_id", "model_id", "model_version", "player_id", "nba_game_id", "nba_game_date",
    "scheduled_tipoff", "prediction_created_at", "evidence_cutoff", "source_import_timestamps",
    "expected_fantasy_points", "expected_minutes", "participation_assumption", "uncertainty", "input_version",
    "model_artifact_version")
MODEL_VERSIONS = {"A": m.MODEL_A_VERSION}


class CaptureError(ValueError):
    pass


def _instant(value: Any) -> datetime | None:
    """A timezone-aware instant or None (naive or unparsable timestamps are not instants)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace(" ", "T").replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed if parsed.tzinfo is not None else None


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _clock(text: Any) -> time | None:
    """The time-of-day part of a provider '1900-01-01THH:MM:SSZ' string."""
    if not isinstance(text, str) or "T" not in text:
        return None
    try:
        return time.fromisoformat(text.split("T", 1)[1].replace("Z", "")[:8])
    except ValueError:
        return None


def _scheduled_status(text: Any) -> bool:
    return isinstance(text, str) and bool(SCHEDULED_STATUS.match(text))


def verify_tipoff(payload: Mapping[str, Any] | None, game_date: str, *, game_id: Any = None,
        game_status: Any = None) -> dict[str, Any]:
    """`game_id`/`game_status` (the nba_games row) are checked when given; capture always passes both."""
    reasons: list[str] = []
    if game_id is not None and not str(game_id).startswith(REGULAR_SEASON_PREFIX):
        reasons.append(f"game {game_id} is not a regular-season game (prefix {REGULAR_SEASON_PREFIX} required)")
    if game_status is not None and not _scheduled_status(game_status):
        reasons.append(f"schedule row status {game_status!r} is not a scheduled tipoff time")
    if not payload:
        return {"status": UNVERIFIED, "tipoff_utc": None, "reasons": reasons + ["missing tipoff payload"],
            "derived": None}
    status_text = str(payload.get("gameStatusText") or "")
    if "TBD" in status_text.upper():
        reasons.append("schedule status is TBD")
    elif status_text and not _scheduled_status(status_text):
        reasons.append(f"payload status {status_text!r} is not a scheduled tipoff time (postponed/cancelled/final)")
    date_est = payload.get("gameDateEst")
    clock_est = _clock(payload.get("gameTimeEst"))
    clock_utc = _clock(payload.get("gameTimeUTC"))
    if not date_est or clock_est is None or clock_utc is None:
        reasons.append("missing gameDateEst/gameTimeEst/gameTimeUTC")
        return {"status": UNVERIFIED, "tipoff_utc": None, "reasons": reasons, "derived": None}
    est_day = str(date_est)[:10]
    if est_day != game_date:
        reasons.append(f"gameDateEst {est_day} differs from the game date {game_date}")
    derived = datetime.combine(date.fromisoformat(est_day), clock_est, tzinfo=EASTERN).astimezone(timezone.utc)
    if derived.timetz().replace(tzinfo=None) != clock_utc:
        reasons.append(f"gameTimeUTC {clock_utc} disagrees with the Eastern wall clock ({derived.time()} UTC)")
    full = payload.get("gameDateTimeUTC")
    if full is not None:
        stated = _instant(full)
        if stated is None or stated != derived:
            reasons.append(f"gameDateTimeUTC {full} disagrees with the derived tipoff {_iso(derived)}")
    if reasons:
        return {"status": UNVERIFIED, "tipoff_utc": None, "reasons": reasons, "derived": _iso(derived)}
    return {"status": VERIFIED, "tipoff_utc": _iso(derived), "reasons": [], "derived": _iso(derived),
        "method": "gameDateEst + gameTimeEst localised America/New_York == gameTimeUTC (and gameDateTimeUTC)"}


def source_freshness(sources: Mapping[str, Any], created_at: str, max_age_hours: int = FRESHNESS_HOURS
        ) -> dict[str, Any]:
    created = _instant(created_at)
    stamps = [_instant(v) for v in (sources or {}).values()]
    if not stamps or created is None or any(s is None for s in stamps):
        return {"state": "UNKNOWN", "oldest_age_hours": None, "max_age_hours": max_age_hours}
    oldest = (created - min(stamps)).total_seconds() / 3600
    return {"state": "FRESH" if oldest <= max_age_hours else "STALE", "oldest_age_hours": oldest,
        "max_age_hours": max_age_hours}


def _team(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().upper()
    return TEAM_ALIASES.get(text, text)


def classify(*, role: str, created_at: Any, evidence_cutoff: Any, source_import_timestamps: Mapping[str, Any],
        tipoff: Mapping[str, Any] | None, replay: bool = False, model_id: Any = None,
        team_membership: Mapping[str, Any] | None = None, require_membership: bool = False
        ) -> tuple[str, list[str]]:
    if replay:
        return BACKTEST_REPLAY, []
    reasons: list[str] = []
    if require_membership:
        tm = team_membership or {}
        if tm.get("status") != MEMBERSHIP_CONFIRMED:
            reasons.append(UNKNOWN_TEAM_MEMBERSHIP + ": " + "; ".join(tm.get("reasons") or ["not confirmed"]))
        elif _team(tm.get("last_log_team")) is None or _team(tm.get("last_log_team")) != _team(tm.get("yahoo_team")):
            reasons.append(UNKNOWN_TEAM_MEMBERSHIP + ": last-log team and Yahoo team disagree")
    created, cutoff = _instant(created_at), _instant(evidence_cutoff)
    if created is None:
        reasons.append("prediction_created_at is missing or has no timezone")
    if cutoff is None:
        reasons.append("evidence_cutoff is missing or has no timezone")
    if not source_import_timestamps:
        reasons.append("no source import timestamps: source timing unverified")
    for name, value in sorted((source_import_timestamps or {}).items()):
        stamp = _instant(value)
        if stamp is None:
            reasons.append(f"source {name} import timestamp missing or without timezone")
        elif cutoff is not None and stamp > cutoff:
            reasons.append(f"source {name} imported {value} after the evidence cutoff")
    if created is not None and cutoff is not None and cutoff > created:
        reasons.append("evidence_cutoff is later than prediction_created_at")
    if not tipoff or tipoff.get("status") != VERIFIED or not tipoff.get("tipoff_utc"):
        reasons.append("scheduled tipoff unverified: " + "; ".join((tipoff or {}).get("reasons") or ["missing"]))
    elif created is not None and not created < _instant(tipoff["tipoff_utc"]):
        reasons.append("prediction_created_at is not before the scheduled tipoff")
    if reasons:
        return LATE_OR_INVALID, reasons
    genuine = role == CHAMPION_ROLE and model_id is not None and str(model_id) == CHAMPION_MODEL
    return (GENUINE_PREGAME if genuine else SHADOW_PREDICTION), []


def classify_existing(record: Mapping[str, Any]) -> str:
    """Class of an already-written record: V2.3.2 snapshots of kind BACKTEST REPLAY (or carrying
    replay_created_at) are replays forever; V2.3.3 records are re-derived from their own fields."""
    if record.get("kind") == BACKTEST_REPLAY or record.get("replay_created_at") or \
            record.get("classification") == BACKTEST_REPLAY:
        return BACKTEST_REPLAY
    return classify(role=record.get("role", ""), created_at=record.get("prediction_created_at"),
        evidence_cutoff=record.get("evidence_cutoff"),
        source_import_timestamps=record.get("source_import_timestamps") or {},
        tipoff=record.get("tipoff_verification"), model_id=record.get("model_id"),
        team_membership=record.get("team_membership"),
        require_membership=record.get("schema_version") not in LEGACY_SCHEMA_VERSIONS)[0]


def reclassify(record: Mapping[str, Any], new_class: str) -> dict[str, Any]:
    """Only a re-derivation that yields the same class is accepted; replays are never converted."""
    current = classify_existing(record)
    if current == BACKTEST_REPLAY and new_class != BACKTEST_REPLAY:
        raise CaptureError("a BACKTEST REPLAY record can never be reclassified")
    if new_class != current:
        raise CaptureError(f"record classification is derived from its timestamps ({current}), not assigned")
    return dict(record)


def prediction_identity(record: Mapping[str, Any]) -> str:
    identity = [record["model_id"], record["model_version"], record["model_artifact_version"], record["player_id"],
        record["nba_game_id"], record["prediction_created_at"], record["evidence_cutoff"]]
    return hashlib.sha256(snap._canonical(identity)).hexdigest()[:32]


def idempotency_key(record: Mapping[str, Any]) -> str:
    """Same model, artifact, player, game, evidence cutoff and input version = the same forecast (a re-run)."""
    key = [record["model_id"], record["model_version"], record["model_artifact_version"], record["player_id"],
        record["nba_game_id"], record["evidence_cutoff"], record["input_version"]]
    return hashlib.sha256(snap._canonical(key)).hexdigest()[:32]


def _pacific_date(value: str) -> date:
    instant = _instant(value)
    if instant is None:
        raise CaptureError(f"timestamp without timezone: {value}")
    return instant.astimezone(PACIFIC).date()


def _residual_interval(residuals: Mapping[str, Sequence[float]] | None, model: str, games: int):
    if not residuals:
        return None
    source = residuals.get(f"{model}:{m.games_bucket(games)}") or residuals.get(f"{model}:*")
    return list(m.residual_interval(source)) if source else None


def capture_predictions(ds: Dataset, schedule: Iterable[Mapping[str, Any]], *, created_at: str, evidence_cutoff: str,
        models: Sequence[str] = ("A",), selected: Mapping[str, Any] | None = None,
        residuals: Mapping[str, Sequence[float]] | None = None, global_sources: Mapping[str, str] | None = None,
        artifact_versions: Mapping[str, str] | None = None, membership: Mapping[str, Mapping[str, Any]] | None = None,
        team_abbrev: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """One record per (model, player, upcoming game) for players whose last team plays the game and who have a value.

    `schedule` rows: game_id, game_date, game_status, home_team_id, away_team_id, imported_at, tipoff_payload.
    `membership` (Fix Round 1, DQ C2): nba player id -> {team, as_of, status, status_as_of, source} read from the Yahoo
    player_identity / league players extract; `team_abbrev` maps an NBA team id to its abbreviation for the
    cross-check (synthetic fixtures compare ids directly). Without a membership row a record is never genuine."""
    if _instant(created_at) is None or _instant(evidence_cutoff) is None:
        raise CaptureError("created_at and evidence_cutoff must be timezone-aware instants")
    schedule = list(schedule)
    schedule_version = "sha256:" + hashlib.sha256(_canonical_any(sorted(
        (dict(g) for g in schedule), key=lambda g: str(g.get("game_id"))))).hexdigest()
    model_day = _pacific_date(evidence_cutoff)
    if any(name != CHAMPION_MODEL for name in models) and selected is None:
        raise CaptureError("challenger capture needs the already selected parameters (no tuning at capture time)")
    factors = m.opponent_factors(ds, model_day) if "E" in models else {}
    all_logs_import = max((r.imported_at for r in ds.rows if r.game_date < model_day and r.imported_at), default=None)
    out: list[dict[str, Any]] = []
    for game in sorted(schedule, key=lambda g: (str(g["game_date"]), str(g["game_id"]))):
        game_day = date.fromisoformat(str(game["game_date"])[:10])
        if game_day < model_day:
            raise CaptureError(f"game {game['game_id']} on {game_day} is inside the evidence period "
                f"(evidence through {model_day - timedelta(days=1)})")
        tipoff = verify_tipoff(game.get("tipoff_payload"), game_day.isoformat(), game_id=game.get("game_id"),
            game_status=game.get("game_status", ""))
        game_row_sha = hashlib.sha256(_canonical_any(dict(game))).hexdigest()
        teams = (game.get("home_team_id"), game.get("away_team_id"))
        for player in sorted(ds.by_player):
            hist = m.history(ds, player, model_day)
            if not hist or hist[-1].team_id not in teams:
                continue
            team = hist[-1].team_id
            a = m.model_a(ds, player, model_day)
            if a.value is None:
                continue  # production gives this player no value: nothing to forecast
            opponent = teams[1] if team == teams[0] else teams[0]
            participation = m.participation_rate(ds, player, model_day)
            prior = ds.prior.get(player)
            log_stamps = [r.imported_at for r in hist if r.imported_at is not None]
            team_membership, availability, member_sources = _membership(membership, player, team, hist[-1],
                team_abbrev)
            for model in models:
                role = CHAMPION_ROLE if model == CHAMPION_MODEL else CHALLENGER_ROLE
                minutes, minutes_reason = None, "Model A has no minutes output (expected minutes not produced)"
                if model == "A":
                    value = a.value
                else:
                    base = bt.model_value(ds, selected, model, player, model_day)
                    value = bt.game_prediction(model, base, m.opponent_factor(factors, opponent), selected)
                    key = selected["E_base_key"] if model == "E" else selected[model]
                    if key[0] == "D":
                        prior_mpg = prior.mpg if prior is not None and prior.fpg is not None else None
                        prior_fpm = prior.fp_per_minute if prior is not None else None
                        minutes = m.model_d(hist, model_day, key[1], key[2], key[3], key[4], prior_mpg, prior_fpm)[1]
                        minutes_reason = "minutes component of the D projection (pseudo-count shrinkage)"
                    else:
                        minutes_reason = f"Model {model} has no minutes output (expected minutes not produced)"
                if value is None:
                    continue
                sources: dict[str, str] = {}
                if log_stamps:
                    sources["player_game_logs"] = _iso(max(log_stamps))
                if model == "E" and all_logs_import is not None:
                    sources["player_game_logs_all_teams"] = _iso(all_logs_import)
                if prior is not None and prior.imported_at is not None:
                    sources["nba_player_season_stats"] = _iso(prior.imported_at)
                if game.get("imported_at"):
                    stamp = _instant(game["imported_at"])
                    sources["nba_games"] = _iso(stamp) if stamp else str(game["imported_at"])
                for name, value_ in (global_sources or {}).items():
                    sources[name] = value_
                sources.update(member_sources)
                kind, reasons = classify(role=role, created_at=created_at, evidence_cutoff=evidence_cutoff,
                    source_import_timestamps=sources, tipoff=tipoff, model_id=model,
                    team_membership=team_membership, require_membership=True)
                version = MODEL_VERSIONS.get(model, f"v232-model-{model}")
                artifact = (artifact_versions or {}).get(model) or (f"{model}:" + json.dumps(
                    {} if model == "A" else {"key": list(selected["E_base_key"] if model == "E" else selected[model]),
                        **({"s": selected["E_s"]} if model == "E" else {})}, sort_keys=True))
                record = {"schema_version": SCHEMA_VERSION, "model_id": model, "model_version": version,
                    "role": role, "player_id": player, "team_id": team, "opponent_id": opponent,
                    "home": team == game.get("home_team_id"), "nba_game_id": str(game["game_id"]),
                    "nba_game_date": game_day.isoformat(), "scheduled_tipoff": tipoff["tipoff_utc"],
                    "tipoff_verification": tipoff, "prediction_created_at": created_at,
                    "prediction_created_pacific": _instant(created_at).astimezone(PACIFIC).isoformat(),
                    "evidence_cutoff": evidence_cutoff, "model_date": model_day.isoformat(),
                    "evidence_through": (model_day - timedelta(days=1)).isoformat(),
                    "source_import_timestamps": dict(sorted(sources.items())),
                    # V2.3.3.1 Phase A: verified import-run times only (row-change times rejected); the V2.3.3
                    # oldest-stamp rule is kept alongside for comparison and for the records already written.
                    "source_freshness": source_assessment(sources, created_at),
                    "source_freshness_legacy": source_freshness(sources, created_at),
                    "expected_fantasy_points": float(value), "expected_minutes": minutes,
                    "expected_minutes_reason": minutes_reason,
                    "participation_assumption": {"included_in_expected_points": False,
                        "basis": "conditional on appearing (production estimate); participation is separate",
                        "recent_appearance_rate": participation.rate, "team_games": participation.team_games,
                        "note": "frequency over the last 14 days, not an injury probability"},
                    "uncertainty": {"interval80_residual": _residual_interval(residuals, model, a.current_games),
                        "current_games": a.current_games, "games_bucket": m.games_bucket(a.current_games),
                        "method": "empirical 10th/90th residual quantiles of past replay windows (04a)"},
                    "input_version": ds.input_version, "model_artifact_version": artifact,
                    "classification": kind, "classification_reasons": reasons,
                    "team_membership": team_membership, "availability": availability,
                    "schedule_input_version": schedule_version, "schedule_row_sha256": game_row_sha,
                    "outcome_status": OUTCOME_PENDING}
                record["prediction_id"] = prediction_identity(record)
                record["idempotency_key"] = idempotency_key(record)
                out.append(record)
    return out


def _canonical_any(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
        default=str).encode()


def _membership(membership: Mapping[str, Mapping[str, Any]] | None, player: str, team: Any, last_log: Any,
        team_abbrev: Mapping[str, str] | None) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Team membership + Yahoo availability for one player (DQ C2). Never guesses: missing -> UNKNOWN."""
    row = (membership or {}).get(player)
    last_team = (team_abbrev or {}).get(str(team), team)
    tm: dict[str, Any] = {"status": UNKNOWN_TEAM_MEMBERSHIP, "last_log_team_id": team, "last_log_team": last_team,
        "last_log_game_date": last_log.game_date.isoformat() if getattr(last_log, "game_date", None) else None,
        "yahoo_team": None, "yahoo_team_as_of": None, "source": None, "reasons": []}
    availability: dict[str, Any] = {"yahoo_status": None, "as_of": None, "source": None}
    sources: dict[str, str] = {}
    if row is None:
        tm["reasons"].append("no Yahoo player_identity row for this NBA player id")
        return tm, availability, sources
    tm.update({"yahoo_team": row.get("team"), "yahoo_team_as_of": row.get("as_of"), "source": row.get("source")})
    availability.update({"yahoo_status": row.get("status"), "as_of": row.get("status_as_of"),
        "source": row.get("source")})
    for name, stamp in (("player_identity", row.get("as_of")), ("yahoo_player_status", row.get("status_as_of"))):
        if stamp is None:  # e.g. not in this league's Yahoo pool: recorded as absent, never invented
            availability.setdefault("missing", []).append(name)
            continue
        parsed = _instant(stamp)
        sources[name] = _iso(parsed) if parsed else str(stamp)
    if _team(row.get("team")) is None:
        tm["reasons"].append("Yahoo player_identity has no team")
    elif _team(last_team) != _team(row.get("team")):
        tm["reasons"].append(f"last-log team {last_team} differs from the Yahoo team {row.get('team')}")
    else:
        tm["status"] = MEMBERSHIP_CONFIRMED
    return tm, availability, sources


def validate_record(record: Mapping[str, Any]) -> None:
    missing = [key for key in SECTION8_FIELDS if key not in record]
    if missing:
        raise CaptureError(f"capture record missing section-8 fields: {missing}")
    version = record.get("schema_version")
    if version != SCHEMA_VERSION and version not in LEGACY_SCHEMA_VERSIONS:
        raise CaptureError(f"unknown capture schema {version!r}")
    if version == SCHEMA_VERSION:
        absent = [k for k in ("team_membership", "availability", "schedule_input_version") if k not in record]
        if absent:
            raise CaptureError(f"capture record missing Fix Round 1 fields: {absent}")
    if record.get("classification") not in CLASSES or record["classification"] == BACKTEST_REPLAY:
        raise CaptureError("capture records are GENUINE PREGAME, SHADOW PREDICTION or LATE OR INVALID")
    if record["prediction_id"] != prediction_identity(record):
        raise CaptureError("prediction_id does not match the record identity")
    if record.get("idempotency_key") != idempotency_key(record):
        raise CaptureError("idempotency_key does not match the record")
    derived = classify_existing(record)
    if derived != record["classification"]:
        raise CaptureError(f"record labelled {record['classification']} but its timestamps give {derived}")
    if record.get("outcome_status") != OUTCOME_PENDING:
        raise CaptureError("a capture record is written before any outcome is observed")


class CaptureStore(snap.SnapshotStore):
    """The V2.3.2 append-only hash-chained JSONL (same verification), with V2.3.3 record validation, prediction-id
    immutability and idempotency-key duplicate prevention."""

    @property
    def lock_path(self) -> Path:
        return self.path.with_name(self.path.name + ".lock")

    def append_many(self, records: list[Mapping[str, Any]]) -> list[dict[str, Any]]:  # type: ignore[override]
        """Single writer (Guardian F5): a non-blocking exclusive flock on `<store>.lock` is held for the whole
        verify -> validate -> append -> head replace sequence; a concurrent writer is refused, never queued."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock_path, "a") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise CaptureError(f"capture store lock {self.lock_path.name} is held by another writer") from exc
            try:
                return self._append_locked(records)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _append_locked(self, records: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        ids: set[str] = set()
        keys: set[str] = set()
        count, previous = 0, snap.GENESIS
        for existing in self.records():
            ids.add(existing["prediction_id"])
            keys.add(existing.get("idempotency_key", ""))
            count += 1
            previous = hashlib.sha256(snap._canonical(existing)).hexdigest()
        written, lines = [], []
        for record in records:
            validate_record(record)
            if record.get("schema_version") != SCHEMA_VERSION:
                raise CaptureError("new captures are written with the current schema only")
            if record["prediction_id"] in ids:
                raise CaptureError(f"prediction {record['prediction_id']} already exists: records are immutable")
            if record["idempotency_key"] in keys:
                raise CaptureError(f"duplicate forecast {record['idempotency_key']} (same model, player, game, "
                    "evidence cutoff and input version)")
            ids.add(record["prediction_id"])
            keys.add(record["idempotency_key"])
            count += 1
            row = {**record, "sequence": count, "prev_record_sha256": previous}
            previous = hashlib.sha256(snap._canonical(row)).hexdigest()
            written.append(row)
            lines.append(json.dumps({"record": row, "sha256": previous}, sort_keys=True,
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
        return written


def summarize_capture(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    records = list(records)
    by_class: dict[str, int] = {}
    by_model: dict[str, dict[str, int]] = {}
    for r in records:
        by_class[r["classification"]] = by_class.get(r["classification"], 0) + 1
        by_model.setdefault(r["model_id"], {}).setdefault(r["classification"], 0)
        by_model[r["model_id"]][r["classification"]] += 1
    tipoffs = sorted({r["scheduled_tipoff"] for r in records if r.get("scheduled_tipoff")})
    return {"records": len(records), "by_class": dict(sorted(by_class.items())),
        "by_model": {k: dict(sorted(v.items())) for k, v in sorted(by_model.items())},
        "genuine_pregame": by_class.get(GENUINE_PREGAME, 0), "games": len({r["nba_game_id"] for r in records}),
        "earliest_tipoff": tipoffs[0] if tipoffs else None, "latest_tipoff": tipoffs[-1] if tipoffs else None,
        "created_at": sorted({r["prediction_created_at"] for r in records}),
        "outcome_status": sorted({r["outcome_status"] for r in records})}
