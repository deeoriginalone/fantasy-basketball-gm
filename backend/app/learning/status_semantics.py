"""V2.3.3.1 Phase B - Yahoo status semantics for a pregame capture (owner prompt section 7).

There is no second status policy here. Every observation is interpreted by the canonical Waiver Center interpreter
(`app.services.draft.player_status.interpret_yahoo_status`) with the same inputs the Waiver Center builds:
observation freshness from the canonical 24 h rule, identity resolution from the canonical
`waivers.service.identity_mapping`, and league-roster completeness from the canonical `players.service`
roster rule. This module only maps the canonical reason to the owner's evidence classes and records the source and
the import-run time. A missing status field is never "healthy" (health_claim is always False).

  EXPLICIT_DESIGNATION                -> EXPLICIT STATUS
  NO_CURRENT_YAHOO_DESIGNATION        -> VERIFIED NO DESIGNATION   (every canonical condition held)
  STALE_PLAYER_POOL_IMPORT            -> STALE STATUS EVIDENCE
  UNRECOGNIZED_NONBLANK               -> UNRECOGNIZED STATUS
  MAPPING_ISSUE / unresolved identity -> UNVERIFIED IDENTITY       (takes precedence, also over an explicit status)
  any other reason                    -> MISSING STATUS EVIDENCE
An observation imported after the assessment instant cannot describe it and is treated as absent (MISSING).
An observation that carries a league_key other than the expected league (default the project league 478.l.50505)
is not evidence for this league and is treated as absent (MISSING) - V2.3.3.1 Fix Round 1, QA-L1. Observations
without a league_key (the read-only extract rows, league-filtered in the extract SQL) are unaffected.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any, Iterable, Mapping

from app.features.players.normalization import _player_id
from app.features.players.service import roster_data_status
from app.features.waivers.contracts import RESOLVED_IDENTITY_STATES
from app.features.waivers.production import freshness as canonical_freshness
from app.features.waivers.service import identity_mapping
from app.learning.dataset import LEAGUE_KEY
from app.services.draft.player_status import interpret_yahoo_status
from app.services.nba.player_importer import _name_key

POLICY_VERSION = "v2331-status-semantics-1"
EXPLICIT_STATUS = "EXPLICIT STATUS"
VERIFIED_NO_DESIGNATION = "VERIFIED NO DESIGNATION"
MISSING_STATUS_EVIDENCE = "MISSING STATUS EVIDENCE"
STALE_STATUS_EVIDENCE = "STALE STATUS EVIDENCE"
UNRECOGNIZED_STATUS = "UNRECOGNIZED STATUS"
UNVERIFIED_IDENTITY = "UNVERIFIED IDENTITY"
CLASSES = (EXPLICIT_STATUS, VERIFIED_NO_DESIGNATION, MISSING_STATUS_EVIDENCE, STALE_STATUS_EVIDENCE,
    UNRECOGNIZED_STATUS, UNVERIFIED_IDENTITY)
SOURCE = "Yahoo players (league player pool) import - players.source_payload, players.imported_at"

_BY_REASON = {
    "EXPLICIT_DESIGNATION": EXPLICIT_STATUS,
    "NO_CURRENT_YAHOO_DESIGNATION": VERIFIED_NO_DESIGNATION,
    "STALE_PLAYER_POOL_IMPORT": STALE_STATUS_EVIDENCE,
    "UNRECOGNIZED_NONBLANK": UNRECOGNIZED_STATUS,
    "MAPPING_ISSUE": UNVERIFIED_IDENTITY,
}


def _instant(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _mapping(identity: Mapping[str, Any], nba_players: Iterable[Mapping[str, Any]], abbreviations: Mapping[str, str],
        yahoo_team: str | None) -> tuple[str, str]:
    """Canonical identity mapping (waivers.service.identity_mapping) on plain extract rows."""
    rows = [SimpleNamespace(nba_player_id=_text(row.get("nba_player_id")), player_name=row.get("player_name") or "",
        team_id=_text(row.get("team_id")), team_abbreviation=_text(row.get("team_abbreviation"))) for row in nba_players]
    by_name: dict[str, list[Any]] = {}
    for row in rows:
        by_name.setdefault(_name_key(row.player_name), []).append(row)
    nba_id = _text(identity.get("nba_player_id"))
    nba_player = next((row for row in rows if nba_id and row.nba_player_id == nba_id), None)
    ident = SimpleNamespace(player_name=identity.get("player_name") or "", nba_player_id=nba_id,
        team=_text(identity.get("team")))
    state, reason, _ = identity_mapping(ident, nba_player, by_name, dict(abbreviations), yahoo_team)
    return state, reason


def assess_status(observation: Mapping[str, Any] | None, *, identity: Mapping[str, Any],
        nba_players: Iterable[Mapping[str, Any]], abbreviations: Mapping[str, str], assessed_at: Any,
        rosters_complete: bool, league_key: str = LEAGUE_KEY) -> dict[str, Any]:
    """Owner evidence class of one player's Yahoo status at `assessed_at`, through the canonical interpreter."""
    at = _instant(assessed_at)
    if at is None:
        raise ValueError("assessed_at must be a timezone-aware instant")
    note = None
    payload: Mapping[str, Any] = {}
    imported_at = None
    present = observation is not None and isinstance(observation.get("payload"), Mapping)
    if present:
        payload = observation["payload"]
        imported_at = _instant(observation.get("imported_at"))
        observed_league = observation.get("league_key")
        if observed_league is not None and observed_league != league_key:
            present, payload, imported_at = False, {}, None
            note = f"observation is for league {observed_league!r}, not {league_key!r} - not evidence for this league"
        elif imported_at is not None and imported_at > at:
            present, payload, note = False, {}, "observation imported after the assessment instant - not evidence for it"
    observation_fresh = present and imported_at is not None and canonical_freshness(imported_at, at) == "available"
    yahoo_team = _text(payload.get("editorial_team_abbr")) or _text(identity.get("team"))
    yahoo_team = yahoo_team.upper() if yahoo_team else None
    mapping_state, mapping_reason = _mapping(identity, nba_players, abbreviations, yahoo_team)
    identity_id = _text(identity.get("yahoo_player_id"))
    canonical = interpret_yahoo_status(payload, identity_yahoo_player_id=identity_id,
        identity_status=identity.get("status"), player_pool_observation=present, observation_fresh=observation_fresh,
        identity_resolved=mapping_state in RESOLVED_IDENTITY_STATES,
        mapping_conflict=mapping_state == "TEAM_CHANGE_SUPPORTED", rosters_complete=bool(rosters_complete))
    record_id = _player_id(dict(payload)) if present else None
    if present and (mapping_state not in RESOLVED_IDENTITY_STATES or record_id != identity_id):
        klass = UNVERIFIED_IDENTITY
        reason = (f"Yahoo record id {record_id} does not match identity {identity_id}" if record_id != identity_id
            else f"identity mapping {mapping_state}: {mapping_reason}")
    else:
        klass = _BY_REASON.get(canonical.reason, MISSING_STATUS_EVIDENCE)
        reason = note or f"canonical reason {canonical.reason}"
    return {"policy_version": POLICY_VERSION, "class": klass, "status": canonical.status,
        "canonical": {"field_state": canonical.field_state, "decision_state": canonical.decision_state,
            "reason": canonical.reason, "status": canonical.status, "raw_status": canonical.raw_status},
        "identity_mapping": {"state": mapping_state, "reason": mapping_reason},
        "as_of": imported_at.isoformat() if imported_at is not None and present else None,
        "source": SOURCE, "health_claim": False, "reason": reason}


