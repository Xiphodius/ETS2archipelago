"""Checks the trap rules through telemetry and decides when a fine is due.

Received traps wait in a queue. When a job starts, the oldest trap that fits the job applies to that whole job and
is used up when the job is delivered. A trap costs at most one fine. Progress is kept in the client's state file, so
closing the client doesn't lose it: {"done": [n], "fined": [n], "job": "dst|src", "trap": n or None}, where n is the
position of the trap among all traps received.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

SPEED, NIGHT, WEATHER = "Speed Limit Trap", "Night Shift Trap", "Weather Warning Trap"

SPEED_WARN_KMH = 62.0
SPEED_LIMIT_KMH = 65.0
SPEED_SECONDS = 10.0       # total time over the limit in one job before it costs a fine
CRUISE_SECONDS = 5.0
NIGHT_START, NIGHT_END = 20 * 60, 6 * 60

RULES = {
    SPEED: "keep to 60 km/h until this job is delivered",
    NIGHT: "only start this job between 20:00 and 06:00",
    WEATHER: "no cruise control until this job is delivered",
}


class TrapKeeper:
    def __init__(self, load: Callable[[], Dict[str, Any]], save: Callable[[Dict[str, Any]], Any],
                 say: Callable[[str], None], fine: int):
        self._load, self._save, self._say, self.fine = load, save, say, fine
        self._seconds = 0.0
        self._warned = False

    def _state(self) -> Dict[str, Any]:
        return {"done": [], "fined": [], "job": None, "trap": None, **self._load()}

    def waiting(self, traps: List[str]) -> List[int]:
        done = self._state()["done"]
        return [i for i in range(len(traps)) if i not in done]

    def active(self, traps: List[str]) -> Optional[str]:
        n = self._state()["trap"]
        return traps[n] if n is not None and n < len(traps) else None

    def job_started(self, traps: List[str], job: str, market: str, minute: Optional[int]) -> None:
        """minute: in-game time of day at the start, or None when the start itself was not seen."""
        state = self._state()
        if state["job"] == job:
            return   # same job, seen again after a restart of the client
        self._seconds, self._warned = 0.0, False
        own_truck = market not in ("", "quick_job")   # Quick Jobs can't wait for the night
        trap = next((i for i in self.waiting(traps)
                     if traps[i] != NIGHT or (own_truck and minute is not None)), None)
        self._save({**state, "job": job, "trap": trap})
        if trap is None:
            return
        self._say(f"{traps[trap]} is active on this job: {RULES[traps[trap]]}.")
        if traps[trap] == NIGHT and minute is not None and NIGHT_END <= minute < NIGHT_START:
            self._break(trap, f"the job started at {minute // 60:02d}:{minute % 60:02d}")

    def tick(self, traps: List[str], seconds: float, speed_kmh: float, cruise: bool) -> None:
        """Call regularly while a job is active and the game is not paused."""
        state = self._state()
        n = state["trap"]
        if n is None or n >= len(traps) or n in state["fined"]:
            return
        if traps[n] == SPEED:
            if speed_kmh > SPEED_WARN_KMH and not self._warned:
                self._warned = True
                self._say(f"Slow down! The Speed Limit Trap is active and you are doing {speed_kmh:.0f} km/h.")
            elif speed_kmh <= 60:
                self._warned = False
            broken, limit = speed_kmh > SPEED_LIMIT_KMH, SPEED_SECONDS
        elif traps[n] == WEATHER:
            if cruise and not self._warned:
                self._say("Cruise control off! The Weather Warning Trap is active.")
            self._warned = cruise
            broken, limit = cruise, CRUISE_SECONDS
        else:
            return
        if broken:
            self._seconds += seconds
            if self._seconds > limit:
                self._break(n, "you drove too fast" if traps[n] == SPEED else "you used cruise control")

    def _break(self, n: int, why: str) -> None:
        state = self._state()
        if n not in state["fined"]:
            self._save({**state, "fined": state["fined"] + [n]})
            self._say(f"TRAP BROKEN: {why}." + (f" Fine: {self.fine:,}." if self.fine else ""))

    def job_ended(self, traps: List[str], delivered: bool) -> None:
        state = self._state()
        n = state["trap"]
        # A cancelled job keeps the trap for the next one, unless it has already cost its fine.
        if n is not None and n < len(traps) and (delivered or n in state["fined"]):
            state["done"] = state["done"] + [n]
            if n not in state["fined"]:
                self._say(f"{traps[n]} survived, no fine.")
        self._save({**state, "job": None, "trap": None})

    def fines(self) -> int:
        return len(self._state()["fined"]) * self.fine
