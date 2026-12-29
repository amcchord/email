#!/usr/bin/env python3
"""Audit harness for the Pillow e-ink renderer.

Renders every (design x palette x state) combination plus a few stress
states (3-digit floor temps, long washer status), then for each layout
cell pixel-scans the 2-px ring immediately outside its declared Box and
fails if any ink there isn't accounted for by a separator rule.

Usage:
    python3 scripts/audit_eink_layout.py [--out DIR] [--debug-outlines]

Exit code 0 if every cell is clean, non-zero (with a list of offenders)
otherwise. Used as the verification step for the rock-solid layout
refactor.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from datetime import datetime, timezone
from typing import Iterable, List

# Allow running directly from a fresh checkout.
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from backend.services.eink import sauna_forecast  # noqa: E402
from backend.services.eink.ha_client import (  # noqa: E402
    empty_ha_shape,
    unavailable_ha_shape,
)
from backend.services.eink.pillow import layout, render_eink_image  # noqa: E402
from backend.services.eink.pillow.draw import Box, assert_box_clean  # noqa: E402


# ── Test data ─────────────────────────────────────────────────────────

# Samples of Home Assistant's sensor.sauna_heat_forecast, from its own model.
_SAUNA_SAMPLES = os.path.join(ROOT, "backend", "tests", "fixtures", "sauna_heat_forecast.json")


def _sauna_forecast(**attributes) -> dict:
    """The one-hour session that ends before it's ready, as the card reads it."""
    with open(_SAUNA_SAMPLES) as f:
        sample = json.load(f)["short_session"]
    sample["attributes"].update(attributes)
    now = datetime.fromisoformat(sample["attributes"]["computed_at"]).timestamp()
    return sauna_forecast.from_sensor(sample, [], now)


def _base_state() -> dict:
    base = empty_ha_shape()
    base["weather"] = {
        "state": "partlycloudy", "temperature": 72, "humidity": 44,
        "windSpeed": 6, "windBearing": 10, "pressure": 30.12, "visibility": 10,
    }
    base["people"] = [
        {"name": "Austin", "state": "home"},
        {"name": "Allison", "state": "not_home"},
    ]
    base["temps"] = {"first": 70, "second": 71, "third": 72,
                     "basement": 68, "outdoor": 72,
                     "primaryBedroom": 67, "nursery": 72}
    base["coffee"] = {"cupsToday": 4}
    base["climates"] = {
        "radiantMain": {"name": "Main", "mode": "heat", "current": 68,
                        "target": 70, "action": "heating"},
        "radiantApt": {"name": "Apt", "mode": "off", "current": 65,
                       "target": 60, "action": "idle"},
    }
    base["allClimates"] = [
        {"name": "First", "mode": "heat", "current": 70, "target": 72,
         "action": "heating"},
    ]
    base["floorActivity"]["first"] = [base["allClimates"][0]]
    base["sun"] = {
        "state": "above_horizon",
        "nextRising": "2026-05-05T09:34:00+00:00",
        "nextSetting": "2026-05-05T23:47:00+00:00",
    }
    base["pool"] = {
        "operation": "idle", "current": 83, "target": 82, "air": 73,
        "heating": False, "pumpRunning": True, "schedule": True,
        "freezeProtect": False,
    }
    base["solar"] = {
        "currentKw": 0.69, "todayKwh": 0.2, "weekKwh": 562.8,
        "lifetimeMwh": 39.6, "panelCount": 56,
    }
    return base


def _sauna_state(base: dict) -> dict:
    out = copy.deepcopy(base)
    out["sauna"] = {
        "mode": "heat", "current": 127, "target": 185, "duration": 60,
        "heaters": 3, "door": False, "roomTemp": 84, "roomHumidity": 19,
        "forecast": _sauna_forecast(),
    }
    out["washer"] = {
        "status": "rinse", "operation": "cycle",
        "remaining": "2026-05-05T22:45:00+00:00",
        "lastNotification": None, "powerOn": True,
        "cycles": 54, "energyMonth": 12000,
    }
    out["dryer"] = {
        "status": "running", "operation": "cycle",
        "remaining": "2026-05-05T23:15:00+00:00",
        "lastNotification": None, "powerOn": True,
    }
    return out


