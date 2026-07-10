"""
streamlit_app.py
----------------
Voice + text chat UI for the NexCell Hotel Receptionist.

Voice is implemented with the browser's built-in Web Speech API
(SpeechRecognition for mic -> text, SpeechSynthesis for text -> speech).
This needs zero API keys and works in Chrome/Edge out of the box, which
keeps the demo fully self-contained. For a production phone line, swap
this component for Twilio Media Streams or LiveKit and keep hitting the
same /chat endpoint — the backend contract doesn't change.
"""

import os

import requests
import streamlit as st
import streamlit.components.v1 as components

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.set_page_config(page_title="NexCell Hotel Receptionist", page_icon="🏨")
st.title("🏨 Aria — NexCell Grand Hotel Receptionist")
st.caption("Voice-enabled AI receptionist · agentic architecture · live MCP tools")

if "session_id" not in st.session_state:
    r = requests.post(f"{BACKEND_URL}/session/new", timeout=10)
    st.session_state.session_id = r.json()["session_id"]
    st.session_state.messages = [
        {"role": "assistant", "content": "Good day! This is Aria at NexCell Grand Hotel. How can I help you today — checking availability, making a booking, or answering a question?"}
    ]

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.write(m["content"])

# --- Browser voice widget: records speech, returns transcript via query param ---
components.html(
    """
    <div style="display:flex;gap:10px;align-items:center;">
      <button id="rec-btn" style="padding:8px 16px;border-radius:8px;border:none;
        background:#0D1B2A;color:#00C9A7;font-weight:600;cursor:pointer;">
        🎙️ Speak
      </button>
      <span id="rec-status" style="color:#888;font-size:13px;"></span>
    </div>
    <script>
      const btn = document.getElementById('rec-btn');
      const status = document.getElementById('rec-status');
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRecognition) {
        status.innerText = "Voice input not supported in this browser — use Chrome or Edge.";
        btn.disabled = true;
      } else {
        const recognition = new SpeechRecognition();
        recognition.lang = 'en-US';
        recognition.onstart = () => status.innerText = "Listening...";
        recognition.onresult = (e) => {
          const transcript = e.results[0][0].transcript;
          status.innerText = "Heard: " + transcript;
          const url = new URL(window.parent.location);
          url.searchParams.set('voice_transcript', transcript);
          url.searchParams.set('voice_ts', Date.now());
          window.parent.history.replaceState({}, '', url);
          window.parent.postMessage({type: 'streamlit:voiceTranscript', transcript: transcript}, '*');
        };
        recognition.onerror = (e) => status.innerText = "Error: " + e.error;
        btn.onclick = () => recognition.start();
      }
    </script>
    """,
    height=60,
)

st.caption("Voice output reads Aria's replies aloud automatically (toggle below).")
speak_replies = st.toggle("🔊 Read replies aloud", value=True)

query_params = st.query_params
voice_text = query_params.get("voice_transcript")

prompt = st.chat_input("Type your message, or use the mic above...")
final_input = prompt or (voice_text if voice_text else None)

if final_input:
    st.session_state.messages.append({"role": "user", "content": final_input})
    with st.chat_message("user"):
        st.write(final_input)

    with st.spinner("Aria is thinking..."):
        resp = requests.post(
            f"{BACKEND_URL}/chat",
            json={"session_id": st.session_state.session_id, "message": final_input},
            timeout=60,
        )
        reply = resp.json()["reply"]

    st.session_state.messages.append({"role": "assistant", "content": reply})
    with st.chat_message("assistant"):
        st.write(reply)
        if speak_replies:
            components.html(
                f"""
                <script>
                  const u = new SpeechSynthesisUtterance({reply!r});
                  u.rate = 1.0;
                  window.speechSynthesis.cancel();
                  window.speechSynthesis.speak(u);
                </script>
                """,
                height=0,
            )

    # clear the voice transcript query param so it doesn't re-fire
    if voice_text:
        st.query_params.clear()
