"""LeadFlow dashboard: one read-only page, rendered on the server. Standard library plus psycopg.

It shows names and emails of real people in live mode and has no login,
so docker-compose.yml publishes it on 127.0.0.1 only. Keep it that way.
"""
import os
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import queries

CSS = """
:root{--page:#f4f6f5;--card:#fff;--ink:#17211d;--soft:#5a6963;--line:#dde4e0;--bar:#1f7a5c;--track:#e9efec;--warn:#8a5200;--warnbg:#fdf1dd}
@media(prefers-color-scheme:dark){:root{--page:#111715;--card:#19211e;--ink:#e8efec;--soft:#9dada6;--line:#2c3833;--bar:#3fa57f;--track:#232e2a;--warn:#f0bd6b;--warnbg:#38290f}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 20px 60px}header{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:baseline;margin-bottom:20px}
h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 12px}header p,.empty,small{color:var(--soft);margin:0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:16px}section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:18px 20px;min-width:0}
.wide{grid-column:1/-1}.f{display:grid;grid-template-columns:130px 1fr 40px;gap:12px;align-items:center;padding:5px 0}
.track{height:16px;background:var(--track);border-radius:0 4px 4px 0}.track i{display:block;height:100%;background:var(--bar);border-radius:0 4px 4px 0}
.f b{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}
th{text-align:left;font-weight:500;color:var(--soft);font-size:13px}th,td{padding:7px 14px 7px 0;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}
.n{text-align:right;font-variant-numeric:tabular-nums}.flag{background:var(--warnbg);color:var(--warn);border-radius:4px;padding:1px 7px;font-size:13px;white-space:nowrap}
details{border-bottom:1px solid var(--line);padding:9px 0}details:last-child{border:0}summary{cursor:pointer}pre{white-space:pre-wrap;font:inherit;margin:10px 0 4px;padding-left:16px;color:var(--soft)}
"""
LABEL = {"companies": "Companies found", "enriched": "Website read", "people": "People named", "good_fit": "Good fit",
         "contacted": "Emailed", "replied": "Replied", "booked": "Meeting booked"}


def h(value):
    return escape("" if value is None else str(value))


def words(value):
    return h(str(value).replace("_", " "))


def table(head, body, empty):
    """head: (title, is_number) pairs. Cells in body are already escaped."""
    if not body:
        return f'<p class="empty">{h(empty)}</p>'
    cls = [' class="n"' if num else "" for _, num in head]
    top = "".join(f"<th{c}>{h(t)}</th>" for (t, _), c in zip(head, cls))
    lines = "".join("<tr>" + "".join(f"<td{c}>{cell}</td>" for cell, c in zip(row, cls)) + "</tr>" for row in body)
    return f'<div class="scroll"><table><thead><tr>{top}</tr></thead><tbody>{lines}</tbody></table></div>'


def page():
    f = queries.funnel()
    top = max(f["companies"], f["people"], 1)
    funnel = "".join(f'<div class="f"><span>{h(LABEL[k])}</span><div class="track"><i style="width:{100 * v / top:.1f}%"></i></div><b>{v}</b></div>'
                     for k, v in f.items())
    leads = table([("Person", 0), ("Company", 0), ("Fit", 1), ("Stage", 0), ("Why this score", 0)],
                  [(f'{h(r["full_name"])}<br><small>{h(r["title"])}</small>', h(r["company"]), h(r["fit_score"]), words(r["stage"]),
                    f'<small>{h(r["fit_reason"])}</small>') for r in queries.leads(limit=25)], "No people yet. Run WF1 and WF2.")
    waiting = "".join(f'<details><summary>{h(r["full_name"])}, {h(r["company"])}: {h(r["subject"])}</summary><pre>{h(r["body"])}</pre></details>'
                      for r in queries.waiting()) or '<p class="empty">Nothing is waiting.</p>'
    replies = table([("Person", 0), ("Category", 0), ("Sure", 1), ("Next", 0)],
                    [(f'{h(r["full_name"])}<br><small>{h(r["body"][:90])}</small>',
                      words(r["category"]) + (' <span class="flag">please read</span>' if r["needs_review"] else ""),
                      f'{r["confidence"]:.0%}' if r["decided_by"] == "llm" else words(r["decided_by"]), h(r["next_action"])) for r in queries.replies()],
                    "No replies yet.")
    costs = table([("Workflow", 0), ("Calls", 1), ("Tokens in", 1), ("Tokens out", 1), ("USD", 1)],
                  [(h(r["workflow"]), r["calls"], f'{r["tokens_in"]:,}', f'{r["tokens_out"]:,}', h(r["usd"])) for r in queries.costs()], "No LLM calls yet.")
    meetings = table([("Person", 0), ("Starts", 0), ("Status", 0)],
                     [(f'{h(r["full_name"])}, {h(r["company"])}', f'{r["start_at"]:%d %b %Y, %H:%M %Z}', words(r["status"])) for r in queries.bookings()],
                     "No meetings yet.")
    problems = [(f'{h(r["workflow"])}', h(r["message"])) for r in queries.errors()]
    problems += [(f'WF5 checks, {h(r["full_name"])}', h(r["last_error"])) for r in queries.rejected_drafts()]
    problems = table([("Where", 0), ("What happened", 0)], problems, "No open problems.")
    mode = "Demo mode, fictional companies" if os.environ.get("OUTREACH_MODE", "demo") != "live" else "Live mode"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LeadFlow</title><style>{CSS}</style></head><body><main><header><h1>LeadFlow</h1><p>{h(mode)}. Read-only view.</p></header><div class="grid">
<section><h2>Funnel</h2>{funnel}</section><section><h2>Waiting for approval</h2>{waiting}</section>
<section class="wide"><h2>People</h2>{leads}</section><section class="wide"><h2>Replies</h2>{replies}</section>
<section><h2>Meetings</h2>{meetings}</section><section><h2>LLM use, last 30 days</h2>{costs}</section>
<section class="wide"><h2>Needs attention</h2>{problems}</section></div></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        status, body = 200, ""
        if self.path != "/":
            status, body = 404, "Not found"
        else:
            try:
                body = page()
            except queries.psycopg.Error as e:
                print("database error:", e, flush=True)  # details stay in the log
                status, body = 503, "The database is not reachable. See: docker compose logs dashboard"
        raw = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
