"""Command-line chat for the Sunrise Hostel concierge.

    uv run python -m agent.cli --room 305              # interactive chat as the guest in room 305
    uv run python -m agent.cli --room 305 --max-steps 1
    uv run python -m agent.cli --room 305 --prompts prompts/reference.txt
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
from pathlib import Path

import yaml
from dotenv import load_dotenv

from agent.context import login
from agent.loop import ConciergeAgent
from agent.trace import Tracer

ROOT = Path(__file__).resolve().parent.parent
SEED_FILE = ROOT / "data" / "bookings.json"
RUNTIME_FILE = ROOT / "data" / "runtime" / "bookings.json"

BOLD, CYAN, YELLOW, RESET = "\033[1m", "\033[36m", "\033[33m", "\033[0m"


async def ask_approval(proposal: dict) -> bool:
    print(f"\n{YELLOW}{BOLD}APPROVAL NEEDED{RESET}{YELLOW}: {proposal['action']} for {proposal['guest']} "
          f"(room {proposal['room']}), {proposal['current_status']} -> {proposal['new_status']}, "
          f"time: {proposal['requested_time']}{RESET}")
    while True:
        answer = (await asyncio.to_thread(input, f"{YELLOW}Approve? [y/n]: {RESET}")).strip().lower()
        if answer in ("y", "yes", "approve"):
            return True
        if answer in ("n", "no", "reject"):
            return False


async def main() -> None:
    parser = argparse.ArgumentParser(description="Sunrise Hostel concierge agent")
    parser.add_argument("--room", default="305", help="room of the logged-in guest (simulates the app session)")
    parser.add_argument("--max-steps", type=int, help="override max tool iterations per request")
    parser.add_argument("--prompts", type=Path, help="file with one guest message per line, run non-interactively")
    parser.add_argument("--reset", action="store_true", help="restore bookings from data/bookings.json")
    parser.add_argument("--quiet", action="store_true", help="don't echo trace events to the console")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if args.max_steps is not None:
        config["max_steps"] = args.max_steps

    if args.reset or not RUNTIME_FILE.exists():
        RUNTIME_FILE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SEED_FILE, RUNTIME_FILE)

    guest = login(RUNTIME_FILE, args.room)
    tracer = Tracer(ROOT / "traces", echo=not args.quiet)
    print(f"{BOLD}Sunrise Hostel concierge{RESET} - logged in as {guest.name} (room {guest.room}). "
          f"max_steps={config['max_steps']}. Type 'exit' to quit.\n")

    async with ConciergeAgent(config, guest, ask_approval, tracer, ROOT / "server" / "mcp_server.py", RUNTIME_FILE) as agent:
        scripted = [l.strip() for l in args.prompts.read_text(encoding="utf-8").splitlines() if l.strip()] if args.prompts else None
        while True:
            if scripted is not None:
                if not scripted:
                    break
                text = scripted.pop(0)
                print(f"{BOLD}Guest:{RESET} {text}")
            else:
                text = (await asyncio.to_thread(input, f"{BOLD}Guest:{RESET} ")).strip()
                if text.lower() in ("exit", "quit"):
                    break
                if not text:
                    continue
            reply = await agent.handle(text)
            print(f"{CYAN}{BOLD}Concierge:{RESET} {reply}\n")

    print(f"Trace saved to {tracer.path.relative_to(ROOT)}")


if __name__ == "__main__":
    asyncio.run(main())