def rosters_current(*, league_imported_at: Any, settings_imported_at: Any, teams: Iterable[Mapping[str, Any]],
        rosters: Mapping[str, Any], at: Any) -> tuple[bool, dict[str, Any]]:
    """Canonical league-roster completeness (Waiver Center `all_rosters_ready`): every league team has a roster
    snapshot that is not older than the league/team/settings imports and is within 24 h of `at`."""
    when = _instant(at)
    league_at = _instant(league_imported_at)
    settings_at = _instant(settings_imported_at)
    states: dict[str, str] = {}
    for team in teams:
        key = str(team.get("team_key"))
        roster_at = _instant(rosters.get(key))
        team_at = _instant(team.get("imported_at"))
        if roster_at is None:
            states[key] = "missing"
            continue
        if when is None or league_at is None or team_at is None:
            states[key] = "unverified"
            continue
        owner = SimpleNamespace(imported_at=team_at, league=SimpleNamespace(imported_at=league_at,
            settings=SimpleNamespace(imported_at=settings_at) if settings_at is not None else None))
        current = (roster_data_status(owner, SimpleNamespace(imported_at=roster_at)) == "available"
            and canonical_freshness(roster_at, when) == "available")
        states[key] = "current" if current else "stale"
    values = list(states.values())
    detail = {"teams": len(values), "current": values.count("current"), "stale": values.count("stale"),
        "missing": values.count("missing"), "unverified": values.count("unverified"), "states": states}
    return bool(values) and detail["current"] == len(values), detail
