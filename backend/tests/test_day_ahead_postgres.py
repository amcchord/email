"""Opt-in disposable-PostgreSQL check of which events Day Ahead picks for a day.

Set DAY_AHEAD_POSTGRES_TEST_URL to a freshly migrated disposable database. Never point
this at development or production data: it empties the users table.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.models.account import GoogleAccount
from backend.models.calendar import CalendarEvent
from backend.models.user import User
from backend.services.eink import day_client as dc

DATABASE_URL = os.getenv("DAY_AHEAD_POSTGRES_TEST_URL")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not DATABASE_URL,
        reason="requires DAY_AHEAD_POSTGRES_TEST_URL for disposable PostgreSQL",
    ),
]
NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 28, 12, tzinfo=NY)


def _at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=NY).astimezone(timezone.utc)


async def test_a_day_holds_only_its_own_events():
    timed = {
        "ends at midnight": (_at(27, 23), _at(28, 0)),
        "from last night": (_at(27, 23), _at(28, 1)),
        "no length": (_at(28, 0), _at(28, 0)),
        "into tomorrow": (_at(28, 22), _at(29, 1)),
        "tomorrow": (_at(29, 0), _at(29, 1)),
        "next week": (_at(31, 9), _at(31, 10)),
    }
    allday = {
        "yesterday's birthday": ("2026-12-27", "2026-12-28"),
        "today's birthday": ("2026-12-28", "2026-12-29"),
        "all week": ("2026-12-26", "2027-01-02"),
        "tomorrow's birthday": ("2026-12-29", "2026-12-30"),
    }
    engine = create_async_engine(DATABASE_URL, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE"))
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            user = User(username="day-ahead")
            db.add(user)
            await db.flush()
            account = GoogleAccount(user_id=user.id, email="day@example.test")
            db.add(account)
            await db.flush()
            db.add_all([
                CalendarEvent(account_id=account.id, google_event_id=title, summary=title,
                              start_time=start, end_time=end, is_all_day=False)
                for title, (start, end) in timed.items()
            ] + [
                CalendarEvent(account_id=account.id, google_event_id=title, summary=title,
                              start_date=start, end_date=end, is_all_day=True)
                for title, (start, end) in allday.items()
            ])
            await db.flush()

            async def titles(day):
                midnight = datetime(2026, 12, day, tzinfo=NY)
                return [e.summary for e in await dc._events_on(db, [account.id], midnight)]

            assert await titles(28) == [
                "from last night", "no length", "into tomorrow", "all week", "today's birthday"]
            first = await dc._build_tomorrow_first(db, [account.id], NY, NOW)
            assert (first["start"], first["title"]) == ("12", "tomorrow")
            # Nothing is timed on the 30th, however soon the next event is.
            first = await dc._build_tomorrow_first(db, [account.id], NY, NOW.replace(day=29))
            assert (first["start"], first["title"]) == ("All day", "all week")
    finally:
        await engine.dispose()
