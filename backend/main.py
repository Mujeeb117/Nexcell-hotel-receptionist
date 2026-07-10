"""
main.py
-------
FastAPI entrypoint. Exposes:

  POST /chat            { session_id, message } -> { reply }
  POST /session/new     -> { session_id }
  GET  /health          -> liveness check

Voice is handled client-side (browser Web Speech API in the Streamlit
frontend) for zero-dependency speech-to-text/text-to-speech in the demo;
see README for swapping in Twilio/Deepgram/ElevenLabs for a phone-line
deployment without changing this API surface at all — the contract is
already "text in, text out," which is exactly what a voice gateway needs.
"""

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agent import HotelAgent
from database import init_db

agent = HotelAgent()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await agent.start()
    yield
    await agent.stop()


app = FastAPI(title="NexCell Hotel Receptionist", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    reply: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/session/new")
async def new_session():
    return {"session_id": str(uuid.uuid4())}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "message must not be empty")
    reply = await agent.handle_message(req.session_id, req.message)
    return ChatResponse(reply=reply)