def _single_activity_states(base: dict) -> dict:
    """One state per Editorial feature card, with the longest realistic readings."""
    def only(**appliance) -> dict:
        out = copy.deepcopy(base)
        out.update(appliance)
        return out

    now = datetime(2026, 5, 5, 22, 0, tzinfo=timezone.utc).timestamp()
    washer = {"operation": "cycle", "lastNotification": None, "powerOn": True,
              "cycles": 999, "energyMonth": 999000}
    cycle = [{"s": "running", "t": now - 3000}, {"s": "rinsing", "t": now - 1200}]
    # The finished cards only show for a while after the cycle, so they need this clock.
    done = {"fetchedAt": "2026-05-05T22:00:00+00:00"}
    done_at = "2026-05-05T21:30:00+00:00"
    return {
        "feature_washer": only(washer={
            **washer, "status": "rinsing", "remaining": "2026-05-05T23:59:00+00:00", "cycle": cycle,
        }),
        "feature_washer_done": only(**done, washer={
            **washer, "status": "power_off", "remaining": None, "powerOn": False,
            "lastNotification": {"type": "washing_is_complete", "at": done_at},
        }),
        "feature_dryer": only(dryer={
            "status": "wrinkle_care", "operation": "cycle", "lastNotification": None,
            "powerOn": True, "remaining": "2026-05-05T23:59:00+00:00", "cycle": cycle,
        }),
        "feature_dryer_done": only(**done, dryer={
            "status": "end", "operation": "cycle", "powerOn": True, "remaining": None,
            "lastNotification": {"type": "drying_is_complete", "at": done_at},
        }),
        "feature_dishwasher": only(dishwasher={
            "state": "run", "program": "Intensive 70", "progress": 88,
            "finishTime": "2026-05-05T23:59:00+00:00", "door": "closed",
        }),
        "feature_sauna": only(sauna={
            "mode": "heat", "current": 127, "target": 185, "duration": 60, "heaters": 3,
            "door": True, "roomTemp": 84, "roomHumidity": 99,
            "forecast": _sauna_forecast(),
        }),
        # The widest fan cell: the auto fan had its one try and no run happened.
        "feature_sauna_fan_skipped": only(sauna={
            "mode": "heat", "current": 127, "target": 185, "duration": 60, "heaters": 3,
            "door": True, "roomTemp": 84, "roomHumidity": 99,
            "forecast": _sauna_forecast(fan_state="skipped", fan_at=None, fan_in_minutes=None),
        }),
        # The longest fan lines, once the session no longer ends first.
        "feature_sauna_auto_fan_planned": only(sauna={
            "mode": "heat", "current": 127, "target": 185, "duration": 180, "heaters": 3,
            "door": True, "roomTemp": 84, "roomHumidity": 99,
            "forecast": _sauna_forecast(session_ends_before_ready_at=None),
        }),
        "feature_sauna_auto_fan_due": only(sauna={
            "mode": "heat", "current": 127, "target": 185, "duration": 180, "heaters": 3,
            "door": True, "roomTemp": 84, "roomHumidity": 99,
            "forecast": _sauna_forecast(session_ends_before_ready_at=None, fan_state="due",
                                        fan_in_minutes=0),
        }),
        "feature_pool": only(pool={
            "operation": "heating", "current": 61, "target": 104, "air": -12, "heating": True,
            "pumpRunning": True, "schedule": True, "freezeProtect": True,
        }),
    }


