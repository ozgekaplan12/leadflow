# LeadFlow

Open-source, self-hosted B2B sales automation built with **n8n**, **PostgreSQL** and an **LLM**: from finding companies to booked meetings, with a human approving every first email.

> Status: **week 1 of 4, work in progress.** Discovery and enrichment work; outreach, replies and booking are next. See the [roadmap](#roadmap).

## What it does

1. **Discovery** imports target companies (CSV now, Google Maps via Apify later) and dedupes them by domain.
2. **Enrichment** reads each company's website and uses an LLM to write a short summary, label the industry, flag whether it runs its own production, list likely pain points, and extract decision-makers **only when they are named on the page**, with the quoted evidence.
3. *(next)* Email verification, ICP scoring, personalized drafts approved in Telegram, rate-limited sending, reply classification and Cal.com booking.

Every step writes its state to Postgres, so a failing step never breaks the others, and every LLM call is logged with its token count and cost.

## Architecture

```
CSV / Apify ──▶ WF1 Discovery ──▶ WF2 Enrichment ──▶ WF3 Verify ──▶ WF4 Score ──▶ WF5 Draft + human approval
                                                                                        │
             WF8 Booking ◀── WF7 Reply classification ◀── WF6 Send (daily limits, follow-ups)

                     all steps read and write ──▶ PostgreSQL
                                                     │
                         NocoDB (CRM view) · Metabase (funnel, cost) · MCP server (ask Claude / ChatGPT)
```

| Service  | Local URL               | Purpose                                   |
| -------- | ----------------------- | ----------------------------------------- |
| n8n      | http://localhost:5678   | Workflows                                 |
| NocoDB   | http://localhost:8080   | CRM-style view of the `leadflow` database |
| Mailpit  | http://localhost:8025   | Catches every outgoing email in demo mode |
| Postgres | localhost:5432          | All pipeline state                        |

## Quick start

Requirements: Docker with Compose, and either an LLM API key or [Ollama](https://ollama.com) on your computer.

```bash
cp .env.example .env          # set passwords, encryption key and LLM settings
docker compose up -d
```

The first start creates the databases, the schema (`db/init/01_schema.sql`) and a fictional demo campaign.

### Connect n8n to the database

1. Open http://localhost:5678 and create your n8n owner account.
2. **Credentials → Add credential → Postgres**, name it **`LeadFlow DB`**:
   host `postgres`, port `5432`, database `leadflow`, user and password from your `.env`.
3. Import the workflows:

```bash
docker compose exec n8n n8n import:workflow --separate --input=/workflows
```

4. Open each workflow once and, if n8n asks, pick `LeadFlow DB` in the Postgres nodes.

### Run the first two steps

1. Put your target list in `data/companies.csv` (same columns as `data/companies.example.csv`: `name,domain,city,industry`).
2. Run **WF1 Discovery** with *Test workflow*. Companies appear in the `companies` table with status `new`.
3. Run **WF2 Enrichment** (or activate it: it runs every 15 minutes). Companies move to `enriched`, and named decision-makers appear in `contacts`.
4. Check the results in NocoDB, and the spend with:

```sql
SELECT * FROM funnel;
SELECT * FROM cost_summary;
```

Companies whose LLM call failed get status `error` with the reason in `error`. To retry them:

```sql
UPDATE companies SET status = 'new', error = NULL WHERE status = 'error';
```

Running WF1 again is safe: companies already in the table are skipped.

## Project layout

```
docker-compose.yml        n8n, Postgres, NocoDB, Mailpit
.env.example              settings (copy to .env)
db/init/                  databases, schema and demo campaign (run on first start)
n8n/workflows/            importable n8n workflows
prompts/                  LLM prompts, read by the workflows at run time
prompts/schemas/          JSON schemas of the LLM outputs
data/                     input lists (CSV)
```

Prompts live in files, not inside the workflows, so they can be reviewed and versioned like code.

## Design choices

- **Human in the loop.** No first email goes out without approval, and low-confidence reply classifications go to a person.
- **No invented data.** The enrichment prompt only extracts people named on the page and must quote its evidence.
- **Cost is measured.** Every LLM call writes a row to `costs`; set your provider's prices in `.env`.
- **Deliverability and compliance first.** Separate sending domain, daily limits, a suppression list checked before every send, an opt-out line in every email. No LinkedIn automation: it breaks LinkedIn's terms, so profiles are stored for manual outreach only.
- **Demo mode.** Outgoing mail goes to Mailpit, so the demo never emails real people.

## Roadmap

- [x] Week 1: Docker setup, schema, WF1 Discovery, WF2 Enrichment
- [ ] Week 2: WF3 email verification (Reacher), WF4 ICP scoring, WF5 drafts with Telegram approval, WF6 sending to Mailpit
- [ ] Week 3: WF7 inbox + reply classification with a labelled regression set, WF8 Cal.com booking, error workflow
- [ ] Week 4: Metabase dashboard, read-only MCP server, demo video

## License

MIT
