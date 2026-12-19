"""Booking receiver for nodalit.com/forslag pages. Python stdlib only, no third parties.

POST /api/book  JSON {client, slot, name, phone, page, website(honeypot)}
 -> appends one line to $DATA_DIR/bookings.jsonl and mails Mads via his own SMTP (env SMTP_*).
GET  /api/health -> ok
"""
import json, os, re, smtplib, time
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = os.environ.get("DATA_DIR", "/data")
TO = os.environ.get("MAIL_TO", "kontakt@nodalit.com")
FROM = os.environ.get("MAIL_FROM", TO)
SMTP = dict(host=os.environ.get("SMTP_HOST", ""), port=int(os.environ.get("SMTP_PORT", "587")),
            user=os.environ.get("SMTP_USER", ""), pw=os.environ.get("SMTP_PASS", ""),
            tls=os.environ.get("SMTP_TLS", ""))  # ssl | starttls | none; default: ssl on 465, else starttls
LIMIT, WINDOW, hits = 5, 3600, {}  # max 5 bookings per IP per hour


def clean(v, n):
    return re.sub(r"[\r\n\t]+", " ", str(v or "")).strip()[:n]


def send_mail(d):
    if not SMTP["host"]:
        print("SMTP_HOST not set; booking only saved", flush=True)
        return
    m = EmailMessage()
    m["Subject"] = f"Booking: {d['client']} – {d['slot']}"
    m["From"], m["To"] = FROM, TO
    m.set_content(f"Kunde: {d['client']}\nTidspunkt: {d['slot']}\nNavn: {d['name']}\nTelefon: {d['phone']}\n"
                  f"Side: https://nodalit.com{d['page']}\nModtaget: {d['at']}\n")
    port = SMTP["port"]
    tls = SMTP["tls"] or ("ssl" if port == 465 else "starttls")
    with (smtplib.SMTP_SSL if tls == "ssl" else smtplib.SMTP)(SMTP["host"], port, timeout=15) as s:
        if tls == "starttls":
            s.starttls()
        if SMTP["user"]:
            s.login(SMTP["user"], SMTP["pw"])
        s.send_message(m)


class H(BaseHTTPRequestHandler):
    def reply(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.reply(200, {"ok": True}) if self.path == "/api/health" else self.reply(404, {"ok": False})

    def do_POST(self):
        if self.path != "/api/book":
            return self.reply(404, {"ok": False})
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= 4000:
            return self.reply(413, {"ok": False})
        try:
            raw = json.loads(self.rfile.read(n))
        except ValueError:
            return self.reply(400, {"ok": False})
        if raw.get("website"):  # honeypot: bots fill every field
            return self.reply(200, {"ok": True})
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        now = time.time()
        hits[ip] = [t for t in hits.get(ip, []) if now - t < WINDOW]
        if len(hits[ip]) >= LIMIT:
            return self.reply(429, {"ok": False})
        d = {k: clean(raw.get(k), m) for k, m in (("client", 120), ("slot", 120), ("name", 120), ("phone", 40), ("page", 200))}
        if not (d["slot"] and d["name"] and len(re.sub(r"\D", "", d["phone"])) >= 8 and d["page"].startswith("/forslag/")):
            return self.reply(400, {"ok": False})
        hits[ip].append(now)
        d["at"] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "bookings.jsonl"), "a") as f:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
        try:
            send_mail(d)
        except Exception as e:  # saved anyway; Mads can read bookings.jsonl
            print("mail failed:", e, flush=True)
        print("booking", d["client"], d["slot"], flush=True)
        self.reply(200, {"ok": True})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
