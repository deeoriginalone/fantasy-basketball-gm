"""V2.2.1 bounded, read-only, in-process cache of the waiver `load_context` result (PERF-03..PERF-05).

One Daily Matchup page load issues several heavy reads (transactions, board, replacements, lineup) that each rebuilt
the same ~4 s context. This cache lets them share one build, under these rules:

* Key: league, team, mode, Pacific date, MODEL_VERSION, validated waiver weights and a DATA FINGERPRINT queried on
  every request: (row count, sum of row xmin) for every table `load_context` reads. Any committed insert, update or
  delete in those tables changes the fingerprint, so a new import always misses.
* Off switch: FBGM_WAIVER_CONTEXT_CACHE=0 / false / off makes every read build its own context (no fingerprint query,
  no store, no hit); default enabled.
* Bypassed while an in-process waiver refresh job is active; an entry is stored only when the fingerprint did not
  change during the build and no refresh ran.
* Never stores failures (exceptions propagate before `put`), undetermined capacity or BLOCKED eligibility.
* TTL <= 120 s, at most MAX_ENTRIES entries (LRU eviction).
* Freshness: every "available" freshness label computed during the build records when it would turn stale; an entry
  is never reused past the earliest such instant, so stale evidence is never presented as fresh. Date-based logic is
  covered by the Pacific date in the key.
* Immutable to callers: entries are pickled bytes; every hit unpickles an independent copy. `ctx.now` is the current
  request's `now`, `ctx.league` is re-read from the request's session and `ctx.memo` is a new dict.

Known limits (documented in implementation-notes.md): the fingerprint is per table, not per league (a write for any
league misses every entry; correct, only less effective); xmin sums could in theory collide after an equal-count
insert+delete with identical xmin totals; and a "Waiver model" evidence `generated_at` reflects the request, while the
underlying rows may have been read up to TTL_SECONDS earlier.
"""

from __future__ import annotations

import os
import pickle
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Hashable

from sqlalchemy import text

TTL_SECONDS = 90
MAX_ENTRIES = 4
# Guardian fix 2: operational off switch. Read on every request (no restart needed for tests; a container restart
# applies a changed environment). Default enabled; "0", "false" or "off" (any case, surrounding spaces ignored) disable.
ENV_FLAG = "FBGM_WAIVER_CONTEXT_CACHE"
_DISABLED_VALUES = frozenset({"0", "false", "off"})


def enabled() -> bool:
    return os.environ.get(ENV_FLAG, "").strip().lower() not in _DISABLED_VALUES
FINGERPRINT_TABLES = (
    "leagues", "league_settings", "teams", "fantasy_teams", "rosters", "players", "player_identity", "nba_teams",
    "players_nba", "nba_player_season_stats", "nba_games", "player_game_logs", "player_schedule",
)
FINGERPRINT_SQL = text(" UNION ALL ".join(
    f"SELECT '{table}' AS t, count(*) AS n, coalesce(sum(xmin::text::bigint), 0) AS x FROM {table}"
    for table in FINGERPRINT_TABLES
))


@dataclass
class Entry:
    payload: bytes
    stored_at: datetime
    valid_until: datetime | None


class ContextCache:
    def __init__(self, ttl_seconds: int = TTL_SECONDS, max_entries: int = MAX_ENTRIES):
        self.ttl = timedelta(seconds=ttl_seconds)
        self.max_entries = max_entries
        self._entries: OrderedDict[Hashable, Entry] = OrderedDict()
        self._lock = threading.Lock()
        self.stats = {"hits": 0, "misses": 0, "stores": 0, "bypasses": 0}

    def __len__(self) -> int:
        return len(self._entries)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            for key in self.stats:
                self.stats[key] = 0

    def bypass(self) -> None:
        """Count a read that skipped the cache (refresh active); under the lock like every other counter."""
        with self._lock:
            self.stats["bypasses"] += 1

    def get(self, key: Hashable, *, now: datetime) -> bytes | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and (now - entry.stored_at > self.ttl or now < entry.stored_at
                    or (entry.valid_until is not None and now > entry.valid_until)):
                del self._entries[key]
                entry = None
            if entry is None:
                self.stats["misses"] += 1
                return None
            self._entries.move_to_end(key)
            self.stats["hits"] += 1
            return entry.payload

    def put(self, key: Hashable, payload: bytes, *, stored_at: datetime, valid_until: datetime | None) -> None:
        with self._lock:
            self._entries[key] = Entry(payload, stored_at, valid_until)
            self._entries.move_to_end(key)
            self.stats["stores"] += 1
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)


CACHE = ContextCache()


def cacheable(ctx: Any) -> bool:
    """Only determined, non-BLOCKED contexts are stored (failures never reach this point)."""
    capacity = getattr(ctx, "roster_capacity", None)
    if capacity is None or getattr(capacity, "transaction_shape", "UNDETERMINED") == "UNDETERMINED":
        return False
    eligibility = getattr(capacity, "transaction_eligibility", None)
    return eligibility is not None and getattr(eligibility, "state", "BLOCKED") != "BLOCKED"


def refresh_active() -> bool:
    """True while the in-process waiver refresh job runs (lazy import: refresh imports the service)."""
    try:
        from app.features.waivers.refresh import refresh_coordinator
    except Exception:  # pragma: no cover - defensive: an import problem disables caching, never serves stale data
        return True
    job = getattr(refresh_coordinator, "_job", None)
    return bool(job is not None and getattr(job, "active", False))


async def fingerprint(session: Any) -> tuple:
    rows = (await session.execute(FINGERPRINT_SQL)).all()
    return tuple(sorted((str(row[0]), int(row[1]), int(row[2])) for row in rows))


def dumps(ctx: Any) -> bytes:
    from dataclasses import replace
    return pickle.dumps(replace(ctx, league=None, memo=None), protocol=pickle.HIGHEST_PROTOCOL)


def loads(payload: bytes) -> Any:
    return pickle.loads(payload)  # noqa: S301 - bytes produced in-process by `dumps`, never external input
