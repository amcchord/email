"""Which machine leads the front page, and what each one says.

The front page keeps its masthead, headline column and quote where they are and rebuilds
only its picture. These rules decide what goes in it. They are pure: a shaped Home Assistant
payload and a clock go in, an ordered list comes out, and nothing is drawn or fetched.

Who leads
---------
1. A machine that stopped and needs a look.
2. The sauna, ready.
3. A finished wash, for its first hour.
4. A finished dryer.
5. Whatever is running, soonest finished first.
6. Clean dishes, or a wet load waiting for a dryer that is still busy.
7. Anything paused or due to start later.
8. A machine that went silent mid-cycle.

After its first hour a finished wash stops claiming the page and stays as a line until
someone moves it, or for ``FINISHED_STAYS``. The pool never leads; the page gives it a cell.

A wet load counts as moved when the dryer starts *after* the wash ends. A dryer still
running the load before says nothing about it, which is why this looks at when the dryer
started and not only at whether it is on.

Like ``appliances.py`` this module may read raw statuses to decide what counts. Every time
it prints comes from ``ha_view``, already in the home's own zone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from ..sauna_forecast import READY_F
from . import flavor
from .ha_view import ApplianceView, build_appliance_view
from .helpers import fmt_clock, parse_iso
from .render_ctx import RenderContext

FINISHED_LEADS = timedelta(hours=1)
FINISHED_STAYS = timedelta(hours=6)
# A cycle lost for longer than this is over, whatever became of it. A shorter silence than
# ``LOST_LEADS`` is usually a restart, so it is noted without taking the page over.
LOST_STAYS = timedelta(hours=2)
LOST_LEADS = timedelta(minutes=5)
# A finish time this far gone no longer describes a machine that is still running.
OVERDUE = timedelta(minutes=5)

# What a machine is doing, as far as someone in the house is concerned.
NEEDS = "needs"      # someone has to do something
ON = "on"            # working
NEXT = "next"        # finished, but blocked by another machine
WAITING = "waiting"  # paused, or due to start later
LOST = "lost"        # was working when it stopped answering

# What it shows on its own front when that isn't a number.
TICK, PAUSED, LOOK, UNKNOWN = "tick", "pause", "!", "?"

ROOMS = {"washer": "laundry", "dryer": "laundry", "dishwasher": "kitchen", "sauna": "sauna"}

_IDLE = {"power_off", "end", "initial", "off", ""}
_NO_READING = {"unavailable", "unknown"}
_LAST = float("inf")


@dataclass(frozen=True)
class Machine:
    """One machine with something to say."""

    kind: str
    state: str
    rank: int
    face: str                             # minutes left, a temperature, or a mark
    line: str                             # "rinsing", "next in the dryer"
    when: str = ""                        # "8:44"
    progress: Optional[int] = None        # percent, only when it is measured
    headline: tuple[str, str, str] = ("", "", "")  # upright, italic, deck
    due: float = _LAST                    # minutes until it finishes
    claims_picture: bool = True

    @property
    def room(self) -> str:
        return ROOMS[self.kind]


def arrange(ha: dict, ctx: RenderContext) -> list[Machine]:
    """Every machine with something to say, the one that leads first."""
    if not ha or ha.get("unavailable"):
        return []
    found = [_washer(ha, ctx), _dryer(ha, ctx), _dishwasher(ha, ctx), _sauna(ha, ctx)]
    return sorted((m for m in found if m), key=lambda m: (not m.claims_picture, m.rank, m.due))


# ── Reading a machine ──────────────────────────────────────────────────


def _status(raw: dict) -> str:
    return str(raw.get("status") or "").strip().lower()


def _short(label: str) -> str:
    """The clock without its AM or PM; an unknown time is left out rather than dashed."""
    return "" if label in ("", "\u2014") else label.rsplit(" ", 1)[0]


def _minutes_left(view: ApplianceView, ctx: RenderContext) -> Optional[int]:
    if view.finish_at_local is None or view.finish_at_local < ctx.now_local - OVERDUE:
        return None
    seconds = (view.finish_at_local - ctx.now_local).total_seconds()
    return max(1, round(seconds / 60))


def _countdown(minutes: Optional[int]) -> str:
    if minutes is None:
        return "\u2026"
    return str(minutes) if minutes < 100 else f"{minutes // 60}:{minutes % 60:02d}"


def _finished_at(raw: dict, notice: str) -> Optional[datetime]:
    last = raw.get("lastNotification") or {}
    return parse_iso(last.get("at")) if last.get("type") == notice else None


def _started_at(raw: dict) -> Optional[float]:
    """When this machine last began a cycle, as an epoch, if the history shows it."""
    if raw.get("lastStarted") is not None:
        return raw["lastStarted"]
    cycle = raw.get("cycle") or []
    return cycle[0]["t"] if cycle else None


def _lost(kind: str, raw: dict, ctx: RenderContext) -> Optional[Machine]:
    """A machine that stopped answering while it was working."""
    seen = raw.get("lastSeen") or {}
    at = parse_iso(seen.get("at"))
    if at is None or ctx.now_utc - at > LOST_STAYS:
        return None
    label = fmt_clock(at, tz=ctx.zone)
    doing = {"washer": flavor.friendly_washer_status, "dryer": flavor.friendly_dryer_status}.get(
        kind, lambda status: {"heat": "heating"}.get(status, "running"))(seen.get("status"))
    middle = "" if kind == "sauna" else " mid-cycle."
    return Machine(kind, LOST, 8, UNKNOWN, "no signal", _short(label), headline=(
        f"Lost the {kind}{',' if middle else ''}", middle or " for now.",
        f"It was {doing.lower()} at {label}. No word since."),
        claims_picture=ctx.now_utc - at >= LOST_LEADS)


def _broken(kind: str, why: str = "It has stopped with an error.") -> Machine:
    return Machine(kind, NEEDS, 1, LOOK, "needs a look",
                   headline=(f"The {kind}", " needs a look.", why))


def _cycle(kind: str, ha: dict, ctx: RenderContext) -> Machine:
    """A washer or dryer in the middle of a cycle."""
    view = build_appliance_view(ha, kind, ctx=ctx)
    copy = flavor.pick_appliance_copy(view, ctx)
    headline = (copy["head_pre"], copy["head_italic"], copy["deck"])
    if _status(ha.get(kind) or {}) in ("pause", "paused"):
        return Machine(kind, WAITING, 7, PAUSED, "paused", headline=headline)
    left = _minutes_left(view, ctx)
    cycle = view.extras.get("cycle") or {}
    return Machine(kind, ON, 5, _countdown(left), view.status_label.lower(),
                   _short(view.finish_label) if left is not None else "",
                   cycle.get("pct"), headline, _LAST if left is None else left)


def _done_headline(kind: str, ha: dict, ctx: RenderContext) -> tuple[ApplianceView, tuple]:
    view = build_appliance_view(ha, f"{kind}-done", ctx=ctx)
    copy = flavor.done_copy(view, ctx)
    return view, (copy["head_pre"], copy["head_italic"], copy["deck"])


def _washer(ha: dict, ctx: RenderContext) -> Optional[Machine]:
    raw = ha.get("washer") or {}
    status = _status(raw)
    if status in _NO_READING:
        return _lost("washer", raw, ctx)
    if status == "error":
        return _broken("washer")
    if status == "reserved":
        return Machine("washer", WAITING, 7, PAUSED, "starts later",
                       headline=("Laundry,", " later.", "The washer is set to start by itself."))
    if status not in _IDLE:
        return _cycle("washer", ha, ctx)

    finished = _finished_at(raw, "washing_is_complete")
    if finished is None or not timedelta(0) <= ctx.now_utc - finished < FINISHED_STAYS:
        return None
    age = ctx.now_utc - finished
    dryer = ha.get("dryer") or {}
    running = _status(dryer) not in _IDLE | _NO_READING
    started = _started_at(dryer)
    if started is not None and started > finished.timestamp():
        return None  # moved
    view, headline = _done_headline("washer", ha, ctx)
    when = _short(view.finish_label)
    if (running and started is not None) or _dryer_waiting(ha, ctx):
        return Machine("washer", NEXT, 6, TICK, "next in the dryer", when, headline=headline)
    if running or dryer.get("powerOn") or _status(dryer) == "initial" or dryer.get("remaining"):
        return None  # someone is at the dryer now
    if age >= FINISHED_LEADS and "lastStarted" not in dryer:
        return None  # without the dryer's history an older load may well have been moved
    return Machine("washer", NEEDS, 3, TICK, "done", when, headline=headline,
                   claims_picture=age < FINISHED_LEADS)


def _dryer_waiting(ha: dict, ctx: RenderContext) -> bool:
    """A finished load still in the dryer. It stays powered until someone empties it."""
    raw = ha.get("dryer") or {}
    finished = _finished_at(raw, "drying_is_complete")
    return (_status(raw) in _IDLE and bool(raw.get("powerOn")) and finished is not None
            and timedelta(0) <= ctx.now_utc - finished < FINISHED_STAYS)


def _dryer(ha: dict, ctx: RenderContext) -> Optional[Machine]:
    raw = ha.get("dryer") or {}
    status = _status(raw)
    if status in _NO_READING:
        return _lost("dryer", raw, ctx)
    if status == "error":
        return _broken("dryer")
    if status not in _IDLE:
        return _cycle("dryer", ha, ctx)
    if not _dryer_waiting(ha, ctx):
        return None
    view, headline = _done_headline("dryer", ha, ctx)
    return Machine("dryer", NEEDS, 4, TICK, "done", _short(view.finish_label), headline=headline)


def _dishwasher(ha: dict, ctx: RenderContext) -> Optional[Machine]:
    raw = ha.get("dishwasher") or {}
    state = str(raw.get("state") or "").lower()
    if state in _NO_READING:
        return _lost("dishwasher", raw, ctx)
    if state in ("actionrequired", "error"):
        return _broken("dishwasher", "It has stopped and is asking for help.")
    if state not in ("run", "pause", "delayedstart", "finished"):
        return None
    view = build_appliance_view(ha, "dishwasher", ctx=ctx)
    when = _short(view.finish_label)
    if state == "finished":
        finished = view.finish_at_local
        stale = finished is not None and ctx.now_local - finished >= FINISHED_STAYS
        if raw.get("door") == "open" or stale:
            return None
        return Machine("dishwasher", NEEDS, 6, TICK, "clean", headline=(
            "The dishes", " are done.", "Clean, and waiting to be put away."))
    if state == "pause":
        return Machine("dishwasher", WAITING, 7, PAUSED, "paused",
                       headline=("Dishes", " on hold.", "Paused. Resume to finish."))
    if state == "delayedstart":
        deck = f"Set to finish by {view.finish_label}." if when else "Set to start by itself."
        return Machine("dishwasher", WAITING, 7, PAUSED, "starts later",
                       headline=("Dishes,", " later.", deck))
    copy = flavor.pick_appliance_copy(view, ctx)
    left = _minutes_left(view, ctx)
    percent = view.progress_pct
    face = _countdown(left) if left is not None or percent is None else f"{percent}%"
    return Machine("dishwasher", ON, 5, face, "washing", when if left is not None else "", percent,
                   (copy["head_pre"], copy["head_italic"], copy["deck"]),
                   _LAST if left is None else left)


def _sauna(ha: dict, ctx: RenderContext) -> Optional[Machine]:
    raw: dict[str, Any] = ha.get("sauna") or {}
    if str(raw.get("mode") or "").lower() in _NO_READING:
        return _lost("sauna", raw, ctx)
    if raw.get("mode") != "heat" and not (raw.get("heaters") or 0) > 0:
        return None
    view = build_appliance_view(ha, "sauna", ctx=ctx)
    room = view.extras["room_temp"]
    face = "\u2026" if room is None else f"{round(room)}\u00b0"
    forecast = view.extras["forecast"]
    if not forecast:
        now = "" if room is None else f"The room is at {face}. "
        return Machine("sauna", ON, 5, face, "heating", headline=(
            "The sauna", " is heating.", f"{now}No ready time yet."))
    headline = flavor.sauna_forecast_copy(view, forecast, ctx, READY_F)
    when = _short(forecast["ready_label"] or "")
    if forecast["ready_reached"]:
        return Machine("sauna", NEEDS, 2, face, "ready", when, headline=headline)
    left = forecast["ready_in_minutes"]
    return Machine("sauna", ON, 5, face, "heating", when, headline=headline,
                   due=_LAST if left is None else left)
