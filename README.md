# LeadFlow

Open-source, self-hosted B2B sales automation built with **n8n**, **PostgreSQL** and an **LLM**: from finding companies to booked meetings, with a human approving every email.

The demo runs offline with fictional companies. See [what was tested](#what-was-tested).

![Dashboard after the demo run](docs/dashboard.png)

[Watch the demo video](docs/demo.mp4) (97 seconds, no sound)

## What it does

1. **Discovery** imports target companies from a CSV file and dedupes them by domain.
2. **Enrichment** reads each company's website and uses an LLM to write a short summary, label the industry, flag whether it runs its own production, list likely pain points, and extract decision-makers **only when they are named on the page**, with the quoted evidence.
3. **Verification** builds the likely addresses of each person and keeps one only if the mail server confirms it ([Reacher](https://github.com/reacherhq/check-if-email-exists)).
4. **Scoring** rates company and person against the campaign's ideal customer profile, with a reason. Only people above the threshold go on.
5. **Drafting** writes a short email. Code checks reject drafts with invented numbers, claims about other customers, links, placeholders or the wrong length before anyone sees them.
6. **Approval** happens in Telegram (Approve / Rewrite / Reject) or in NocoDB. Follow-ups need approval too.
7. **Sending** respects a daily limit, working hours and a suppression list, and never sends the same email twice.
8. **Replies** stop the follow-ups at once. Clear refusals and bounces are handled by rules, the rest by the LLM. Unsure answers go to a person.
9. **Booking** drafts an email with your Cal.com link for interested people. A signed webhook records the meeting.
10. **Dashboard, MCP server and alerts:** a read-only page, a read-only MCP server for Claude, and an error workflow.

Every step writes its state to Postgres, so a failing step never breaks the others, and every LLM call is logged with its token count and cost.

## Architecture

```
CSV ──▶ WF1 Discovery ──▶ WF2 Enrichment ──▶ WF3 Verify ──▶ WF4 Score ──▶ WF5 Draft ──▶ human approval
                                                                                            │
 Cal.com ──▶ WF8b Events    WF8 Booking link ◀── WF7 Replies ◀── inbox ◀── WF6 Send ◀───────┘

            all steps read and write ──▶ PostgreSQL ◀── WF9 Error alerts
                                             │
              NocoDB (edit, approve) · dashboard (read-only) · MCP server (read-only)
```

| Service  | Local URL               | Purpose                                   |
| -------- | ----------------------- | ----------------------------------------- |
| n8n      | http://localhost:5678   | Workflows                                 |
| NocoDB   | http://localhost:8080   | CRM-style view of the `leadflow` database |
| Dashboard | http://localhost:8090  | Funnel, drafts, replies, cost, problems   |
| Mailpit  | http://localhost:8025   | Catches every outgoing email in demo mode |
| Postgres | localhost:5432          | All pipeline state                        |

## Try the demo

Needs only Docker with Compose. No accounts and no API keys: the company websites are fictional and the model answers are **scripted** by `demo/server.py`, which is not an AI model.

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --build
docker compose exec n8n node /setup/setup.js     # saves the credentials, imports the workflows
sh demo/run.sh                                   # plays the whole pipeline once
```

Then open the dashboard and Mailpit. Some scripted answers are wrong on purpose: an invented person is dropped, and a draft with an invented "45%" is rejected and written again.

To see a booking arrive, publish **WF8b Cal.com events** in n8n and run `python3 demo/book.py`.

## Use it with a real model

Requirements: Docker with Compose, and either an LLM API key or [Ollama](https://ollama.com) on your computer.

```bash
cp .env.example .env          # set passwords, encryption key and LLM settings
docker compose up -d --build
docker compose exec n8n node /setup/setup.js
```

The first start creates the databases, the schema (`db/init/`) and a fictional campaign. Open http://localhost:5678 and create your n8n owner account; the workflows are already there.

### Run the first two steps

1. Put your target list in `data/companies.csv` (same columns as `data/companies.example.csv`: `name,domain,city,industry`).
2. Run **WF1 Discovery** with *Test workflow*. Companies appear in the `companies` table with status `new`.
3. Run **WF2 Enrichment** (or activate it: it runs every 15 minutes). Companies move to `enriched`, and named decision-makers appear in `contacts`.
4. Check the results in NocoDB, and the spend with:

```sql
SELECT * FROM funnel;
SELECT * FROM cost_summary;
```

Companies whose LLM call failed get status `error` with the reason in `error`, and are tried again after 10 minutes, 3 times at most. To start over with one:

```sql
UPDATE companies SET status = 'new', enrich_attempts = 0, error = NULL WHERE domain = 'example.com';
```

Running WF1 again is safe: companies already in the table are skipped.

### Run the outreach steps

1. Run **WF3 Email verification** and **WF4 ICP scoring**. In demo mode WF3 only guesses an address and marks it `demo: guessed address, not checked`.
2. Run **WF5 Email drafts**. Drafts wait in the `approval_queue` view.
3. Approve them, in one of two ways:
   - **Telegram:** set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`, restart n8n and activate **WF5b Telegram approvals**. It polls once a minute, so no public address is needed. Presses from other chats are ignored.
   - **NocoDB:** change `status` from `draft` to `approved` in the `messages` table.
4. Run **WF6 Send emails** and open Mailpit at http://localhost:8025.

Follow-ups are drafted on the days in `campaigns.step_days` (3 and 7 by default) and wait for approval like the first email.

### Replies and booking

1. Run **WF7** by hand to sort the made-up replies in `data/replies.example.json`. When the workflow is published it reads your IMAP inbox instead.
2. Replies below `REPLY_REVIEW_BELOW` wait in the `review_queue` view. Correct `category` if needed and set `reviewed_at`.
3. Set `BOOKING_URL` and run **WF8**. The booking email waits for approval like every other one.
4. For **WF8b**, add a webhook in Cal.com that points to `/webhook/leadflow-cal` on your n8n address, with the secret from `CAL_WEBHOOK_SECRET`. Expose only that path to the internet, not the n8n editor and not the dashboard.

![WF7 in n8n](docs/wf7.png)

How each reply is handled:

| Reply | Decided by | What happens |
| ----- | ---------- | ------------ |
| "No", "unsubscribe", "remove me" | rule | suppression list, never emailed again |
| Undelivered mail | rule | suppression list, address marked invalid |
| Not interested | LLM | suppression list, because every email promises it |
| Interested | LLM | alert and booking email draft |
| Not now | LLM | sequence stays stopped |
| Out of office | LLM | sequence goes on |
| Unclear, or the LLM failed | person | sequence stays stopped until somebody reads it |

### Measure your model

`evals/replies.jsonl` holds 32 labelled replies, with refusals in other languages, irony and an injection attempt. Run them against your own model before you trust it:

```bash
LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama LLM_MODEL=qwen2.5:7b-instruct python3 evals/run_replies.py
```

`tools/claude_bridge.py` lets you use the Claude Code CLI you are signed in to as that model, for tests on your own computer.

### Ask Claude about the pipeline

The MCP server has seven tools (funnel, leads, history, drafts, replies, cost, errors). None of them writes, and its database login can only `SELECT`. Example for Claude Desktop:

```json
{
  "mcpServers": {
    "leadflow": {
      "command": "docker",
      "args": ["compose", "-f", "/full/path/to/leadflow/docker-compose.yml", "exec", "-T", "dashboard", "python", "mcp_server.py"]
    }
  }
}
```

### Going live

Set `OUTREACH_MODE=live`, start Reacher with `docker compose --profile live up -d`, and fill in the `SMTP_*` and `IMAP_*` settings, then run `n8n/setup.js` again. Outbound port 25 must be open for verification; many home connections and cloud providers block it. If it is blocked, addresses stay `unknown` and nobody is emailed. Addresses found in demo mode are never used in live mode.

Domains that accept every address give `risky`: those people are scored, but not emailed automatically.

### Updating an older install

The database scripts run only on the first start. On an existing install run the new ones by hand; they are safe to repeat:

```bash
docker compose up -d --build
for f in 03_outreach 04_replies; do
  docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d leadflow' < db/init/$f.sql
done
docker compose exec postgres sh /docker-entrypoint-initdb.d/05_readonly.sh
docker compose exec n8n node /setup/setup.js
```

## Project layout

```
docker-compose.yml        n8n, Postgres, NocoDB, Mailpit, dashboard
docker-compose.demo.yml   adds the offline demo backend
.env.example              settings (copy to .env)
db/init/                  schema, demo campaign, read-only login (run on first start)
n8n/workflows/            importable n8n workflows
n8n/setup.js              saves credentials and imports the workflows
prompts/                  LLM prompts, read by the workflows at run time
prompts/schemas/          JSON schemas of the LLM outputs
tools/                    dashboard and MCP server (Python)
evals/                    labelled replies and the script that scores a model
demo/                     fictional websites, scripted answers, demo run
data/                     input lists (CSV) and made-up replies
```

Prompts live in files, not inside the workflows, so they can be reviewed and versioned like code.

## Design choices

- **Human in the loop.** No email goes out without approval, and low-confidence reply classifications go to a person.
- **No invented data.** People who are not named on the page are dropped by code, and so are drafts with a number that was not in the input.
- **Cost is measured.** Every LLM call writes a row to `costs`; set your provider's prices in `.env`.
- **Deliverability and compliance first.** Separate sending domain, daily limits, a suppression list checked before every send, an opt-out line in every email. No LinkedIn automation: it breaks LinkedIn's terms, so profiles are stored for manual outreach only.
- **Demo mode.** On by default. Every recipient is rewritten to a `.invalid` address, so the demo cannot email real people even with a wrong SMTP setting.
- **At most once.** An email is claimed before it is sent. If something stops in the middle it stays `queued` for a person to check, and is not sent again.

## What was tested

With Docker on a Mac (OrbStack, Apple silicon), from an empty database:

- the full path from CSV to booked meeting, with the scripted answers and with a real model (Claude Haiku through `tools/claude_bridge.py`)
- 32 labelled replies with Claude Haiku, one run: 30 sorted as labelled, 3 sent to a person. Both mistakes were refusals or irony sorted as another kind of refusal; nothing was wrongly marked as interested. The set is small and was written for this project, so measure again with your own replies.

With n8n and PostgreSQL directly, against fake services:

- running each step twice (nothing is sent or stored twice), and trying failed companies again
- Telegram approval: approve, reject, rewrite, second press, press from another chat
- Cal.com webhook: wrong signature, repeated, moved and cancelled bookings, unknown address, broken date
- the error workflow, the seven MCP tools, and that the read-only login cannot write

The first real model run also found problems that the scripted answers could not: drafts with unproven statements about other customers. The prompt and the checks now refuse those.

## Roadmap

- [ ] Google Maps import for WF1

## License

MIT
