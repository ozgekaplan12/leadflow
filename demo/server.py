"""Offline demo backend for LeadFlow. Standard library only.

It plays three outside services so the whole pipeline can run without accounts or API keys:
  1. the websites of the fictional companies in data/companies.example.csv (chosen by Host header)
  2. an OpenAI-compatible /v1/chat/completions endpoint with SCRIPTED answers. It is not an AI model.
  3. the few Telegram Bot API methods WF5b and the alerts use (press buttons with POST /telegram/press)

Some answers are wrong on purpose (an invented person, an invented number), to show that the
checks in the workflows catch them. Never use this server to judge the quality of a real model.
"""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SITES = {
    "example-dairy.example": {
        "text": "Example Dairy Co produces milk, yoghurt and cheese in its own plant in Bursa. Around 220 employees work "
                "in two shifts, and the plant processes fresh milk from local farms every day. Our tanks and lines are "
                "cleaned after each batch. Management: Deniz Ornek, Plant Manager. Selin Taslak, Operations Director.",
        "enrich": {"summary": "Dairy producer making milk, yoghurt and cheese in its own plant in Bursa.",
                   "industry": "dairy production", "has_production": True, "size_hint": "about 220 employees",
                   "pain_points": ["water use for cleaning tanks between batches", "discharge limits for cleaning water"],
                   "people": [("Deniz Ornek", "Plant Manager"), ("Selin Taslak", "Operations Director"),
                              ("John Invented", "Chief Executive Officer")]}},  # not on the page: must be dropped
    "sample-juice.example": {
        "text": "Sample Juice Works presses and bottles fruit juice in Bursa. Our own factory has three bottling lines and "
                "120 employees. Fruit is washed, pressed and filled on the same day, and we supply supermarkets across "
                "the region. Contact: Emre Numune, Technical Manager.",
        "enrich": {"summary": "Fruit juice producer with its own factory and three bottling lines.",
                   "industry": "beverage production", "has_production": True, "size_hint": "120 employees",
                   "pain_points": ["water used for washing fruit"], "people": [("Emre Numune", "Technical Manager")]}},
    "demo-meals.example": {
        "text": "Demo Ready Meals cooks and packs chilled ready meals in Izmir. The company runs its own production kitchen "
                "with 90 employees and delivers to shops six days a week. Everything is cooked, cooled and packed under "
                "one roof. General Manager: Ayla Deneme.",
        "enrich": {"summary": "Producer of chilled ready meals with its own production kitchen in Izmir.",
                   "industry": "ready meals production", "has_production": True, "size_hint": "90 employees",
                   "pain_points": ["grease in kitchen wastewater"], "people": [("Ayla Deneme", "General Manager")]}},
    "placeholder-springs.example": {
        "text": "Placeholder Springs bottles natural spring water in Sakarya. The bottling plant has 75 employees and runs "
                "all year. We rinse, fill and cap every bottle in our own facility, and refillable bottles come back to "
                "us for washing. Kerem Taslak, Owner, started the company with his family.",
        "enrich": {"summary": "Spring water bottler with its own plant and refillable bottles.",
                   "industry": "bottled water", "has_production": True, "size_hint": "75 employees",
                   "pain_points": ["rinse water from washing returned bottles"], "people": [("Kerem Taslak", "Owner")]}},
    "mockup-meats.example": {
        "text": "Mockup Meats processes beef and poultry in Konya. Our own plant employs 310 people and has its own cold "
                "storage. Hygiene is checked on every shift, and all production areas are washed down daily. "
                "Technical Director: Baris Kurgu.",
        "enrich": {"summary": "Beef and poultry processor with its own plant and cold storage in Konya.",
                   "industry": "meat processing", "has_production": True, "size_hint": "310 employees",
                   "pain_points": ["high organic load in wash-down water"], "people": [("Baris Kurgu", "Technical Director")]}},
    "specimen-trading.example": {
        "text": "Specimen Foods Trading distributes packaged food to shops and hotels in Istanbul. We do not produce "
                "anything ourselves: we buy from well-known brands, store the goods in our warehouse and deliver them "
                "with our own vans. Sales Manager: Cem Misal. Call us for a price list.",
        "enrich": {"summary": "Distributor of packaged food without its own production.",
                   "industry": "food distribution", "has_production": False, "size_hint": None,
                   "pain_points": [], "people": [("Cem Misal", "Sales Manager")]}},
    "fictional-bistro.example": {
        "text": "Fictional Bistro is a small restaurant in Istanbul with twelve tables. The menu changes every week and "
                "follows the season. We are open for lunch and dinner from Tuesday to Sunday. Book a table by phone, or "
                "just walk in. Chef and owner: Lale Hayali.",
        "enrich": {"summary": "Small neighbourhood restaurant in Istanbul.",
                   "industry": "restaurant", "has_production": False, "size_hint": "twelve tables",
                   "pain_points": [], "people": [("Lale Hayali", "Chef and owner")]}},
}  # nowhere-snacks.example has no website on purpose

SCORES = {  # contact: (company fit, person fit, reason)
    "Deniz Ornek": (64, 28, "Dairy with its own plant and about 220 employees; a plant manager decides on this."),
    "Selin Taslak": (64, 25, "Dairy with its own plant; an operations director strongly influences this purchase."),
    "Emre Numune": (60, 26, "Juice producer with its own factory; a technical manager is a listed best contact."),
    "Ayla Deneme": (55, 24, "Ready meals producer with its own kitchen; the general manager decides."),
    "Kerem Taslak": (56, 27, "Bottled water plant with 75 employees; the owner decides."),
    "Baris Kurgu": (62, 26, "Meat processor with 310 employees; a technical director is a strong contact."),
    "Cem Misal": (12, 5, "Distributor without production, which the profile lists as a weak fit."),
    "Lale Hayali": (5, 10, "Small restaurant, which the profile lists as a weak fit."),
}
TOPIC = {
    "Example Dairy Co": "cleaning tanks between batches", "Sample Juice Works": "washing fruit before pressing",
    "Demo Ready Meals": "cleaning the production kitchen", "Placeholder Springs": "washing returned bottles",
    "Mockup Meats": "the daily wash-down of the production areas",
}

