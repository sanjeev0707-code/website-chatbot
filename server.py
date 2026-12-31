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

import csv
import hmac
import html
import json
import os
import re
import time
import urllib.request
from collections import defaultdict, deque
from html.parser import HTMLParser
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from google import genai
from pydantic import BaseModel, Field

# ---- Settings: yahan apne hisaab se badlo ----
# Ek hi server kai dukaanon ke bot chala sakta hai.
# Naya client jodne ke liye: uski jaankari ki .txt file banao aur yahan ek line jodo.
# Website ke script tag mein data-company="..." se bataya jaata hai ki kaun si dukaan hai.
#
# "file"    : (optional) dukaan ki jaankari wali .txt file, jo server ke paas rakhi hai
# "website" : (optional) dukaan ki website ka link. Diya ho to bot us page ko khud padhta hai,
#             taaki website par daam badalte hi bot ka jawaab bhi badal jaaye.
# Har dukaan mein "file" ya "website" mein se kam se kam ek hona chahiye.
COMPANIES = {
    # Yeh dono apni .txt file se jawaab dete hain
    "sharma": {"name": "Sharma Electronics", "file": "company_info.txt"},
    "gupta": {"name": "Gupta Kirana Store", "file": "gupta_info.txt"},
    # Yeh seedha apni website se padhta hai (koi .txt file nahi)
    "nayaab": {
        "name": "Nayaab Fashion Store",
        "website": "https://sanjeev0707-code.github.io/nayaab-fashion-store/",
    },
    # Apni startup ki website (yeh bhi seedha website se padhta hai)
    "chatsetu": {
        "name": "ChatSetu AI",
        "website": "https://sanjeev0707-code.github.io/chatsetu-ai/",
    },
}
DEFAULT_COMPANY = "sharma"

# Website ko kitni der mein dobara padha jaaye (second). 300 = 5 minute.
WEBSITE_REFRESH_SECONDS = 300

# Pehla model busy ho to agla apne aap try hota hai (sab free tier par hain)
MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen"]

# Kaun si websites is server se baat kar sakti hain.
# Test ke liye "*" (sab). Live karte waqt yahan client ki website likho,
# jaise ["https://www.sharmaelectronics.com"], taaki koi aur aapka bot use na kar sake.
ALLOWED_WEBSITES = ["*"]

# ---- Customer ka naam aur mobile number (leads) ----
# Jis website ke script tag mein data-ask-contact="yes" ho, wahan chat se pehle naam aur number poocha jaata hai.
# 1) Har entry server par leads.csv mein likhi jaati hai. DHYAN: Render ke free plan par yeh file
#    server restart ya naye deploy par mit jaati hai, isliye yeh sirf thodi der ka record hai.
# 2) Pakka record chahiye to Render mein LEADS_WEBHOOK_URL set karo (jaise Google Sheet ka link);
#    tab har entry wahan bhi bhej di jaati hai.
# 3) Entries dekhne ke liye Render mein LEADS_KEY naam ka ek password set karo, phir kholo:
#    https://AAPKA-SERVER/leads?key=WOH-PASSWORD
LEADS_FILE = Path(__file__).parent / "leads.csv"
LEADS_WEBHOOK_URL = os.environ.get("LEADS_WEBHOOK_URL", "")
LEADS_KEY = os.environ.get("LEADS_KEY", "")

# Ek customer 10 minute mein kitne sawaal pooch sakta hai (free limit bachane ke liye)
MAX_QUESTIONS = 20
WINDOW_SECONDS = 600

FOLDER = Path(__file__).parent


class PageText(HTMLParser):
    """Website ke HTML se sirf dikhne wala text nikaalta hai."""

    SKIP = {"script", "style", "svg", "noscript", "head"}
    BREAK = {"div", "p", "h1", "h2", "h3", "h4", "li", "section", "header", "footer",
             "br", "tr", "nav", "button", "a"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in ("s", "del", "strike"):
            self.parts.append(" (pehle ka daam: ")  # kata hua purana daam
        elif tag in self.BREAK:
            self.parts.append("\n")
        else:
            self.parts.append(" ")  # chhote tags ke beech shabd na chipkein

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in ("s", "del", "strike"):
            self.parts.append(") ")
        elif tag in self.BREAK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)

    def text(self):
        lines, seen = [], set()
        for line in "".join(self.parts).splitlines():
            line = " ".join(line.split())
            if line and line not in seen:  # dohraayi hui lines hata do
                seen.add(line)
                lines.append(line)
        return "\n".join(lines)[:20000]


# Har website ka padha hua text yahan thodi der ke liye rakha jaata hai
website_cache = {}


def read_website(url):
    """Website ka text laata hai. Har WEBSITE_REFRESH_SECONDS mein dobara padhta hai."""
    now = time.time()
    cached = website_cache.get(url)
    if cached and now - cached["time"] < WEBSITE_REFRESH_SECONDS:
        return cached["text"]
    try:
        fresh_url = url + ("&" if "?" in url else "?") + f"t={int(now)}"
        request = urllib.request.Request(fresh_url, headers={"User-Agent": "chat-widget-server"})
        with urllib.request.urlopen(request, timeout=10) as response:
            html_text = response.read(2_000_000).decode("utf-8", errors="replace")
        parser = PageText()
        parser.feed(html_text)
        text = parser.text()
        if text:
            website_cache[url] = {"time": now, "text": text}
            return text
    except Exception as err:
        print(f"Website padhne mein dikkat ({url}): {err}")
    # Website na khule to pichhli baar ka padha hua text use karo,
    # aur agli koshish thodi der baad karo (har sawaal par atakna nahi chahiye)
    if cached:
        cached["time"] = now
        return cached["text"]
    return ""


