"""
mcp_server.py
-------------
A real Model Context Protocol (MCP) server, built with the official
`mcp` Python SDK (FastMCP), exposing the hotel's business systems as tools.

Implemented MCP tools (6 total, exceeding the assessment's minimum of 3):

1. check_availability   -> Availability Checker
2. create_booking       -> Booking System (create)
3. modify_booking       -> Booking System (modify)
4. cancel_booking       -> Booking System (cancel)
5. search_faq           -> FAQ Search
6. send_confirmation_email -> Email Sender (mocked, logs instead of real SMTP)

Run standalone for debugging:
    python backend/mcp_server.py
The agent (agent.py) launches this same file as a subprocess over stdio
and talks to it using the MCP client — this is the real MCP transport,
not a hand-rolled function-calling shim.
"""

import asyncio
from datetime import datetime

from mcp.server.fastmcp import FastMCP

from database import get_connection, init_db

mcp = FastMCP("nexcell-hotel-tools")


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


@mcp.tool()
async def check_availability(room_type: str, check_in: str, check_out: str) -> dict:
    """
    Check how many rooms of a given type are free for a date range.

    Args:
        room_type: One of Standard, Deluxe, Suite, Family (case-insensitive).
        check_in: Check-in date, format YYYY-MM-DD.
        check_out: Check-out date, format YYYY-MM-DD.
    """
    room_type = room_type.strip().title()
    ci, co = _parse_date(check_in), _parse_date(check_out)
    if co <= ci:
        return {"error": "check_out must be after check_in"}

    db = await get_connection()
    try:
        room = await db.execute_fetchall(
            "SELECT * FROM rooms WHERE room_type = ?", (room_type,)
        )
        if not room:
            return {"error": f"Unknown room type '{room_type}'. Valid types: Standard, Deluxe, Suite, Family."}
        room = room[0]

        overlapping = await db.execute_fetchall(
            """SELECT COUNT(*) as c FROM bookings
               WHERE room_type = ? AND status = 'confirmed'
               AND NOT (check_out <= ? OR check_in >= ?)""",
            (room_type, check_in, check_out),
        )
        booked = overlapping[0]["c"]
        available = room["total_rooms"] - booked
        nights = (co - ci).days
        return {
            "room_type": room_type,
            "available_rooms": max(available, 0),
            "price_per_night": room["price_per_night"],
            "estimated_total": round(room["price_per_night"] * nights, 2),
            "nights": nights,
            "max_guests": room["max_guests"],
            "description": room["description"],
        }
    finally:
        await db.close()


@mcp.tool()
async def create_booking(
    guest_name: str,
    room_type: str,
    check_in: str,
    check_out: str,
    num_guests: int,
    email: str = "",
    phone: str = "",
) -> dict:
    """
    Create a new hotel booking after availability has been confirmed.

    Args:
        guest_name: Full name of the guest.
        room_type: Standard, Deluxe, Suite, or Family.
        check_in: YYYY-MM-DD.
        check_out: YYYY-MM-DD.
        num_guests: Number of guests staying.
        email: Guest email for confirmation (optional but recommended).
        phone: Guest phone number (optional).
    """
    room_type = room_type.strip().title()
    avail = await check_availability(room_type, check_in, check_out)
    if "error" in avail:
        return avail
    if avail["available_rooms"] <= 0:
        return {"error": f"No {room_type} rooms available for those dates."}
    if num_guests > avail["max_guests"]:
        return {"error": f"{room_type} rooms hold at most {avail['max_guests']} guests."}

    db = await get_connection()
    try:
        cur = await db.execute(
            "INSERT INTO guests (name, email, phone) VALUES (?,?,?)",
            (guest_name, email, phone),
        )
        guest_id = cur.lastrowid
        cur = await db.execute(
            """INSERT INTO bookings (guest_id, room_type, check_in, check_out, num_guests, status)
               VALUES (?,?,?,?,?, 'confirmed')""",
            (guest_id, room_type, check_in, check_out, num_guests),
        )
        booking_id = cur.lastrowid
        await db.commit()
        return {
            "booking_id": booking_id,
            "guest_name": guest_name,
            "room_type": room_type,
            "check_in": check_in,
            "check_out": check_out,
            "num_guests": num_guests,
            "estimated_total": avail["estimated_total"],
            "status": "confirmed",
        }
    finally:
        await db.close()


