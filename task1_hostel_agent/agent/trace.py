"""Append-only JSONL trace of everything the agent does, echoed to the console."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

DIM, RESET = "\033[2m", "\033[0m"


class Tracer:
    def __init__(self, trace_dir: Path, echo: bool = True):
        trace_dir.mkdir(parents=True, exist_ok=True)
        self.path = trace_dir / f"session-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
        self.echo = echo

    def log(self, event: str, **data) -> None:
        record = {"ts": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
        if self.echo:
            print(f"{DIM}  [trace] {event}: {json.dumps(data, default=str)}{RESET}")
