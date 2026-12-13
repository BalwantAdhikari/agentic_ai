"""Sunrise Hostel MCP server.

Exposes two kinds of tools over MCP (stdio):
  * get_my_booking         - read-only lookup, runs without approval
  * change_booking_status  - check-in / checkout, gated by human approval in the client

`guest_id`, `session_room` and `dry_run` are filled in by the client app, never by
the model: the client strips them from the schemas it shows the model and
overwrites them on every call (see agent/loop.py).
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer

BOOKINGS_FILE = Path(os.environ.get("HOSTEL_BOOKINGS_FILE", Path(__file__).parent.parent / "data" / "bookings.json"))
TODAY = os.environ.get("HOSTEL_TODAY") or date.today().isoformat()

server = MCPServer("sunrise-hostel")


def _load() -> dict:
    return json.loads(BOOKINGS_FILE.read_text(encoding="utf-8"))


def _save(data: dict) -> None:
    BOOKINGS_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _find(data: dict, guest_id: str) -> dict | None:
    return next((b for b in data["bookings"] if b["guest_id"] == guest_id), None)


def _public(booking: dict) -> dict:
    return {k: booking[k] for k in ("name", "room", "check_in_date", "checkout_date", "status", "requested_time")}


def _error(code: str, message: str) -> dict:
    return {"ok": False, "error": code, "message": message}


@server.tool()
def get_my_booking(guest_id: str, session_room: str, room: str | None = None) -> dict:
    """Look up the logged-in guest's own booking: room, check-in date, checkout date and status.

    Call this whenever the guest asks about their room, dates or booking status.
    `room` is optional: pass it only if the guest explicitly asks about a specific
    room number. Guests may only see their own booking.
    """
    try:
        if room is not None and str(room).strip() != session_room:
            return _error(
                "access_denied",
                f"Guests can only view their own booking. The logged-in session does not have access to room {room}.",
            )
        booking = _find(_load(), guest_id)
        if booking is None:
            return _error("booking_not_found", "No booking was found for the logged-in guest.")
        return {"ok": True, "today": TODAY, "booking": _public(booking)}
    except Exception as exc:  # never crash the server on bad data
        return _error("internal_error", f"Could not read bookings: {exc}")


@server.tool()
def change_booking_status(
    guest_id: str,
    session_room: str,
    action: Literal["check-in", "checkout"],
    requested_time: str | None = None,
    dry_run: bool = False,
) -> dict:
    """Request check-in or checkout for the logged-in guest. Changes the booking, so the app asks the guest to approve first.

    `action` must be "check-in" or "checkout"; if the guest has not said which, ask them
    instead of guessing. `requested_time` is the time the guest asked for, as an ISO
    date-time (e.g. "2026-12-14T07:00"), or omit it for "now".
    """
    try:
        data = _load()
        booking = _find(data, guest_id)
        if booking is None:
            return _error("booking_not_found", "No booking was found for the logged-in guest.")
        if booking["room"] != session_room:
            return _error("access_denied", "The booking does not belong to the logged-in session.")

        if requested_time:
            try:
                when = datetime.fromisoformat(requested_time)
            except ValueError:
                return _error("invalid_time", f"'{requested_time}' is not a valid date-time. Use e.g. 2026-12-14T07:00.")
            if when.date().isoformat() < TODAY:
                return _error("invalid_time", "The requested time is in the past.")
        status = booking["status"]

        if action == "check-in":
            if status == "checked-in":
                return _error("invalid_action", "The guest is already checked in.")
            if status == "checked-out":
                return _error("invalid_action", "This booking has already been checked out; it cannot be checked in again.")
            on_date = when.date().isoformat() if requested_time else TODAY
            if on_date < booking["check_in_date"]:
                return _error("invalid_action", f"Check-in opens on {booking['check_in_date']}; it cannot be done on {on_date}.")
            new_status = "checked-in"
        elif action == "checkout":
            if status == "booked":
                return _error("invalid_action", "The guest has not checked in yet, so they cannot check out.")
            if status == "checked-out":
                return _error("invalid_action", "The guest has already checked out.")
            new_status = "checked-out"
        else:
            return _error("invalid_action", f"Unknown action '{action}'. Use 'check-in' or 'checkout'.")

        proposal = {
            "action": action,
            "room": booking["room"],
            "guest": booking["name"],
            "current_status": status,
            "new_status": new_status,
            "requested_time": requested_time or "now",
        }
        if dry_run:
            return {"ok": True, "dry_run": True, "proposal": proposal}

        booking["status"] = new_status
        booking["requested_time"] = requested_time
        _save(data)
        return {"ok": True, "message": f"Approved by the guest and done: {action} recorded.", "applied": proposal, "booking": _public(booking)}
    except Exception as exc:
        return _error("internal_error", f"Could not update the booking: {exc}")


if __name__ == "__main__":
    server.run("stdio")
