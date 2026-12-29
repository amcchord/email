"""Invented Home Assistant states for the front page tests, in the shape HA's API returns.

Everything goes through ``shape_ha_state`` like the real thing, so a test covers the path
from Home Assistant's own words to the printed page. All readings are made up.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from backend.services.eink import ha_client as hc
from backend.services.eink.sky_position import horizon_crossing, sun_at

ZONE = ZoneInfo("America/New_York")
BOSTON = (42.36, -71.06)
EVENING = datetime(2026, 12, 28, 20, 10, tzinfo=ZONE)
AFTERNOON = datetime(2027, 1, 2, 14, 10, tzinfo=ZONE)
_SAUNA = json.loads((Path(__file__).parent / "fixtures" / "sauna_heat_forecast.json").read_text())


def _state(entity: str, value: Any, changed: Optional[datetime] = None, **attributes) -> dict:
    row = {"entity_id": entity, "state": str(value), "attributes": attributes}
    if changed is not None:
        row["last_changed"] = row["last_updated"] = changed.isoformat()
    return row


class House:
    """A quiet house at `now`; each method switches something on and returns the house."""

    def __init__(self, now: datetime = EVENING, *, sky: str = "sunny", outside: float = 49,
                 lights: tuple[str, ...] = ("light.kitchen", "light.family_room")):
        self.now, self.sky, self.outside = now, sky, outside
        self.states: dict[str, dict] = {}
        self.history: dict[str, list[dict]] = {}
        for entity in hc._ROOM_LIGHTS.values():
            self.set(entity, "on" if entity in lights else "off")
        self.set(hc._SUN_ID, "above_horizon" if sun_at(now, *BOSTON).elevation > -0.833
                 else "below_horizon")
        for entity, rising in ((hc._SUN_RISING, True), (hc._SUN_SETTING, False)):
            when = horizon_crossing(now, *BOSTON, rising=rising)
            if when < now:
                when = horizon_crossing(now + timedelta(days=1), *BOSTON, rising=rising)
            self.set(entity, when.isoformat())
        self.set("weather.home", sky, temperature=outside, supported_features=3)
        self.set(hc._TEMP_OUTDOOR, outside, unit_of_measurement="°F")
        self.set(hc._TEMP_NURSERY, 68.2, unit_of_measurement="°F")
        self.set(hc._TEMP_PRIMARY_BEDROOM, 65.4, unit_of_measurement="°F")
        self.set(hc._WASHER_STATUS, "power_off")
        self.set(hc._WASHER_POWER, "off")
        self.set(hc._WASHER_CYCLES, 54)
        self.set(hc._DRYER_STATUS, "power_off")
        self.set(hc._DRYER_POWER, "off")
        self.set(hc._DW_STATE, "inactive")
        self.set(hc._DW_DOOR, "closed")
        self.set(hc._SAUNA_ID, "off", current_temperature=60, temperature=185)

    def set(self, entity: str, value: Any, **attributes) -> "House":
        self.states[entity] = _state(entity, value, self.now, **attributes)
        return self

    def ago(self, minutes: float) -> datetime:
        return self.now - timedelta(minutes=minutes)

    def past(self, entity: str, *rows: tuple[float, str]) -> "House":
        """Status changes as (minutes ago, status), oldest first."""
        self.history[entity] = [{"t": self.ago(m).timestamp(), "s": s} for m, s in rows]
        return self

    # ── Laundry ────────────────────────────────────────────────────

    def washing(self, status: str = "rinsing", *, left: float = 38, since: float = 40) -> "House":
        self.past(hc._WASHER_STATUS, (300, "power_off"), (since, "running"), (since / 3, status))
        self.set(hc._WASHER_REMAINING, self.ago(-left).isoformat())
        return self.set(hc._WASHER_STATUS, status).set(hc._WASHER_POWER, "on")

    def drying(self, status: str = "running", *, left: float = 21, since: float = 40) -> "House":
        self.past(hc._DRYER_STATUS, (300, "power_off"), (since, "running"), (since / 3, status))
        self.set(hc._DRYER_REMAINING, self.ago(-left).isoformat())
        return self.set(hc._DRYER_STATUS, status).set(hc._DRYER_POWER, "on")

    def washed(self, minutes_ago: float) -> "House":
        """The wash ended; the dryer's history is known and shows nothing since."""
        self.history.setdefault(hc._DRYER_STATUS, [
            {"t": self.ago(350).timestamp(), "s": "power_off"}])
        return self.set(hc._WASHER_NOTIF, self.ago(minutes_ago).isoformat(),
                        event_type="washing_is_complete")

    def dried(self, minutes_ago: float) -> "House":
        self.set(hc._DRYER_STATUS, "end").set(hc._DRYER_POWER, "on")
        return self.set(hc._DRYER_NOTIF, self.ago(minutes_ago).isoformat(),
                        event_type="drying_is_complete")

    # ── Kitchen and sauna ──────────────────────────────────────────

    def dishes(self, state: str = "run", *, percent: Optional[float] = 62,
               left: Optional[float] = 48, door: str = "closed") -> "House":
        self.set(hc._DW_STATE, state).set(hc._DW_PROG, "dishcare_dishwasher_program_auto_2")
        self.set(hc._DW_PROGRESS, "unknown" if percent is None else percent)
        self.set(hc._DW_FINISH, "unknown" if left is None else self.ago(-left).isoformat())
        return self.set(hc._DW_DOOR, door)

    def sauna(self, room: float = 142, *, left: float = 21, ready_ago: Optional[float] = None,
              forecast: bool = True) -> "House":
        self.set(hc._SAUNA_ID, "heat", current_temperature=room, temperature=185)
        self.set(hc._SAUNA_HEATERS, 3).set(hc._SAUNA_DOOR, "off").set(hc._SAUNA_DURATION, 180)
        self.set(hc._SAUNA_ROOM_TEMP, room)
        if forecast:
            sample = json.loads(json.dumps(_SAUNA["ready" if ready_ago is not None
                                                  else "heating"]["attributes"]))
            ready = self.ago(ready_ago if ready_ago is not None else -left)
            sample.update(computed_at=self.now.isoformat(), ready_at=ready.isoformat(),
                          session_start=self.ago(60).isoformat(),
                          ready_in_minutes=None if ready_ago is not None else left)
            self.set(hc._SAUNA_FORECAST, ready.isoformat(), **sample)
        return self

    def pool(self, water: float = 78, goal: float = 83) -> "House":
        self.set(hc._POOL_ID, "heating", current_temperature=water, temperature=goal)
        return self.set(hc._POOL_HEAT, "on")

    # ── Trouble ────────────────────────────────────────────────────

    def silent(self, entity: str, last: str, minutes_ago: float) -> "House":
        """`entity` was reporting `last` when it stopped answering."""
        self.past(entity, (300, "power_off"), (minutes_ago + 30, last),
                  (minutes_ago, "unavailable"))
        return self.set(entity, "unavailable")

    # ── What the service makes of it ───────────────────────────────

    def shape(self, *, quote: Optional[tuple[str, str]] = None, kind: str = "quote") -> dict:
        days = [{"datetime": f"{self.now + timedelta(days=i):%Y-%m-%d}", "condition": c,
                 "temperature": high, "templow": low}
                for i, (c, high, low) in enumerate((
                    (self.sky, 50, 34), ("rainy", 51, 38), ("snowy", 39, 32), ("cloudy", 43, 32)))]
        shape = hc.shape_ha_state(
            list(self.states.values()), fetched_at=self.now, weather_entity_id="weather.home",
            forecast_daily=days, cycle_history=self.history, machine_history=self.history)
        if quote:
            shape["dashboardSnippet"] = {"kind": kind, "text": quote[0], "byline": quote[1]}
        return shape
