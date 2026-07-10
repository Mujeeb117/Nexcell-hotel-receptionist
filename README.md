# Aria — AI Voice Receptionist for NexCell Grand Hotel

Built for the NexCell Solutions AI Intern technical assessment (Hotel
Receptionist track). Aria is a voice-capable, tool-using AI agent that
handles real guest requests — checking availability, creating/modifying/
cancelling bookings, and answering FAQs — by calling live MCP tools
backed by a SQLite database, instead of just talking about them.

## Why it's built this way

The assessment asks for an **agentic architecture with real MCP tool
integration**, so the two things this project takes most seriously are:

1. **MCP is the actual Model Context Protocol**, not a hand-rolled
   function-calling shim. `backend/mcp_server.py` is a real MCP server
   (built with the official `mcp` Python SDK / FastMCP) that the agent
   talks to over a stdio transport, exactly like Claude Desktop or any
   other MCP client would.
2. **Voice is a thin layer, not the architecture.** The backend's `/chat`
   endpoint is pure text-in/text-out. The Streamlit frontend adds voice
   using the browser's built-in Web Speech API (mic → text, text →
   speech) so the demo needs zero extra API keys. Because the contract
   is already text-based, swapping in a phone-line voice stack (Twilio
   Media Streams, LiveKit, Deepgram, ElevenLabs) later means replacing
   the frontend only — the agent and tools don't change at all.

## Architecture

```
┌─────────────────────┐        text in / text out        ┌──────────────────┐
│  Streamlit Frontend  │ ───────────────────────────────▶ │  FastAPI Backend │
│  - chat UI           │ ◀─────────────────────────────── │  /chat  /health  │
│  - mic (Web Speech)  │                                  └────────┬─────────┘
│  - TTS playback       │                                          │
└─────────────────────┘                                          │
                                                                    ▼
                                                          ┌──────────────────┐
                                                          │   HotelAgent     │
                                                          │  (agent.py)      │
                                                          │  - system prompt │
                                                          │  - conversation  │
                                                          │    memory/session│
                                                          │  - ReAct loop:   │
                                                          │  Claude ⇄ tools  │
                                                          └────────┬─────────┘
                                                                    │ MCP (stdio)
                                                                    ▼
                                                          ┌──────────────────┐
                                                          │   MCP Server     │
                                                          │ (mcp_server.py)  │
                                                          │ 6 tools:         │
                                                          │ check_availability
                                                          │ create_booking   │
                                                          │ modify_booking   │
                                                          │ cancel_booking   │
                                                          │ search_faq       │
                                                          │ send_confirmation_email
                                                          └────────┬─────────┘
                                                                    │
                                                                    ▼
                                                          ┌──────────────────┐
                                                          │  SQLite (data/)  │
                                                          │ rooms · bookings │
                                                          │ guests · faqs    │
                                                          └──────────────────┘
```

**Agent loop (`HotelAgent.handle_message`)**: this is a single-agent
ReAct loop — Claude is called with the user's message, the full
conversation history, and the MCP tools bound as Claude "tools." If
Claude's response is a `tool_use` request, the agent calls the matching
MCP tool, feeds the JSON result back in as a `tool_result` block, and
loops (capped at 8 iterations as a safety valve). Once Claude returns
plain text, that's the final reply.

## MCP Tools Implemented (6 — exceeds the required 3)

| Tool | Category | What it does |
|---|---|---|
| `check_availability` | Availability Checker | Room count, price, and total cost for a date range |
| `create_booking` | Booking System | Validates availability/capacity, creates guest + booking rows |
| `modify_booking` | Booking System | Changes dates/guest count, re-validates availability |
| `cancel_booking` | Booking System | Marks a booking cancelled (idempotent) |
| `search_faq` | FAQ Search | Keyword-matches guest questions against an FAQ table |
| `send_confirmation_email` | Email Sender | Mocked — logs the email; swap in SES/SendGrid for production |

All tools are real `async` functions decorated with `@mcp.tool()` from
FastMCP, so their docstrings and type hints are what Claude actually
sees as the tool schema — there's no manually-duplicated JSON schema to
drift out of sync with the code.

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Backend | FastAPI + Python (async) | Simple, well-documented, plays nicely with async MCP client |
| Agent/LLM | Anthropic Claude (`claude-sonnet-5` by default) | Native tool-use support, good instruction following for a receptionist persona |
| MCP | Official `mcp` Python SDK (FastMCP), stdio transport | The actual protocol the assessment asks for |
| Voice | Browser Web Speech API (STT + TTS) | Zero-dependency, real voice interaction without needing a Twilio/ElevenLabs account for the demo |
| Frontend | Streamlit | Fast to build a clean chat UI with an embedded HTML/JS voice widget |
| Database | SQLite (via `aiosqlite`) | Zero-setup persistence; swap for Postgres in production (see Scalability) |
| Tests | pytest + pytest-asyncio | Unit tests over the tool layer |
| CI | GitHub Actions | Runs the test suite on every push/PR |
| Deployment | Docker + docker-compose | One command to run backend + frontend together |

## Project Structure