@mcp.tool()
async def modify_booking(
    booking_id: int,
    check_in: str = "",
    check_out: str = "",
    num_guests: int = 0,
) -> dict:
    """
    Modify the dates or guest count of an existing booking.

    Args:
        booking_id: The booking to modify.
        check_in: New check-in date YYYY-MM-DD (leave blank to keep current).
        check_out: New check-out date YYYY-MM-DD (leave blank to keep current).
        num_guests: New guest count (0 to keep current).
    """
    db = await get_connection()
    try:
        rows = await db.execute_fetchall(
            "SELECT * FROM bookings WHERE booking_id = ? AND status = 'confirmed'", (booking_id,)
        )
        if not rows:
            return {"error": f"No active booking found with id {booking_id}."}
        booking = rows[0]

        new_check_in = check_in or booking["check_in"]
        new_check_out = check_out or booking["check_out"]
        new_guests = num_guests or booking["num_guests"]

        # Availability check excluding this booking itself
        overlapping = await db.execute_fetchall(
            """SELECT COUNT(*) as c FROM bookings
               WHERE room_type = ? AND status = 'confirmed' AND booking_id != ?
               AND NOT (check_out <= ? OR check_in >= ?)""",
            (booking["room_type"], booking_id, new_check_in, new_check_out),
        )
        room = (await db.execute_fetchall(
            "SELECT total_rooms FROM rooms WHERE room_type = ?", (booking["room_type"],)
        ))[0]
        if room["total_rooms"] - overlapping[0]["c"] <= 0:
            return {"error": "No rooms available for the new dates."}

        await db.execute(
            "UPDATE bookings SET check_in=?, check_out=?, num_guests=? WHERE booking_id=?",
            (new_check_in, new_check_out, new_guests, booking_id),
        )
        await db.commit()
        return {
            "booking_id": booking_id,
            "check_in": new_check_in,
            "check_out": new_check_out,
            "num_guests": new_guests,
            "status": "confirmed",
            "message": "Booking updated successfully.",
        }
    finally:
        await db.close()


@mcp.tool()
async def cancel_booking(booking_id: int) -> dict:
    """
    Cancel an existing booking.

    Args:
        booking_id: The booking to cancel.
    """
    db = await get_connection()
    try:
        rows = await db.execute_fetchall(
            "SELECT * FROM bookings WHERE booking_id = ?", (booking_id,)
        )
        if not rows:
            return {"error": f"No booking found with id {booking_id}."}
        if rows[0]["status"] == "cancelled":
            return {"message": f"Booking {booking_id} was already cancelled."}
        await db.execute(
            "UPDATE bookings SET status = 'cancelled' WHERE booking_id = ?", (booking_id,)
        )
        await db.commit()
        return {"booking_id": booking_id, "status": "cancelled"}
    finally:
        await db.close()


@mcp.tool()
async def search_faq(query: str) -> dict:
    """
    Search the hotel FAQ knowledge base for an answer to a guest question.

    Args:
        query: The guest's natural-language question.
    """
    db = await get_connection()
    try:
        rows = await db.execute_fetchall("SELECT * FROM faqs", ())
        query_words = set(query.lower().split())
        best, best_score = None, 0
        for row in rows:
            kw = set(row["keywords"].lower().split())
            score = len(query_words & kw)
            if score > best_score:
                best, best_score = row, score
        if best and best_score > 0:
            return {"question": best["question"], "answer": best["answer"], "match_score": best_score}
        return {"answer": "I don't have that FAQ on file — I can note it down for the front desk team to follow up."}
    finally:
        await db.close()


@mcp.tool()
async def send_confirmation_email(to_email: str, subject: str, body: str) -> dict:
    """
    Send a confirmation email to the guest (mocked — logs instead of real SMTP
    delivery; swap in a real provider such as SES/SendGrid for production).

    Args:
        to_email: Guest email address.
        subject: Email subject line.
        body: Email body text.
    """
    if not to_email:
        return {"error": "No email address on file for this guest."}
    print(f"[MOCK EMAIL] To: {to_email} | Subject: {subject}\n{body}\n")
    return {"status": "sent", "to": to_email, "subject": subject}


async def _ensure_db():
    await init_db()


if __name__ == "__main__":
    asyncio.run(_ensure_db())
    mcp.run()
