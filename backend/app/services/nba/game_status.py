"""Read-time interpretation of persisted NBA schedule status evidence.

Verified on 2026-12-26 against every persisted nba_api ``ScheduleLeagueV2`` row of the 2026-27 season:
unstarted games carried ``gameStatus`` 1, ``postponedStatus`` "N" and a tip-off time such as
"7:00 pm ET"; completed games carried ``gameStatus`` 3, ``postponedStatus`` "N" and "Final",
"Final/OT" or "Final/OT2". No other combination was observed or documented, so anything else
(including ``gameStatus`` 2, other postponement flags and text without a status code) is UNKNOWN:
never playable and never a zero-game finding.
"""

import re
from dataclasses import dataclass
from typing import Any, Literal

GameStatusState = Literal["SCHEDULED", "FINAL", "POSTPONED", "CANCELLED", "UNKNOWN"]

_SCHEDULED_CODE = 1
_FINAL_CODE = 3
_NOT_POSTPONED = "N"
_TIPOFF_TEXT = re.compile(r"(1[0-2]|[1-9]):[0-5][0-9] [ap]m ET")
_FINAL_TEXT = re.compile(r"Final(/OT[0-9]*)?")
# Explicit non-playing labels kept from the Slice 2 contract; the NBA source has not shown them.
_NON_PLAYING_LABELS: dict[str, GameStatusState] = {
    "postponed": "POSTPONED",
    "cancelled": "CANCELLED",
    "canceled": "CANCELLED",
}


@dataclass(frozen=True)
class GameStatusEvidence:
    state: GameStatusState
    reason: str
    source_code: Any
    source_text: Any
    source_postponed_status: Any

    @property
    def playable(self) -> bool:
        return self.state == "SCHEDULED"


def _integer_code(value: Any) -> int | None:
    # JSON numbers decode to int; bool is an int subclass and is not a status code.
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def classify_game_status(status_code: Any, status_text: Any, postponed_status: Any) -> GameStatusEvidence:
    """Classify one game from its source status code, status text and postponement flag."""

    def result(state: GameStatusState, reason: str) -> GameStatusEvidence:
        return GameStatusEvidence(state, reason, status_code, status_text, postponed_status)

    text = status_text.strip() if isinstance(status_text, str) else ""
    label = _NON_PLAYING_LABELS.get(text.lower())
    if label is not None:
        return result(label, f"Explicit non-playing status label '{text}'.")
    code = _integer_code(status_code)
    if code is None:
        return result("UNKNOWN", "Source gameStatus code is missing or not the verified integer form.")
    if postponed_status != _NOT_POSTPONED:
        return result("UNKNOWN", "Source postponedStatus is not the verified not-postponed value 'N'.")
    if code == _SCHEDULED_CODE:
        if _TIPOFF_TEXT.fullmatch(text):
            return result("SCHEDULED", "gameStatus 1 with a tip-off time and postponedStatus 'N'.")
        return result("UNKNOWN", "gameStatus 1 without a verified tip-off time text.")
    if code == _FINAL_CODE:
        if _FINAL_TEXT.fullmatch(text):
            return result("FINAL", "gameStatus 3 with final text and postponedStatus 'N'.")
        return result("UNKNOWN", "gameStatus 3 without verified final text.")
    if code == 2:
        return result("UNKNOWN", "gameStatus 2 (in progress) representation is not verified in persisted evidence.")
    return result("UNKNOWN", f"gameStatus {code} is not a verified source status.")
