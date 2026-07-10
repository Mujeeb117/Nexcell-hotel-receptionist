"""
database.py
------------
SQLite persistence layer for the Hotel Receptionist assistant.

Tables
------
rooms        : room inventory (type, price, features, total count)
bookings     : guest bookings referencing a room type and date range
guests       : guest contact details captured during booking
faqs         : simple FAQ knowledge base used by the FAQ Search tool

The schema is intentionally small and readable — this is a technical
assessment, not a production hotel PMS. Swap `DB_PATH` for Postgres/Mongo
in a real deployment (see README "Scalability" section).
"""

import asyncio
import os
from datetime import date
from pathlib import Path

import aiosqlite

DB_PATH = Path(__file__).parent.parent / "data" / "hotel.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    room_type   TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    price_per_night REAL NOT NULL,
    total_rooms INTEGER NOT NULL,
    max_guests  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS guests (
    guest_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    email       TEXT,
    phone       TEXT
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    guest_id    INTEGER NOT NULL,
    room_type   TEXT NOT NULL,
    check_in    TEXT NOT NULL,
    check_out   TEXT NOT NULL,
    num_guests  INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'confirmed',  -- confirmed / cancelled
    FOREIGN KEY (guest_id) REFERENCES guests(guest_id),
    FOREIGN KEY (room_type) REFERENCES rooms(room_type)
);

CREATE TABLE IF NOT EXISTS faqs (
    faq_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    keywords    TEXT NOT NULL  -- space separated keywords for naive search
);
"""

SEED_ROOMS = [
    ("Standard",  "Cozy queen room, city view", 90.0, 20, 2),
    ("Deluxe",    "King bed, lounge access, sea-facing balcony", 150.0, 12, 2),
    ("Suite",     "Separate living area, jacuzzi, premium view", 260.0, 6, 4),
    ("Family",    "Two queen beds, connecting room option", 180.0, 8, 5),
]

SEED_FAQS = [
    ("What time is check-in?", "Check-in is from 3:00 PM. Early check-in is subject to availability.", "check in checkin time arrival"),
    ("What time is check-out?", "Check-out is by 11:00 AM. Late check-out can be arranged for a small fee.", "check out checkout time departure"),
    ("Do you have free WiFi?", "Yes, complimentary high-speed WiFi is available throughout the hotel.", "wifi internet wireless"),
    ("Is breakfast included?", "Breakfast is included with Deluxe and Suite bookings; available as an add-on for Standard and Family rooms.", "breakfast food included meal"),
    ("Do you allow pets?", "We are pet-friendly for small pets under 15kg, with a one-time cleaning fee of $30.", "pet pets dog cat animal"),
    ("Is there parking?", "Yes, we offer free on-site parking for all guests.", "parking car valet"),
    ("Do you have a pool or gym?", "Yes, the hotel has a rooftop pool and a 24-hour gym.", "pool gym fitness swim"),
    ("What is the cancellation policy?", "Free cancellation up to 48 hours before check-in; after that, one night is charged.", "cancel cancellation refund policy"),
]


async def init_db(reset: bool = False) -> None:
    """Create tables and seed data if the database doesn't exist yet."""
    os.makedirs(DB_PATH.parent, exist_ok=True)
    if reset and DB_PATH.exists():
        DB_PATH.unlink()

    first_run = not DB_PATH.exists()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        if first_run:
            await db.executemany(
                "INSERT INTO rooms (room_type, description, price_per_night, total_rooms, max_guests) VALUES (?,?,?,?,?)",
                SEED_ROOMS,
            )
            await db.executemany(
                "INSERT INTO faqs (question, answer, keywords) VALUES (?,?,?)",
                SEED_FAQS,
            )
            await db.commit()


async def get_connection() -> aiosqlite.Connection:
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    return conn


if __name__ == "__main__":
    asyncio.run(init_db(reset=True))
    print(f"Database initialised at {DB_PATH}")