def build_prompt(company):
    """Ek dukaan ke liye bot ke niyam aur uski jaankari."""
    name = company["name"]
    notes = ""
    if company.get("file"):
        notes = (FOLDER / company["file"]).read_text(encoding="utf-8")
    site_text = read_website(company["website"]) if company.get("website") else ""

    if site_text:
        info = (
            "LIVE WEBSITE TEXT (read just now from the shop's website; this is the most "
            "up-to-date source for prices, offers, timings, address and delivery. A price "
            "marked '(pehle ka daam: ...)' is the OLD crossed-out price, not the current one. "
            "If anything here conflicts with the extra notes, trust the website.)\n"
            f"{site_text}"
        )
        if notes:
            info += f"\n\nEXTRA NOTES FROM THE SHOP (things not written on the website)\n{notes}"
    elif notes:
        info = notes
    else:
        info = "(The shop's website could not be read right now, so no details are available.)"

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


class Lead(BaseModel):
    company: str = Field(default=DEFAULT_COMPANY, max_length=40)
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=10, max_length=20)


# Har customer (IP) ke sawaalon ka samay, limit lagane ke liye
recent_questions = defaultdict(deque)


def client_ip(request):
    # Hosting (jaise Render) ke peeche asli customer ka IP is header mein aata hai
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def clean_phone(text):
    """Number se space, +91 waghera hata kar 10 ank ka mobile number nikaalta hai."""
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    return None


def safe_cell(text):
    """Naam ko saaf karta hai, taaki sheet mein woh formula ki tarah na chale."""
    text = " ".join(text.split())
    return "'" + text if text[:1] in "=+-@" else text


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

    ip = client_ip(request)
    if too_many_questions(ip):
        raise HTTPException(429, "Bahut zyada sawaal. Thodi der baad try karein.")

    company = COMPANIES.get(body.company.strip().lower())
    if company is None:
        raise HTTPException(404, "Yeh dukaan server par set nahi hai.")
    system_prompt = build_prompt(company)  # har sawaal par taaza jaankari

    try:
        reply = ask_gemini(body.message.strip(), body.history, system_prompt)
    except Exception as err:
        print(f"Gemini error: {err}")
        raise HTTPException(503, "Abhi jawaab nahi aa paya. Thodi der baad try karein.")

    return ChatReply(reply=(reply or "").strip() or "Maaf kijiye, main yeh samajh nahi paya.")


@app.post("/lead")
def save_lead(body: Lead, request: Request):
    """Customer ka naam aur mobile number save karta hai."""
    key = body.company.strip().lower()
    if key not in COMPANIES:
        raise HTTPException(404, "Yeh dukaan server par set nahi hai.")
    phone = clean_phone(body.phone)
    name = safe_cell(body.name)
    if not phone:
        raise HTTPException(422, "Kripya 10 ank ka sahi mobile number likhein.")
    if not name:
        raise HTTPException(422, "Kripya apna naam likhein.")
    if too_many_questions("lead:" + client_ip(request)):
        raise HTTPException(429, "Bahut zyada koshish. Thodi der baad try karein.")

    # Bharat ka samay (IST = UTC + 5:30)
    when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 19800))
    row = [when, COMPANIES[key]["name"], name, phone]

    try:
        is_new = not LEADS_FILE.exists()
        with open(LEADS_FILE, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            if is_new:
                writer.writerow(["Samay", "Dukaan", "Naam", "Mobile"])
            writer.writerow(row)
    except OSError as err:
        print(f"Lead file mein nahi likh paaye: {err}")

    if LEADS_WEBHOOK_URL:
        try:
            data = json.dumps(
                {"time": when, "company": row[1], "name": name, "phone": phone}
            ).encode("utf-8")
            req = urllib.request.Request(
                LEADS_WEBHOOK_URL, data=data, headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=8).close()
        except Exception as err:
            print(f"Lead webhook par nahi bhej paaye: {err}")

    return {"ok": True}


@app.get("/leads", response_class=HTMLResponse)
def view_leads(key: str = ""):
    """Save hue naam aur number dikhata hai. Sirf sahi password (LEADS_KEY) ke saath."""
    if not LEADS_KEY or not hmac.compare_digest(key.encode(), LEADS_KEY.encode()):
        raise HTTPException(404, "Not found")
    rows = []
    if LEADS_FILE.exists():
        with open(LEADS_FILE, newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
    body_rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>"
        for row in rows[1:][::-1]
    )
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Leads</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;padding:30px;background:#f6f8fc;color:#1f2937}}
table{{border-collapse:collapse;background:#fff;min-width:520px}}th,td{{border:1px solid #e3e8f2;padding:9px 14px;text-align:left}}
th{{background:#0b1f44;color:#fff}}p{{color:#5b6678}}</style></head><body>
<h2>Customers ke naam aur mobile number ({max(len(rows) - 1, 0)})</h2>
<p>Yeh list server restart ya naye deploy par mit jaati hai. Pakka record ke liye LEADS_WEBHOOK_URL set karein.</p>
<table><tr><th>Samay</th><th>Dukaan</th><th>Naam</th><th>Mobile</th></tr>{body_rows}</table>
</body></html>"""


@app.get("/widget.js")
def widget():
    return FileResponse(
        FOLDER / "widget.js", media_type="application/javascript; charset=utf-8"
    )


@app.get("/")
def sample_website():
    return FileResponse(FOLDER / "index.html", media_type="text/html")