def _shared_states(base: dict, singles: dict) -> dict:
    """Two and three activities at once, at the time the single states were written for."""
    def together(*names: str) -> dict:
        out = copy.deepcopy(base)
        for name in names:
            out.update({k: v for k, v in singles[name].items() if v != base.get(k)})
        out["fetchedAt"] = "2026-05-05T22:00:00+00:00"
        return out

    return {
        "pair_washer_dryer": together("feature_washer", "feature_dryer"),
        "pair_washer_done_pool": together("feature_washer_done", "feature_pool"),
        "pair_sauna_dishwasher": together("feature_sauna_auto_fan_due", "feature_dishwasher"),
        "trio_dryer_done_washer_sauna": together("feature_dryer_done", "feature_washer",
                                                 "feature_sauna_fan_skipped"),
        "trio_washer_done_dishwasher_pool": together("feature_washer_done", "feature_dishwasher",
                                                     "feature_pool"),
    }


def _stress_state(base: dict) -> dict:
    """Push every numeric field into 3 digits + every label long. The
    audit shouldn't flag overflow on this either."""
    out = copy.deepcopy(base)
    out["weather"] = {
        "state": "thunderstorm", "temperature": -12,
        "humidity": 100, "windSpeed": 122, "windBearing": 320,
        "pressure": 30.12, "visibility": 100,
    }
    out["temps"] = {"first": 102, "second": 101, "third": 99,
                    "basement": -12, "outdoor": -12,
                    "primaryBedroom": -12, "nursery": 102}
    out["coffee"] = {"cupsToday": 123}
    out["climates"] = {
        "radiantMain": {"name": "Main", "mode": "heat", "current": 100,
                        "target": 110, "action": "heating"},
        "radiantApt": {"name": "Apt", "mode": "heat", "current": 102,
                       "target": 108, "action": "heating"},
    }
    out["allClimates"] = [
        {"name": "First", "mode": "heat", "current": 100, "target": 110,
         "action": "heating"},
        {"name": "Second", "mode": "heat", "current": 99, "target": 110,
         "action": "heating"},
    ]
    out["sauna"] = {
        "mode": "heat", "current": 175, "target": 199, "duration": 120,
        "heaters": 3, "door": True, "roomTemp": 102, "roomHumidity": 99,
    }
    out["pool"] = {
        "operation": "heating", "current": 88, "target": 95, "air": -12,
        "heating": True, "pumpRunning": True, "schedule": True,
        "freezeProtect": True,
    }
    out["washer"] = {
        "status": "prerinse_extended_with_steam", "operation": "cycle",
        "remaining": "2026-05-05T23:59:00+00:00",
        "lastNotification": None, "powerOn": True,
        "cycles": 999, "energyMonth": 999000,
    }
    out["dryer"] = {
        "status": "wrinkle_care", "operation": "cycle",
        "remaining": "2026-05-05T23:59:00+00:00",
        "lastNotification": None, "powerOn": True,
    }
    out["solar"] = {
        "currentKw": 18.4, "todayKwh": 188.8, "weekKwh": 1234.5,
        "lifetimeMwh": 999.9, "panelCount": 120,
    }
    return out


# ── Cell catalogues ───────────────────────────────────────────────────


def _swiss_cells() -> List[tuple[str, Box, List[Box]]]:
    """Returns (name, cell_box, allow_outside) for every Swiss region, where
    `allow_outside` is the other regions: ink there belongs to them."""
    L = layout.SWISS
    all_cells = [
        ("header", L.masthead),
        ("hero", L.hero),
        ("band", L.band),
        ("lower", L.lower),
        ("weather", L.weather),
        ("readings", L.readings),
        ("footer", L.colophon),
    ]
    cell_boxes = [b for _, b in all_cells]
    return [(name, box, [b for b in cell_boxes if b is not box])
            for name, box in all_cells]


def _editorial_cells() -> List[tuple[str, Box, List[Box]]]:
    L = layout.EDITORIAL
    rules = [L.body_left_rule, L.body_right_rule,
             L.masthead_thick_rule, L.masthead_hair_rule,
             L.masthead_pin_rule]
    all_cells = [
        ("masthead", L.masthead),
        ("body_left_rail", L.body_left_rail),
        ("body_lead", L.body_lead),
        ("body_right_rail", L.body_right_rail),
        ("colophon", L.colophon),
    ]
    cell_boxes = [b for _, b in all_cells]
    return [(name, box, rules + [b for b in cell_boxes if b is not box])
            for name, box in all_cells]


