"""
test_tools.py
-------------
Unit tests for the hotel MCP tools (database.py + mcp_server.py logic),
run directly against the tool functions (no MCP transport needed for
unit-level testing — see tests/test_mcp_transport.py for the wire-level
integration test).

Run with:  pytest tests/ -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

import database as db_module  # noqa: E402
import mcp_server as tools  # noqa: E402


@pytest.fixture(autouse=True)
async def fresh_db(tmp_path, monkeypatch):
    """Point the DB at a temp file so tests don't clobber real data."""
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "test_hotel.db")
    await db_module.init_db(reset=True)
    yield


@pytest.mark.asyncio
async def test_check_availability_valid_room():
    result = await tools.check_availability("standard", "2026-08-01", "2026-08-03")
    assert result["available_rooms"] == 20
    assert result["nights"] == 2
    assert result["estimated_total"] == pytest.approx(180.0)


@pytest.mark.asyncio
async def test_check_availability_unknown_room():
    result = await tools.check_availability("Penthouse", "2026-08-01", "2026-08-03")
    assert "error" in result


@pytest.mark.asyncio
async def test_check_availability_bad_dates():
    result = await tools.check_availability("Standard", "2026-08-05", "2026-08-01")
    assert "error" in result


@pytest.mark.asyncio
async def test_create_booking_reduces_availability():
    before = await tools.check_availability("Deluxe", "2026-09-01", "2026-09-03")
    booking = await tools.create_booking(
        "Test Guest", "Deluxe", "2026-09-01", "2026-09-03", 2, email="t@test.com"
    )
    assert booking["status"] == "confirmed"
    after = await tools.check_availability("Deluxe", "2026-09-01", "2026-09-03")
    assert after["available_rooms"] == before["available_rooms"] - 1


@pytest.mark.asyncio
async def test_create_booking_rejects_overcapacity():
    result = await tools.create_booking(
        "Test Guest", "Standard", "2026-09-01", "2026-09-03", 10
    )
    assert "error" in result


@pytest.mark.asyncio
async def test_modify_and_cancel_booking():
    booking = await tools.create_booking(
        "Modify Me", "Suite", "2026-10-01", "2026-10-03", 2, email="m@test.com"
    )
    modified = await tools.modify_booking(booking["booking_id"], num_guests=3)
    assert modified["num_guests"] == 3

    cancelled = await tools.cancel_booking(booking["booking_id"])
    assert cancelled["status"] == "cancelled"

    # cancelling twice should not error, just report already-cancelled
    again = await tools.cancel_booking(booking["booking_id"])
    assert "already cancelled" in again.get("message", "")


@pytest.mark.asyncio
async def test_search_faq_matches_keywords():
    result = await tools.search_faq("what time is check in")
    assert "3:00 PM" in result["answer"]


@pytest.mark.asyncio
async def test_search_faq_no_match():
    result = await tools.search_faq("do you sell spaceships")
    assert "answer" in result
    assert result.get("match_score") is None


@pytest.mark.asyncio
async def test_send_confirmation_email_requires_address():
    result = await tools.send_confirmation_email("", "Subject", "Body")
    assert "error" in result


@pytest.mark.asyncio
async def test_send_confirmation_email_success():
    result = await tools.send_confirmation_email("a@b.com", "Subject", "Body")
    assert result["status"] == "sent"