lock = threading.Lock()
calls = {}      # how often a draft was asked, so the first Mockup Meats draft can be a bad one
updates = []    # Telegram button presses waiting for getUpdates
sent = []       # Telegram messages "sent" by the workflows


def field(text, name):
    m = re.search(rf"^{re.escape(name)}: (.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def enrich(user):
    e = SITES[field(user, "Domain")]["enrich"]
    return {"is_company_site": True, **e,
            "people": [{"full_name": n, "title": t, "evidence": f"{n}, {t}"} for n, t in e["people"]]}


def score(user):
    c, p, reason = SCORES[field(user, "Person")]
    return {"company_fit": c, "person_fit": p, "reason": reason}


def draft(user):
    company, person = field(user, "Company"), field(user, "Contact").split(",")[0]
    topic, first = TOPIC.get(company, "cleaning"), person.split()[0]
    if field(user, "Step").startswith("0"):
        body = (f"Hello {first},\n\nI read that {company} runs its own production, so I thought of you. We build units that "
                f"clean process water and make part of it usable again in food and beverage plants.\n\nCould {topic} be a "
                f"place where you use more fresh water than you would like? I do not know your numbers, so this is only a "
                f"guess from the outside.\n\nIf it is a topic for you, would a short call next week make sense?")
        with lock:
            calls[person] = calls.get(person, 0) + 1
            if company == "Mockup Meats" and calls[person] == 1:  # invented result: must be rejected by the checks
                body += " Our customers save 45% on average."
        return {"subject": f"Process water at {company}", "body": body}
    return {"subject": "Following up", "body": f"Hello {first},\n\nOne more thought on {topic}: a first look usually only needs "
            "the monthly water bill and a sketch of the line. Would it help if I sent you the short list of questions we "
            "would ask?"}


def classify(user):
    text = user.split("<<<")[-1].split(">>>")[0].lower()
    for words, category, confidence, action in (
        (("out of office", "on leave", "annual leave"), "out_of_office", 0.97, "Wait for the next follow-up."),
        (("sounds interesting", "happy to talk", "let us talk", "free slot"), "interested", 0.94, "Send the booking link."),
        (("next year", "next quarter", "not now"), "not_now", 0.9, "Ask again when they said."),
        (("not interested", "no need"), "not_interested", 0.95, "Do not write again."),
    ):
        if any(w in text for w in words):
            return {"category": category, "confidence": confidence, "next_action": action}
    return {"category": "other", "confidence": 0.45, "next_action": "A person should read this."}


def answer(messages):
    system, user = messages[0]["content"], messages[-1]["content"]
    for marker, fn in (("You research companies", enrich), ("You score B2B leads", score),
                       ("You write short, plain B2B emails", draft), ("You sort replies", classify)):
        if system.startswith(marker):
            return fn(user)
    raise KeyError("unknown prompt")


class Server(ThreadingHTTPServer):
    request_queue_size = 64  # the default of 5 refuses connections when n8n sends ten at once


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, data, status=200, kind="application/json"):
        raw = data.encode() if isinstance(data, str) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        host = self.headers.get("Host", "").split(":")[0]
        if host in SITES:
            title = host.split(".")[0].replace("-", " ").title()
            return self.reply(f"<html><head><title>{title}</title><style>p{{}}</style></head><body><h1>{title}</h1>"
                              f"<p>{SITES[host]['text']}</p></body></html>", kind="text/html")
        if self.path == "/telegram/sent":
            return self.reply(sent)
        self.reply({"ok": self.path == "/health"}, 200 if self.path == "/health" else 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/v1/chat/completions":
            try:
                text = json.dumps(answer(body["messages"]))
            except KeyError as e:
                return self.reply({"error": {"message": f"no scripted answer: {e}"}}, 400)
            size = sum(len(m["content"]) for m in body["messages"])
            return self.reply({"model": "scripted-demo", "choices": [{"message": {"role": "assistant", "content": text}}],
                               "usage": {"prompt_tokens": size // 4, "completion_tokens": len(text) // 4}})
        if self.path == "/telegram/press":  # {"data": "ok:12", "chat_id": 1}
            with lock:
                updates.append({"update_id": len(updates) + 1, "callback_query": {
                    "id": str(len(updates) + 1), "data": body["data"], "from": {"id": 1, "username": "demo_approver"},
                    "message": {"message_id": 1, "chat": {"id": body.get("chat_id", 1)}, "text": "draft"}}})
            return self.reply({"ok": True})
        m = re.match(r"^/telegram/bot[^/]+/(\w+)$", self.path)
        if m and m.group(1) == "getUpdates":
            return self.reply({"ok": True, "result": [u for u in updates if u["update_id"] >= body.get("offset", 0)]})
        if m:
            with lock:
                sent.append({"method": m.group(1), **body})
            return self.reply({"ok": True, "result": {"message_id": len(sent)}})
        self.reply({"error": {"message": "not found"}}, 404)


if __name__ == "__main__":
    Server(("0.0.0.0", int(os.environ.get("PORT", "80"))), Handler).serve_forever()
