"""
agent.py
--------
The conversational agent. Architecture:

  User message
      |
      v
  Claude (Anthropic API) -- with MCP tools bound as Claude "tools" --
      |  emits either: (a) plain text reply, or (b) a tool_use request
      v
  MCPToolRunner --> forwards the call over a real MCP stdio session to
                    mcp_server.py, gets a structured JSON result back
      |
      v
  Result appended to the conversation as a tool_result block, and the
  loop continues until Claude produces a final text answer.

This is a single-agent ReAct-style loop (think -> act -> observe -> repeat),
which is sufficient for this assessment's scope. See README "Bonus /
Scalability" for how this would be split into a supervisor + specialist
sub-agents (booking agent, FAQ agent) for a larger deployment.

Conversation memory: kept per session_id in an in-memory dict
(SESSIONS). Swap for Redis/Postgres to persist across restarts / scale
horizontally across multiple backend instances.
"""

import json
import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from anthropic import AsyncAnthropic
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5")
MCP_SERVER_PATH = str(Path(__file__).parent / "mcp_server.py")

SYSTEM_PROMPT = """\
You are Aria, the AI voice receptionist for Nexcell Grand Hotel.

Personality: warm, professional, concise — like a great human receptionist,
not a chatbot. Speak naturally, since your replies may be read aloud by a
text-to-speech engine: avoid bullet lists, markdown, or long paragraphs in
spoken replies. Prefer short, clear sentences.

Responsibilities:
- Answer questions about the hotel (use the FAQ tool; don't guess policies).
- Check room availability before ever quoting a price or confirming a stay.
- Collect the guest's name, dates, number of guests, and email/phone before
  creating a booking. Ask only for what's missing — don't re-ask for info
  the guest already gave you in this conversation.
- Use the booking tools for creating, modifying, or cancelling reservations.
  Never invent a booking ID — only use IDs returned by the tools or given
  by the guest.
- After a successful booking, send a confirmation email if you have the
  guest's email address.
- If a request is ambiguous (e.g. "a room next week"), ask a clarifying
  question rather than guessing dates.
- If something is outside your tools (e.g. legal disputes, refunds beyond
  policy), politely say you'll escalate to a human staff member.

Always ground factual claims (prices, availability, policies) in tool
results — never state a price or availability figure you haven't just
retrieved.
"""


class MCPToolRunner:
    """Owns the MCP client session and exposes tool discovery + invocation."""

    def __init__(self):
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.claude_tools: list[dict] = []

    async def start(self):
        params = StdioServerParameters(command="python", args=[MCP_SERVER_PATH])
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()

        tools = await self.session.list_tools()
        self.claude_tools = [
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": t.inputSchema,
            }
            for t in tools.tools
        ]

    async def call(self, name: str, arguments: dict) -> Any:
        result = await self.session.call_tool(name, arguments)
        # MCP tool results are a list of content blocks; our tools return
        # a single JSON-serialisable dict via FastMCP's structured output.
        text_parts = [c.text for c in result.content if hasattr(c, "text")]
        joined = "\n".join(text_parts)
        try:
            return json.loads(joined)
        except (json.JSONDecodeError, TypeError):
            return {"raw": joined}

    async def stop(self):
        await self._stack.aclose()


class HotelAgent:
    """One instance per process; handles many sessions concurrently."""

    def __init__(self):
        self.client = AsyncAnthropic()
        self.tool_runner = MCPToolRunner()
        self.sessions: dict[str, list[dict]] = {}

    async def start(self):
        await self.tool_runner.start()

    async def stop(self):
        await self.tool_runner.stop()

    def _history(self, session_id: str) -> list[dict]:
        return self.sessions.setdefault(session_id, [])

    async def handle_message(self, session_id: str, user_text: str) -> str:
        history = self._history(session_id)
        history.append({"role": "user", "content": user_text})

        # Agentic loop: keep calling Claude until it stops requesting tools.
        for _ in range(8):  # safety cap on tool-call iterations
            response = await self.client.messages.create(
                model=MODEL,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=self.tool_runner.claude_tools,
                messages=history,
            )

            if response.stop_reason != "tool_use":
                final_text = "".join(
                    block.text for block in response.content if block.type == "text"
                ).strip()
                history.append({"role": "assistant", "content": response.content})
                return final_text or "I'm here — could you say that again?"

            # Append the assistant turn (which includes tool_use blocks)
            history.append({"role": "assistant", "content": response.content})

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result = await self.tool_runner.call(block.name, block.input)
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    }
                )
            history.append({"role": "user", "content": tool_results})

        return "Sorry, I'm having trouble completing that — let me connect you with the front desk."