def _front_page_cells() -> List[tuple[str, Box, List[Box]]]:
    """The picture and the column share the page side by side; neither may cross over."""
    L = layout.FRONT_PAGE
    cells = [("masthead", L.masthead), ("picture", L.picture), ("column", L.column),
             ("strip", L.strip)]
    return [(name, box, [b for _, b in cells if b is not box]) for name, box in cells]


def _front_page_crossings(img: Image.Image) -> List[str]:
    """Ink in the gutters that separate the front page's fixed parts."""
    gutters = {"above the strip": (20, 436, 780, 439), "between the columns": (523, 104, 530, 436),
               "left margin": (0, 104, 14, 436), "right margin": (784, 0, 800, 480),
               "under the masthead": (20, 102, 780, 106)}
    grey = img.convert("L")
    return [f"ink {where}" for where, box in gutters.items()
            if grey.crop(box).getextrema()[0] < 128]


# ── Audit ─────────────────────────────────────────────────────────────


def _audit_one(img: Image.Image, name: str, design: str) -> List[str]:
    fails: List[str] = []
    cells = {"swiss": _swiss_cells, "editorial": _editorial_cells,
             "front_page": _front_page_cells}[design]()
    if design == "front_page":
        fails += [f"  {name} :: {crossing}" for crossing in _front_page_crossings(img)]
    for cell_name, box, allow in cells:
        bad = assert_box_clean(img, box, allow_outside=allow, band=2,
                                ink_threshold=50)
        if bad:
            fails.append(
                f"  {name} :: {cell_name} {box}: "
                f"{len(bad)} stray ink pixels (first 3: {bad[:3]})"
            )
    return fails


def audit() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/eink_audit",
                        help="output directory for rendered PNGs")
    parser.add_argument("--debug-outlines", action="store_true",
                        help="also render with EINK_DEBUG_OUTLINES=1")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)

    base = _base_state()
    sauna = _sauna_state(base)
    stress = _stress_state(base)

    zero = copy.deepcopy(base)
    zero["coffee"] = {"cupsToday": 0}
    singles = _single_activity_states(base)
    states = [("calm", base), ("sauna", sauna), ("stress", stress),
              ("zero_coffee", zero), ("unavailable", unavailable_ha_shape()),
              *singles.items(), *_shared_states(base, singles).items()]
    fails: List[str] = []

    for design in ("editorial", "swiss", "front_page"):
        for palette in ("six", "bw"):
            for state_name, ha in states:
                img = render_eink_image(
                    design, palette, ha,
                    tz_name="America/New_York", use_cache=False,
                )
                path = os.path.join(
                    args.out, f"{design}_{palette}_{state_name}.png",
                )
                img.save(path)
                tag = f"{design}/{palette}/{state_name}"
                cell_fails = _audit_one(img, tag, design)
                if cell_fails:
                    fails.extend(cell_fails)
                    print(f"FAIL {tag}: {len(cell_fails)} cells overflow")
                else:
                    print(f"  ok {tag}")

    if args.debug_outlines:
        os.environ["EINK_DEBUG_OUTLINES"] = "1"
        # Reload the draw module to pick up the env var.
        import importlib
        from backend.services.eink.pillow import draw as _draw, swiss, editorial
        importlib.reload(_draw)
        importlib.reload(swiss)
        importlib.reload(editorial)
        for design in ("editorial", "swiss"):
            img = render_eink_image(
                design, "six", sauna, tz_name="America/New_York",
                use_cache=False,
            )
            img.save(os.path.join(args.out, f"DEBUG_{design}_sauna.png"))
        print(f"debug-outline renders -> {args.out}/DEBUG_*.png")

    if fails:
        print()
        print(f"OVERFLOWS: {len(fails)}")
        for line in fails:
            print(line)
        return 1
    print()
    print("All cells clean.")
    return 0


if __name__ == "__main__":
    sys.exit(audit())
