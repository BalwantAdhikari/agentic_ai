"""The concierge agent: an MCP client plus a hand-written tool-calling loop.

Per guest request:
  1. send the session history + tools to Gemini
  2. if Gemini asks for tools: inject the session context, run the approval gate
     for tools listed in config, call the MCP server, feed results back
  3. repeat until Gemini answers in text, or `max_steps` tool iterations are used up
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Awaitable, Callable

from google import genai
from google.genai import errors, types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.context import GuestContext
from agent.trace import Tracer

# Fields the client controls on top of the session context: `dry_run` lets the
# approval gate validate a request before asking the guest.
CLIENT_ONLY_FIELDS = ["dry_run"]

STEP_LIMIT_MESSAGE = (
    "Sorry, I couldn't finish that request within the limit of {n} tool step(s), so I stopped to avoid looping. "
    "Please try again, or ask in a simpler way."
)

SYSTEM_PROMPT = """You are the concierge assistant for Sunrise Hostel. You are chatting with {name}, a guest who is already logged in. Today is {today}.

You can help only with this guest's own booking: looking it up, and requesting check-in or checkout. Use the tools for every booking fact; never guess dates, rooms or status.
- The app already knows who the guest is. Never ask for a guest id or room number.
- If the guest asks about a specific room number, pass it as `room` to get_my_booking and let the app decide whether they may see it; don't refuse on your own.
- If the guest wants a check-in or checkout but hasn't said which, ask which one before calling any tool.
- Convert relative times ("tomorrow at 7 am") to an ISO date-time using today's date.
- Check-in and checkout need the guest's approval. The app shows the guest an approve/reject prompt when you call the tool, so don't ask for confirmation yourself first. A result with "applied" means the guest already approved and the change is done; a "rejected_by_guest" error means nothing changed.
- If a tool returns an error (not found, access denied, invalid action), explain it plainly and say what the guest can do instead.
- Politely decline anything unrelated to the guest's booking (weather, travel tips, other guests, general questions) in one or two sentences.
Keep replies short and friendly."""

Approver = Callable[[dict], Awaitable[bool]]


class ConciergeAgent:
    def __init__(self, config: dict, guest: GuestContext, approver: Approver, tracer: Tracer, server_script: Path, bookings_file: Path):
        self.config = config
        self.guest = guest
        self.approver = approver
        self.tracer = tracer
        self.server_script = server_script
        self.bookings_file = bookings_file
        self.client = genai.Client(  # reads GEMINI_API_KEY
            http_options=types.HttpOptions(timeout=int(config.get("request_timeout_s", 60)) * 1000),
        )
        self.messages: list[types.Content] = []  # short-term memory for the session
        self.tools: list[types.FunctionDeclaration] = []
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None

    # ---- MCP connection -------------------------------------------------

    async def __aenter__(self) -> "ConciergeAgent":
        env = {
            **os.environ,
            "HOSTEL_BOOKINGS_FILE": str(self.bookings_file),
            "HOSTEL_TODAY": self.config.get("today") or "",
        }
        params = StdioServerParameters(command=sys.executable, args=[str(self.server_script)], env=env)
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        listed = await self.session.list_tools()
        self.tools = [self._to_model_tool(t) for t in listed.tools]
        self.tracer.log("mcp_connected", tools=[t.name for t in self.tools], guest=self.guest.name, room=self.guest.room)
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    def _hidden_fields(self) -> list[str]:
        return list(self.config.get("context_fields", [])) + CLIENT_ONLY_FIELDS

    def _to_model_tool(self, tool) -> types.FunctionDeclaration:
        """Convert an MCP tool to a Gemini function declaration, removing fields the model must never supply."""
        schema = copy.deepcopy(tool.input_schema)
        hidden = self._hidden_fields()
        for field in hidden:
            schema.get("properties", {}).pop(field, None)
        schema["required"] = [f for f in schema.get("required", []) if f not in hidden]
        return types.FunctionDeclaration(name=tool.name, description=tool.description or "", parameters_json_schema=schema)

    # ---- tool execution -------------------------------------------------

    async def _call_mcp(self, name: str, args: dict) -> tuple[str, bool]:
        result = await self.session.call_tool(name, args)
        text = "\n".join(c.text for c in result.content if getattr(c, "type", None) == "text")
        return text, bool(result.is_error)

    async def _run_tool(self, name: str, model_input: dict) -> tuple[str, bool]:
        # Context injection: drop anything the model sent for hidden fields, then
        # overwrite with values from the logged-in session.
        args = {k: v for k, v in model_input.items() if k not in self._hidden_fields()}
        args.update(self.guest.tool_fields())
        self.tracer.log("tool_call", tool=name, model_input=model_input, sent_to_mcp=args)

        try:
            if name in self.config.get("approval_required", []):
                # Validate first so invalid requests are refused without bothering the guest.
                preview, is_error = await self._call_mcp(name, {**args, "dry_run": True})
                preview_data = json.loads(preview) if not is_error else {}
                if is_error or not preview_data.get("ok"):
                    self.tracer.log("tool_result", tool=name, result=preview, note="refused during validation, no approval asked")
                    return preview, is_error

                approved = await self.approver(preview_data["proposal"])
                self.tracer.log("approval", tool=name, proposal=preview_data["proposal"], decision="approved" if approved else "rejected")
                if not approved:
                    return json.dumps({"ok": False, "error": "rejected_by_guest", "message": "The guest rejected this action. Nothing was changed."}), False

            text, is_error = await self._call_mcp(name, args)
        except Exception as exc:
            text, is_error = f"Tool '{name}' failed: {exc}", True
        self.tracer.log("tool_result", tool=name, result=text, is_error=is_error)
        return text, is_error

    # ---- the agent loop -------------------------------------------------

    def _add_user_text(self, text: str) -> None:
        # If the previous turn stopped right after tool results (step limit), merge
        # into that user message so roles keep alternating.
        if self.messages and self.messages[-1].role == "user":
            self.messages[-1].parts.append(types.Part.from_text(text=text))
        else:
            self.messages.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))

    async def _call_model(self) -> types.GenerateContentResponse:
        # The free tier allows a few requests per minute and is sometimes overloaded:
        # on a rate limit wait the delay Google suggests, on a temporary 503/504 wait
        # a few seconds, and retry (twice at most) instead of failing the turn.
        for attempt in range(3):
            try:
                return await self.client.aio.models.generate_content(
                    model=self.config["model"],
                    contents=self.messages,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT.format(name=self.guest.name, today=self.config.get("today") or "today"),
                        tools=[types.Tool(function_declarations=self.tools)],
                        # The SDK can run tools itself; turn that off so this loop stays in control.
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                )
            except errors.APIError as exc:
                if attempt == 2:
                    raise
                if exc.code in (503, 504):
                    wait = 5
                else:
                    delay = re.search(r"retryDelay'?:\s*'?(\d+)", str(exc))
                    if exc.code != 429 or not delay or int(delay.group(1)) > 60:
                        raise
                    wait = int(delay.group(1)) + 1
                self.tracer.log("retrying", status=exc.code, retry_in_s=wait)
                await asyncio.sleep(wait)

    async def handle(self, user_text: str) -> str:
        self.tracer.log("user", text=user_text)
        self._add_user_text(user_text)
        max_steps = int(self.config.get("max_steps", 5))

        for step in range(1, max_steps + 1):
            try:
                response = await self._call_model()
            except errors.APIError as exc:
                self.tracer.log("api_error", status=exc.code, message=str(exc))
                if exc.code == 429:
                    return "The assistant is busy right now (rate limit). Please try again in a minute."
                return "Sorry, something went wrong on my side. Please try again."
            except Exception as exc:  # network problems
                self.tracer.log("api_error", message=str(exc))
                return "Sorry, I can't reach the assistant service right now. Please try again in a moment."

            candidate = response.candidates[0] if response.candidates else None
            calls = response.function_calls or []
            finish = candidate.finish_reason.name if candidate and candidate.finish_reason else None
            self.tracer.log("model", step=step, finish_reason=finish, tool_calls=[c.name for c in calls])

            if candidate is None or candidate.content is None or not candidate.content.parts:
                return "Sorry, I can't help with that. I can help with your booking, check-in or checkout."

            # Append the model turn unchanged (keeps Gemini's thought signatures for the next call).
            self.messages.append(candidate.content)
            if not calls:
                reply = (response.text or "").strip()
                self.tracer.log("final", step=step, reply=reply)
                return reply or "Sorry, I didn't get that. Could you rephrase?"

            results = []
            for call in calls:
                text, is_error = await self._run_tool(call.name, dict(call.args or {}))
                results.append(types.Part(function_response=types.FunctionResponse(
                    id=call.id, name=call.name, response={"error" if is_error else "output": text})))
            self.messages.append(types.Content(role="user", parts=results))

        self.tracer.log("step_limit", max_steps=max_steps)
        return STEP_LIMIT_MESSAGE.format(n=max_steps)
