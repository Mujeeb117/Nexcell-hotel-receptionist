"""
cli_chat.py
-----------
Terminal test harness — talk to Aria without spinning up FastAPI/Streamlit.
Useful for quickly proving the agent + MCP tool loop works end-to-end.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python backend/cli_chat.py
"""

import asyncio
import uuid

from agent import HotelAgent
from database import init_db


async def main():
    await init_db()
    agent = HotelAgent()
    await agent.start()
    session_id = str(uuid.uuid4())
    print("Aria: Good day! This is Aria at NexCell Grand Hotel. How can I help you? (type 'quit' to exit)\n")
    try:
        while True:
            user_text = input("You: ").strip()
            if user_text.lower() in ("quit", "exit"):
                break
            reply = await agent.handle_message(session_id, user_text)
            print(f"Aria: {reply}\n")
    finally:
        await agent.stop()


if __name__ == "__main__":
    asyncio.run(main())
