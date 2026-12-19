"""Booking receiver for nodalit.com/forslag/<token>/book/ pages. Python stdlib only, no third parties, no mail.

One shared list of phone times (slots.txt). Each time can be booked once, across all clients.
GET  /api/slots   -> {"slots": [{"id": "2027-01-12 12:00", "label": "Tirsdag 12. januar kl. 12.00"}, ...]} (free, future)
POST /api/book    JSON {client, slot (id), name, phone, page, website(honeypot)} -> 200 | 409 taken | 400 | 429
GET  /api/oversigt -> Mads's call list (HTTP Basic auth, password in env ADMIN_PASS)
"""
import base64, datetime as dt, hmac, html, json, os, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR", "/data")
SLOTS = os.environ.get("SLOTS_FILE", os.path.join(HERE, "slots.txt"))
ADMIN_PASS = os.environ.get("ADMIN_PASS", "")
LIMIT, WINDOW, hits = 5, 3600, {}  # max 5 bookings per IP per hour
lock = threading.Lock()
DAYS = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]
MONTHS = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"]


def label(sid):
    d = dt.datetime.strptime(sid, "%Y-%m-%d %H:%M")
    return f"{DAYS[d.weekday()]} {d.day}. {MONTHS[d.month - 1]} kl. {d:%H.%M}"


def all_slots():
    out = []
    for line in open(SLOTS, encoding="utf-8"):
        line = line.strip()
        if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", line):
            out.append(line)
    return sorted(set(out))


def bookings():
    p = os.path.join(DATA, "bookings.jsonl")
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def free_slots():
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    taken = {b["slot"] for b in bookings()}
    return [s for s in all_slots() if s > now and s not in taken]


def clean(v, n):
    return re.sub(r"[\r\n\t]+", " ", str(v or "")).strip()[:n]


class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json", extra=()):
        b = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/health":
            return self.send(200, {"ok": True})
        if self.path == "/api/slots":
            with lock:
                return self.send(200, {"slots": [{"id": s, "label": label(s)} for s in free_slots()]})
        if self.path == "/api/oversigt":
            return self.overview()
        self.send(404, {"ok": False})

    def overview(self):
        auth = self.headers.get("Authorization", "")
        given = ""
        if auth.startswith("Basic "):
            try:
                given = base64.b64decode(auth[6:]).decode().split(":", 1)[1]
            except Exception:
                pass
        if not ADMIN_PASS or not hmac.compare_digest(given, ADMIN_PASS):
            return self.send(401, "Login kræves", "text/plain", [("WWW-Authenticate", 'Basic realm="Nodalit"')])
        with lock:
            bs, free = sorted(bookings(), key=lambda b: b["slot"]), free_slots()
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        e = html.escape
        rows = "".join(
            f"<tr class='{'past' if b['slot'] < now else ''}'><td>{e(label(b['slot']))}</td><td><a href='tel:{e(re.sub(r'[^0-9+]', '', b['phone']))}'>{e(b['phone'])}</a></td>"
            f"<td>{e(b['name'])}</td><td>{e(b['client'])}</td><td><a href='{e(b['page'][:-5] if b['page'].endswith('/book/') else b['page'])}'>forslag</a></td></tr>"
            for b in bs) or "<tr><td colspan=5>Ingen bookinger endnu.</td></tr>"
        page = f"""<!doctype html><html lang="da"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Opkald – Nodalit</title><style>
body{{font:16px/1.5 system-ui,sans-serif;margin:0;padding:20px;color:#111;max-width:900px}}table{{border-collapse:collapse;width:100%}}
td,th{{text-align:left;padding:10px 8px;border-bottom:1px solid #e3e6ea;vertical-align:top}}th{{font-size:14px;color:#55616d}}
.past{{color:#9aa3ad}}a{{color:#111}}h2{{margin-top:32px;font-size:18px}}</style></head><body>
<h1>Hvem skal jeg ringe til hvornår</h1>
<table><tr><th>Tid</th><th>Telefon</th><th>Navn</th><th>Klinik</th><th></th></tr>{rows}</table>
<h2>Ledige tider ({len(free)})</h2><p>{e(', '.join(label(s) for s in free)) or 'Ingen – tilføj flere i book/slots.txt.'}</p>
</body></html>"""
        self.send(200, page, "text/html")

    def do_POST(self):
        if self.path != "/api/book":
            return self.send(404, {"ok": False})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 4000:
            return self.send(413, {"ok": False})
        try:
            raw = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send(400, {"ok": False})
        if raw.get("website"):  # honeypot: bots fill every field
            return self.send(200, {"ok": True})
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        now = time.time()
        hits[ip] = [t for t in hits.get(ip, []) if now - t < WINDOW]
        if len(hits[ip]) >= LIMIT:
            return self.send(429, {"ok": False})
        d = {k: clean(raw.get(k), m) for k, m in (("client", 120), ("slot", 20), ("name", 120), ("phone", 40), ("page", 200))}
        if not (d["name"] and len(re.sub(r"\D", "", d["phone"])) >= 8 and d["page"].startswith("/forslag/")):
            return self.send(400, {"ok": False})
        with lock:  # check and save in one step, so a time can never be booked twice
            if d["slot"] not in free_slots():
                return self.send(409, {"ok": False, "taken": True})
            hits[ip].append(now)
            d["at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            os.makedirs(DATA, exist_ok=True)
            with open(os.path.join(DATA, "bookings.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        print("booking", d["slot"], d["client"], flush=True)
        self.send(200, {"ok": True})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
