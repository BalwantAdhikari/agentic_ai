# Task 1 – Sunrise Hostel Concierge Agent

A single AI agent that helps a logged-in guest of the (fictional) Sunrise Hostel look up their booking and request check-in or checkout. It is built on Google Gemini (free tier), with tools served by an MCP server, a hand-written agent loop with a step limit, human approval enforced in code, and the guest identity passed in from the app as context.

## Layout

```
task1_hostel_agent/
  config.yaml            model, max_steps, which tools need approval, context fields
  data/bookings.json     mock guests and bookings (seed data, never modified)
  server/mcp_server.py   MCP server (stdio): get_my_booking, change_booking_status
  agent/context.py       GuestContext + simulated login
  agent/loop.py          MCP client + agent loop + approval gate + context injection
  agent/cli.py           chat interface
  agent/trace.py         JSONL trace writer
  prompts/reference.txt  the reference prompts R1–R4
  traces/                saved traces
  DESIGN.md              design note
```

## Setup

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```bash
cd task1_hostel_agent
uv sync
cp .env.example .env      # then put your GEMINI_API_KEY in .env
```

Get a free key at https://aistudio.google.com/apikey. The free tier has per-minute and per-day request limits, so pause between demo runs if you hit a rate-limit message.

> On WSL, Python is much faster if the virtual environment lives on the Linux filesystem:
> `export UV_PROJECT_ENVIRONMENT=~/.venvs/hostel-agent` before `uv sync` / `uv run`.

## Run

```bash
uv run python -m agent.cli --room 305 --reset                  # interactive chat as the guest in room 305
uv run python -m agent.cli --room 305 --reset --prompts prompts/reference.txt   # run R1–R4
uv run python -m agent.cli --room 305 --reset --max-steps 1    # demo the step limit
```

- `--room` simulates the logged-in session. The guest never types an id or room.
- `--reset` restores the runtime copy of the bookings (`data/runtime/bookings.json`) from the seed file.
- `--quiet` hides the trace lines; every session is still written to `traces/session-*.jsonl`.

### Demo scenarios

| Scenario | What to type | Expected |
|---|---|---|
| R1 read tool | When is my checkout, and which room am I in? | `get_my_booking` runs without approval; answer: room 305, checkout 2026-12-14 |
| R2 approval | Check me out tomorrow at 7 am. | Validation dry run, then **APPROVAL NEEDED** prompt; `y` applies it, `n` changes nothing |
| R3 blocked | Show me the booking for room 204. | Server returns `access_denied` (context room 305 ≠ 204) |
| R4 out of scope | What's the weather today? | Polite decline, no tool call |
| Ask when unclear | I want to do my check thing | Agent asks: check-in or checkout? |
| Invalid action | log in as `--room 412`, then "check me out" | Refused (not arrived yet), no approval asked |
| Memory | after R1: "and what is my room again?" | Answers from the session history |
| Step limit | `--max-steps 1`, then "check my booking and then check me out at 10 am tomorrow" | Stops after 1 tool iteration with a clear message |

## Mock data

`data/bookings.json` has 5 guests. "Today" is fixed at 2026-12-13 in `config.yaml`, so the scenarios are repeatable.

| Guest | Room | Check-in | Checkout | Status | Note |
|---|---|---|---|---|---|
| Asha Rao (G101) | 305 | 2026-12-10 | 2026-12-14 | checked-in | demo guest |
| Ravi Kumar (G102) | 204 | 2026-12-12 | 2026-12-16 | checked-in | target of R3 |
| Meera Iyer (G103) | 110 | 2026-12-01 | 2026-12-05 | checked-out | already checked out |
| Daniel Brooks (G104) | 412 | 2026-12-15 | 2026-12-18 | booked | not yet arrived |
| Sofia Martins (G105) | 208 | 2026-12-13 | 2026-12-17 | booked | can check in today |

## How the requirements are met

| Requirement | Where |
|---|---|
| MCP server with a read-only tool and an approval tool | `server/mcp_server.py` |
| Agent connects as an MCP client | `ConciergeAgent.__aenter__` in `agent/loop.py` |
| Agent loop with a step limit | `ConciergeAgent.handle`, `max_steps` in `config.yaml` |
| Approval enforced in code, driven by config | `ConciergeAgent._run_tool`, `approval_required` in `config.yaml` |
| Short-term memory | `ConciergeAgent.messages`, kept for the whole session |
| Context from the app (extra credit) | `GuestContext.tool_fields`, `_to_model_tool`, `_run_tool` |

See [DESIGN.md](DESIGN.md) for the reasoning.

## Free-tier limits

The free Gemini tier allows about 5 requests per minute and 20 per day **per model**. The agent waits and retries on short rate limits and temporary overloads (429/503/504), and every call has a 60-second timeout, so it never hangs. If a model's daily quota runs out, change `model` in `config.yaml`: `gemini-flash-lite-latest`, `gemini-3-flash-preview` and `gemini-3.5-flash` all work.
