"""Guest context supplied by the app (the logged-in session), never by the model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GuestContext:
    guest_id: str
    room: str
    name: str

    def tool_fields(self) -> dict:
        """Values injected into every MCP tool call, overriding anything the model sent."""
        return {"guest_id": self.guest_id, "session_room": self.room}


def login(bookings_file: Path, room: str) -> GuestContext:
    """Simulate the app's login: resolve the guest for a room from the bookings file."""
    bookings = json.loads(bookings_file.read_text(encoding="utf-8"))["bookings"]
    match = next((b for b in bookings if b["room"] == room), None)
    if match is None:
        raise SystemExit(f"No guest is booked in room {room}.")
    return GuestContext(guest_id=match["guest_id"], room=match["room"], name=match["name"])
