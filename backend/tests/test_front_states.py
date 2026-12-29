"""Who leads the front page, what each machine says, and when it stops saying it."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from backend.services.eink import ha_client as hc
from backend.services.eink.pillow import front_states as fs
from backend.services.eink.pillow.appliances import pick_active
from backend.services.eink.pillow.palette import get_palette
from backend.services.eink.pillow.render_ctx import build_render_context
from backend.tests.front_page_house import EVENING, ZONE, House

BW = get_palette("front_page", "bw")


def _context(shape):
    return build_render_context(shape, BW, tz_name="America/New_York")


def arranged(house: House) -> list[fs.Machine]:
    shape = house.shape()
    return fs.arrange(shape, _context(shape))


def kinds(house: House) -> list[str]:
    return [m.kind for m in arranged(house)]


def test_a_quiet_house_has_nothing_to_say():
    assert arranged(House()) == []


def test_an_unreachable_house_has_nothing_to_say():
    shape = hc.unavailable_ha_shape(fetched_at=EVENING)
    assert fs.arrange(shape, _context(shape)) == []


# ── Who leads ──────────────────────────────────────────────────────────


def test_the_machine_that_finishes_next_leads():
    house = House().washing(left=52).drying(left=21).dishes(left=48)
    assert kinds(house) == ["dryer", "dishwasher", "washer"]
    assert kinds(House().washing(left=26).sauna(118, left=37)) == ["washer", "sauna"]
    assert kinds(House().washing(left=40).sauna(118, left=37)) == ["sauna", "washer"]


def test_order_of_what_needs_someone():
    house = House().sauna(172, ready_ago=5).washed(10).dishes("finished")
    assert kinds(house) == ["sauna", "washer", "dishwasher"]
    house.set(hc._DW_STATE, "actionrequired")
    assert kinds(house) == ["dishwasher", "sauna", "washer"]


def test_running_machines_outrank_clean_dishes():
    assert kinds(House().dishes("finished").drying(left=80)) == ["dryer", "dishwasher"]


def test_a_machine_without_a_finish_time_comes_after_those_with_one():
    house = House().drying(left=90).washing(left=20)
    house.set(hc._WASHER_REMAINING, "unknown")
    machines = arranged(house)
    assert [m.kind for m in machines] == ["dryer", "washer"]
    assert (machines[1].face, machines[1].when) == ("\u2026", "")


# ── What a machine shows ───────────────────────────────────────────────


def test_running_laundry_shows_minutes_time_and_measured_progress():
    machine, = arranged(House().washing("rinsing", left=38, since=41))
    assert (machine.state, machine.face, machine.line, machine.when) == (
        fs.ON, "38", "rinsing", "8:48")
    assert machine.progress == round(100 * 41 / 79)
    assert machine.room == "laundry"


def test_progress_needs_a_start_that_was_seen():
    house = House().washing()
    house.history.clear()
    assert arranged(house)[0].progress is None


def test_long_cycles_count_in_hours():
    assert arranged(House().dishes(left=131))[0].face == "2:11"


def test_an_overdue_estimate_is_dropped_rather_than_counted():
    assert arranged(House().washing(left=-3))[0].face == "1"
    machine, = arranged(House().washing(left=-20))
    assert (machine.face, machine.when) == ("\u2026", "")


def test_dishwasher_falls_back_to_its_percentage():
    assert arranged(House().dishes(percent=62, left=None))[0].face == "62%"


def test_paused_machines_wait_without_a_countdown():
    machine, = arranged(House().washing("pause"))
    assert (machine.state, machine.face, machine.line) == (fs.WAITING, fs.PAUSED, "paused")


def test_a_reserved_wash_is_waiting_not_running():
    machine, = arranged(House().set(hc._WASHER_STATUS, "reserved"))
    assert (machine.state, machine.line) == (fs.WAITING, "starts later")


def test_sauna_shows_the_room_then_that_it_is_ready():
    heating, = arranged(House().sauna(142, left=21))
    assert (heating.state, heating.face, heating.when) == (fs.ON, "142°", "8:31")
    ready, = arranged(House().sauna(172, ready_ago=5))
    assert (ready.state, ready.face, ready.when) == (fs.NEEDS, "172°", "8:05")
    unforecast, = arranged(House().sauna(142, forecast=False))
    assert (unforecast.when, unforecast.headline[2]) == (
        "", "The room is at 142°. No ready time yet.")


# ── Finished loads ─────────────────────────────────────────────────────


def test_a_finished_wash_leads_for_an_hour_then_steps_down_to_a_line():
    fresh, = arranged(House().washed(59))
    assert (fresh.state, fresh.face, fresh.claims_picture) == (fs.NEEDS, fs.TICK, True)
    old, = arranged(House().washed(61))
    assert (old.state, old.claims_picture, old.when) == (fs.NEEDS, False, "7:09")
    assert arranged(House().washed(361)) == []


def test_a_finished_wash_survives_a_dryer_that_was_already_running():
    """The live design drops the wet load here, because any dryer activity dismisses it."""
    house = House().drying("cooling", left=9, since=50).washed(12)
    shape = house.shape()
    assert [a.kind for a in pick_active(shape, _context(shape))] == ["dryer"]
    dryer, washer = arranged(house)
    assert dryer.kind == "dryer"
    assert (washer.kind, washer.state, washer.line, washer.when) == (
        "washer", fs.NEXT, "next in the dryer", "7:58")


def test_a_full_dryer_is_emptied_before_the_wash_moves():
    dryer, washer = arranged(House().dried(20).washed(8))
    assert (dryer.kind, dryer.state) == ("dryer", fs.NEEDS)
    assert (washer.kind, washer.state) == ("washer", fs.NEXT)


def test_starting_the_dryer_after_the_wash_means_the_load_moved():
    assert kinds(House().washed(30).drying(since=20)) == ["dryer"]


def test_a_load_dried_since_the_wash_never_comes_back():
    house = House().washed(150)
    house.past(hc._DRYER_STATUS, (340, "power_off"), (145, "running"), (90, "power_off"))
    assert arranged(house) == []


def test_without_the_dryers_history_an_old_wash_is_let_go():
    house = House().washed(61)
    house.history.clear()
    assert arranged(house) == []
    fresh = House().washed(30)
    fresh.history.clear()
    assert kinds(fresh) == ["washer"]


def test_someone_at_the_dryer_dismisses_the_wash():
    assert arranged(House().washed(10).set(hc._DRYER_POWER, "on")) == []


def test_finished_dishes_say_so_until_the_door_opens():
    """The live design keeps its running copy here: "Hot plates very soon"."""
    machine, = arranged(House().dishes("finished", percent=100, left=None))
    assert machine.headline == ("The dishes", " are done.", "Clean, and waiting to be put away.")
    assert machine.state == fs.NEEDS
    assert arranged(House().dishes("finished", door="open")) == []
    assert arranged(House().dishes("finished", left=-400)) == []


# ── Silence and faults ─────────────────────────────────────────────────


@pytest.mark.parametrize("entity, last, kind, said", [
    (hc._WASHER_STATUS, "rinsing", "washer", "It was rinsing at 7:52 PM. No word since."),
    (hc._DRYER_STATUS, "running", "dryer", "It was tumbling at 7:52 PM. No word since."),
    (hc._DW_STATE, "run", "dishwasher", "It was running at 7:52 PM. No word since."),
    (hc._SAUNA_ID, "heat", "sauna", "It was heating at 7:52 PM. No word since."),
])
def test_a_machine_lost_while_working_keeps_its_place(entity, last, kind, said):
    machine, = arranged(House().silent(entity, last, 18))
    assert (machine.kind, machine.state, machine.face, machine.when) == (
        kind, fs.LOST, fs.UNKNOWN, "7:52")
    assert machine.headline[2] == said
    assert machine.claims_picture


def test_a_short_silence_is_a_line_and_a_long_one_is_forgotten():
    assert not arranged(House().silent(hc._WASHER_STATUS, "rinsing", 3))[0].claims_picture
    assert arranged(House().silent(hc._WASHER_STATUS, "rinsing", 121)) == []


def test_a_machine_that_was_idle_is_not_lost():
    assert arranged(House().silent(hc._WASHER_STATUS, "power_off", 18)) == []
    assert arranged(House().silent(hc._DW_STATE, "ready", 18)) == []


def test_a_silent_machine_without_history_is_left_out():
    assert arranged(House().set(hc._WASHER_STATUS, "unavailable")) == []


@pytest.mark.parametrize("entity", [hc._WASHER_STATUS, hc._DRYER_STATUS, hc._DW_STATE])
def test_an_error_leads_everything(entity):
    machines = arranged(House().sauna(172, ready_ago=5).set(entity, "error"))
    assert (machines[0].face, machines[0].line) == (fs.LOOK, "needs a look")


# ── What Home Assistant is asked for ───────────────────────────────────


def test_an_outage_neither_starts_nor_ends_a_cycle():
    past = hc._machine_past(hc._DRYER_STATUS, [
        {"t": 100.0, "s": "power_off"}, {"t": 200.0, "s": "running"},
        {"t": 300.0, "s": "unavailable"}, {"t": 310.0, "s": "running"}], "running")
    assert past == {"lastStarted": 200.0}


def _index(*states):
    return {s["entity_id"]: s for s in states}


def test_history_is_asked_for_only_when_it_can_matter():
    quiet = _index({"entity_id": hc._WASHER_STATUS, "state": "power_off"},
                   {"entity_id": hc._DRYER_STATUS, "state": "power_off"})
    assert hc._past_matters(quiet) == []
    recent = (datetime.now(ZONE) - timedelta(hours=1)).isoformat()
    washed = {**quiet, **_index({"entity_id": hc._WASHER_NOTIF, "state": recent})}
    assert hc._past_matters(washed) == [hc._DRYER_STATUS]
    lost = {**quiet, **_index({"entity_id": hc._SAUNA_ID, "state": "unavailable"})}
    assert hc._past_matters(lost) == [hc._SAUNA_ID]


@pytest.mark.parametrize("front_page", [False, True])
def test_only_the_front_page_adds_to_the_history_request(monkeypatch, front_page):
    asked = []
    states = list(House().washed(30).states.values())
    states = [{**s, "state": datetime.now(ZONE).isoformat()}
              if s["entity_id"] == hc._WASHER_NOTIF else s for s in states]

    async def fake_states(*_args, **_kwargs):
        return states

    async def fake_history(_url, _token, entities, **_kwargs):
        asked.append(entities)
        return {}

    async def nothing(*_args, **_kwargs):
        return []

    async def no_periods(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(hc, "decrypt_value", lambda value: value)
    monkeypatch.setattr(hc, "fetch_ha_states", fake_states)
    monkeypatch.setattr(hc, "fetch_ha_cycle_history", fake_history)
    monkeypatch.setattr(hc, "fetch_ha_daily_forecast", nothing)
    monkeypatch.setattr(hc, "fetch_ha_hourly_forecast", nothing)
    monkeypatch.setattr(hc, "fetch_ha_solar_period_totals", no_periods)
    settings = SimpleNamespace(home_assistant_url="http://ha", user_id=1, timezone="UTC",
                               home_assistant_token_encrypted="token")
    extra = {"machine_history": True} if front_page else {}
    assert asyncio.run(hc.fetch_and_shape(settings, **extra)) is not None
    assert asked == ([[hc._DRYER_STATUS]] if front_page else [])


def test_lit_rooms_are_named_by_area_and_unknown_when_nothing_reports():
    house = House(lights=("light.kitchen", "light.tree_house"))
    assert house.shape()["litRooms"] == ["kitchen", "tree_house"]
    assert House(lights=()).shape()["litRooms"] == []
    for entity in hc._ROOM_LIGHTS.values():
        house.set(entity, "unavailable")
    assert house.shape()["litRooms"] is None