```
nexcell/
├── backend/
│   ├── main.py          # FastAPI app (/chat, /session/new, /health)
│   ├── agent.py         # HotelAgent — Claude + MCP tool loop, session memory
│   ├── mcp_server.py    # Real MCP server exposing the 6 tools
│   ├── database.py      # SQLite schema, seed data, connection helper
│   └── cli_chat.py      # Terminal harness to test the agent without the UI
├── frontend/
│   └── streamlit_app.py # Chat UI + browser voice widget
├── tests/
│   └── test_tools.py    # Unit tests for all 6 MCP tools
├── data/                # hotel.db lives here (gitignored contents)
├── .github/workflows/ci.yml
├── Dockerfile            # backend image
├── Dockerfile.frontend   # frontend image
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

## Setup & Running Locally

### 1. Prerequisites
- Python 3.11+
- An Anthropic API key ([console.anthropic.com](https://console.anthropic.com))

### 2. Install
```bash
git clone <your-repo-url>
cd nexcell
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # then edit .env and paste your ANTHROPIC_API_KEY
```

### 3. Run the backend
```bash
cd backend
uvicorn main:app --reload --port 8000
```
Visit `http://localhost:8000/docs` for interactive API docs (auto-generated by FastAPI).

### 4. Run the frontend (in a second terminal)
```bash
cd frontend
streamlit run streamlit_app.py
```
Open the URL Streamlit prints (usually `http://localhost:8501`). Click
**🎙️ Speak** and allow microphone access to talk to Aria; type instead
if you prefer, or if your browser doesn't support Web Speech (use Chrome
or Edge for voice — Safari/Firefox support is inconsistent).

### 5. Or skip the UI entirely
```bash
cd backend
python cli_chat.py
```
This talks to the same agent + MCP tools directly in your terminal —
useful for a quick sanity check or for the live demo if you want to show
the tool-calling loop without any browser involved.

### 6. Or run everything with Docker
```bash
export ANTHROPIC_API_KEY=sk-ant-...
docker compose up --build
```
Backend on `:8000`, frontend on `:8501`.

## Running Tests
```bash
pip install pytest pytest-asyncio
pytest tests/ -v
```
10 unit tests cover: availability math, overcapacity/invalid-room/
invalid-date rejection, booking creation reducing availability,
modify/cancel (including idempotent double-cancel), FAQ matching and
no-match fallback, and email-sending success/failure paths.

## Example Conversation

```
You: hi, do you have a deluxe room free for 2 nights starting Aug 1st?
Aria: Yes — we have Deluxe rooms available for August 1–3, at $150 a
      night, so $300 total for the two nights. Would you like me to
      book it? If so, could I get your name and an email for the
      confirmation?
You: yeah, book it for Ali Raza, ali@example.com
Aria: You're all set, Ali! Booking confirmed for a Deluxe room,
      August 1–3, total $300. I've sent a confirmation to
      ali@example.com. Anything else I can help with?
You: what's your cancellation policy?
Aria: Free cancellation up to 48 hours before check-in — after that,
      one night's charge applies.
```

## Error Handling

- **Tool-level validation**: invalid room types, invalid date ranges
  (checkout before checkin), overcapacity bookings, and unknown booking
  IDs all return structured `{"error": "..."}` results rather than
  throwing — Claude sees the error and can explain it to the guest
  naturally instead of crashing.
- **Agent-level safety valve**: the tool-calling loop is capped at 8
  iterations; if the agent gets stuck, it falls back to a "let me
  connect you to the front desk" message instead of hanging forever.
- **API-level**: FastAPI returns 400 for empty messages; the MCP client
  connection is set up once at startup via a lifespan handler so a
  single dropped tool call doesn't tear down the whole session.

## Scalability Notes (why this design scales)

- **Stateless backend, stateful sessions**: session history currently
  lives in an in-memory dict (`HotelAgent.sessions`). For multiple
  backend replicas behind a load balancer, swap this for Redis (or
  Postgres) keyed by `session_id` — nothing else in the agent loop
  changes.
- **SQLite → Postgres**: `database.py` isolates all SQL behind a single
  connection helper; migrating to Postgres/MongoDB is a matter of
  swapping the driver and connection string, not rewriting the tools.
- **MCP server as a separate process**: because tools already run over
  a real MCP transport, the tool server can be deployed independently
  (even on a different machine) and reused by multiple agent instances,
  or by a completely different client (e.g. a human staff dashboard).
- **Voice gateway swap**: replacing the browser Web Speech widget with
  Twilio/LiveKit only touches the frontend; the FastAPI `/chat` contract
  is unchanged, so a phone-line deployment is additive, not a rewrite.

## Bonus Items Implemented
- ✅ Docker + docker-compose (backend & frontend containers)
- ✅ CI (GitHub Actions running the pytest suite on push/PR)
- ✅ Session memory (per-`session_id` conversation history)
- ✅ Real voice interaction (browser STT/TTS, no extra API keys needed for the demo)

## Honest Limitations / What I'd Do With More Time
- FAQ search is keyword-overlap based, not embeddings/RAG — fine for a
  handful of FAQs, but a real deployment should use a vector store for
  semantic matching (this is the natural next step, and the MCP tool
  boundary is already in place for it — only `search_faq`'s
  implementation would change).
- No authentication on the API — for a real hotel this would need at
  minimum an API key or session token, and per-guest auth for modifying
  their own bookings only.
- Session memory is in-process and not persisted across backend
  restarts — acceptable for a demo, not for production (see Scalability
  above).
