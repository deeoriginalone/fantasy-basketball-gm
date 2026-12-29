"""V2.3.3.1 Phase A - source freshness of a pregame capture from verified import-run times (owner prompt section 6).

The V2.3.3 rule (`capture.source_freshness`, 36 h, kept unchanged for the records already written) took the OLDEST of
all stamps. One of them, `player_identity.updated_at`, is the time a player row last changed
(`onupdate=func.now()`), not when Yahoo was last synchronised, so 327 of 359 genuine records were labelled STALE.

This module accepts only registered import-run stamps (one instant set by the importer for a whole import run).
A row-change time is listed but REJECTED (never used). Game dates, prediction time, file modification time and
the current time are not sources. A required source without a verified stamp is SOURCE FRESHNESS UNVERIFIED -
nothing is substituted. Thresholds are the canonical Waiver Center ones (Yahoo 24 h, NBA 7 days, refresh.py) and
the comparison is the canonical `production.freshness` (stale only when now > as_of + threshold).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from app.features.waivers.production import freshness as canonical_freshness

POLICY_VERSION = "v2331-source-freshness-1"
FRESH = "FRESH"
STALE = "STALE"
UNVERIFIED = "SOURCE FRESHNESS UNVERIFIED"
REJECTED = "REJECTED - ROW CHANGE TIME, NOT A SYNC TIME"
IMPORT_RUN = "IMPORT RUN"
ROW_CHANGE = "ROW CHANGE"
YAHOO = "YAHOO"
NBA = "NBA"
# Days of the canonical thresholds (app.features.waivers.refresh: YAHOO_FRESH = 24 h, NBA_FRESH = 7 days). Not
# imported from refresh.py because that module pulls the provider clients; a test asserts the values are equal.
THRESHOLD_DAYS = {YAHOO: 1, NBA: 7}

# name -> (kind, family, what the stamp is)
SOURCE_REGISTRY: dict[str, tuple[str, str, str]] = {
    "league_settings": (IMPORT_RUN, YAHOO, "league_settings.imported_at - set by the Yahoo league/settings import"),
    "yahoo_player_status": (IMPORT_RUN, YAHOO, "players.imported_at - one instant per Yahoo player-pool import run"),
    "rosters": (IMPORT_RUN, YAHOO, "rosters.imported_at - set by the Yahoo roster import"),
    "nba_games": (IMPORT_RUN, NBA, "nba_games.imported_at - set by the NBA schedule import"),
    "player_game_logs": (IMPORT_RUN, NBA, "player_game_logs.imported_at (latest of the player's logs)"),
    "player_game_logs_all_teams": (IMPORT_RUN, NBA, "player_game_logs.imported_at (latest of all logs)"),
    "nba_player_season_stats": (IMPORT_RUN, NBA, "nba_player_season_stats.imported_at (prior-season stats)"),
    "player_identity": (ROW_CHANGE, YAHOO, "player_identity.updated_at - last change of the identity row "
        "(onupdate=now()); NOT a Yahoo synchronisation time"),
}
# Sources every Model A capture depends on. Prior-season stats are optional (51 store-2 records have none).
REQUIRED_SOURCES = ("league_settings", "yahoo_player_status", "nba_games", "player_game_logs")


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def assess(sources: Mapping[str, Any] | None, assessed_at: Any) -> dict[str, Any]:
    """Freshness of one capture's sources at `assessed_at` (the prediction creation instant)."""
    sources = dict(sources or {})
    at = _instant(assessed_at)
    entries: dict[str, dict[str, Any]] = {}
    reasons: list[str] = []
    if at is None:
        reasons.append("assessment instant is missing or has no timezone")
    for name in sorted(sources):
        raw = sources[name]
        kind, family, basis = SOURCE_REGISTRY.get(name, (None, None, None))
        entry: dict[str, Any] = {"as_of": raw if isinstance(raw, str) else None, "kind": kind, "family": family,
            "basis": basis, "threshold_hours": None, "age_hours": None, "state": UNVERIFIED, "reason": None}
        if kind is None:
            entry["reason"] = "not a registered source-synchronisation timestamp"
            reasons.append(f"{name}: unregistered timestamp")
        elif kind == ROW_CHANGE:
            entry["state"], entry["reason"] = REJECTED, "row-change time: not used to judge freshness"
        else:
            entry["threshold_hours"] = THRESHOLD_DAYS[family] * 24
            stamp = _instant(raw)
            if stamp is None:
                entry["reason"] = "sync time missing, unparseable or without timezone"
                reasons.append(f"{name}: sync time not verifiable")
            elif at is None:
                entry["reason"] = "no assessment instant"
            elif stamp > at:
                entry["reason"] = "sync time is after the assessment instant"
                reasons.append(f"{name}: sync time after the assessment instant")
            else:
                entry["age_hours"] = (at - stamp).total_seconds() / 3600
                state = canonical_freshness(stamp, at, THRESHOLD_DAYS[family])
                entry["state"] = FRESH if state == "available" else STALE
        entries[name] = entry
    missing = [name for name in REQUIRED_SOURCES if name not in entries]
    for name in missing:
        reasons.append(f"{name}: required source has no sync time")
    used = [e for e in entries.values() if e["state"] != REJECTED]
    if missing or at is None or any(e["state"] == UNVERIFIED for e in used):
        state = UNVERIFIED
    elif any(e["state"] == STALE for e in used):
        state = STALE
    else:
        state = FRESH
    return {"policy_version": POLICY_VERSION, "state": state, "assessed_at": assessed_at,
        "sources": entries, "missing_required": missing, "reasons": reasons,
        "rejected": sorted(n for n, e in entries.items() if e["state"] == REJECTED),
        "rule": "registered import-run times only; Yahoo 24 h / NBA 7 days (canonical waiver thresholds); "
            "stale only when assessed_at > as_of + threshold; row-change times rejected"}


__all__ = ["assess", "POLICY_VERSION", "FRESH", "STALE", "UNVERIFIED", "REJECTED", "REQUIRED_SOURCES",
    "SOURCE_REGISTRY", "THRESHOLD_DAYS"]
