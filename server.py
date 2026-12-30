"""
Website Chat Widget ka server (backend)

Yeh kya karta hai:
  - /widget.js   : chat widget ki file deta hai (client ki website isi ko load karti hai)
  - /chat        : customer ka sawaal leta hai, Gemini se jawaab laata hai
  - /            : ek sample website dikhata hai jisme widget laga hai

Chalane ka tarika (CMD mein, isi folder ke andar):
  1. pip install -r requirements.txt
  2. set GEMINI_API_KEY=aapki-key
  3. python -m uvicorn server:app --port 8000
  4. Browser mein kholo: http://localhost:8000

Internet par (Render) chalane ke liye Start Command:
  uvicorn server:app --host 0.0.0.0 --port $PORT
"""

import os
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from google import genai
from pydantic import BaseModel, Field

# ---- Settings: yahan apne hisaab se badlo ----
# Ek hi server kai dukaanon ke bot chala sakta hai.
# Naya client jodne ke liye: uski jaankari ki .txt file banao aur yahan ek line jodo.
# Website ke script tag mein data-company="..." se bataya jaata hai ki kaun si dukaan hai.
COMPANIES = {
    "sharma": {"name": "Sharma Electronics", "file": "company_info.txt"},
    "gupta": {"name": "Gupta Kirana Store", "file": "gupta_info.txt"},
}
DEFAULT_COMPANY = "sharma"

# Pehla model busy ho to agla apne aap try hota hai (sab free tier par hain)
MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen"]

# Kaun si websites is server se baat kar sakti hain.
# Test ke liye "*" (sab). Live karte waqt yahan client ki website likho,
# jaise ["https://www.sharmaelectronics.com"], taaki koi aur aapka bot use na kar sake.
ALLOWED_WEBSITES = ["*"]

# Ek customer 10 minute mein kitne sawaal pooch sakta hai (free limit bachane ke liye)
MAX_QUESTIONS = 20
WINDOW_SECONDS = 600

FOLDER = Path(__file__).parent


def build_prompt(company):
    """Ek dukaan ke liye bot ke niyam aur uski jaankari."""
    name = company["name"]
    info = (FOLDER / company["file"]).read_text(encoding="utf-8")
    return f"""You are the friendly customer-support assistant on the website of {name}.

Rules:
- Answer ONLY from the company information below. Never invent prices, offers, stock, timings or policies.
- If the answer is not in the information, say you don't have that detail and share the shop's phone/WhatsApp so the customer can ask directly.
- Only help with questions about {name}, its products and its services. Politely decline anything unrelated.
- Reply in the same language the customer uses (Hindi, Hinglish or English).
- Keep replies short: 1 to 4 sentences, or a short list. Plain text only, no markdown symbols like * or #.
- Be warm and polite, like a helpful shop assistant.

===== COMPANY INFORMATION =====
{info}
"""


# Server shuru hote hi har dukaan ka prompt taiyaar kar lo
PROMPTS = {key: build_prompt(company) for key, company in COMPANIES.items()}

app = FastAPI(title="Website chat widget")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_WEBSITES,
    allow_methods=["POST", "GET"],
    allow_headers=["Content-Type"],
)


class Turn(BaseModel):
    role: str
    text: str = Field(max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=20)
    company: str = Field(default=DEFAULT_COMPANY, max_length=40)


class ChatReply(BaseModel):
    reply: str


# Har customer (IP) ke sawaalon ka samay, limit lagane ke liye
recent_questions = defaultdict(deque)


def too_many_questions(ip):
    now = time.time()
    times = recent_questions[ip]
    while times and now - times[0] > WINDOW_SECONDS:
        times.popleft()
    if len(times) >= MAX_QUESTIONS:
        return True
    times.append(now)
    return False


def ask_gemini(message, history, system_prompt):
    """Sawaal Gemini ko bhejta hai. Ek model busy ho to agla try karta hai."""
    lines = []
    for turn in history[-10:]:
        speaker = "Assistant" if turn.role == "bot" else "Customer"
        lines.append(f"{speaker}: {turn.text}")
    lines.append(f"Customer: {message}")
    prompt = (
        "Conversation so far is below. Reply to the last Customer message.\n\n"
        + "\n".join(lines)
    )

    client = genai.Client()  # key GEMINI_API_KEY se khud le leta hai
    last_error = None
    for model in MODELS:
        try:
            interaction = client.interactions.create(
                model=model,
                system_instruction=system_prompt,
                input=prompt,
            )
            return interaction.output_text
        except Exception as err:
            last_error = err
    raise last_error


@app.post("/chat", response_model=ChatReply)
def chat(body: ChatRequest, request: Request):
    if not os.environ.get("GEMINI_API_KEY"):
        raise HTTPException(500, "Server par GEMINI_API_KEY set nahi hai.")

    # Hosting (jaise Render) ke peeche asli customer ka IP is header mein aata hai
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        ip = forwarded.split(",")[0].strip()
    else:
        ip = request.client.host if request.client else "unknown"
    if too_many_questions(ip):
        raise HTTPException(429, "Bahut zyada sawaal. Thodi der baad try karein.")

    system_prompt = PROMPTS.get(body.company.strip().lower())
    if system_prompt is None:
        raise HTTPException(404, "Yeh dukaan server par set nahi hai.")

    try:
        reply = ask_gemini(body.message.strip(), body.history, system_prompt)
    except Exception as err:
        print(f"Gemini error: {err}")
        raise HTTPException(503, "Abhi jawaab nahi aa paya. Thodi der baad try karein.")

    return ChatReply(reply=(reply or "").strip() or "Maaf kijiye, main yeh samajh nahi paya.")


@app.get("/widget.js")
def widget():
    return FileResponse(
        FOLDER / "widget.js", media_type="application/javascript; charset=utf-8"
    )


@app.get("/")
def sample_website():
    return FileResponse(FOLDER / "index.html", media_type="text/html")
