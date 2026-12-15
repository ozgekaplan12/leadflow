-- LeadFlow schema. Every workflow reads and writes its state here,
-- so one failing step never breaks the others and every lead's history is traceable.

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Campaign: who we sell to and how outreach behaves.
CREATE TABLE campaigns (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name          text NOT NULL UNIQUE,
  seller_name   text NOT NULL,              -- the company doing the outreach
  offer         text NOT NULL,              -- what is being sold, in one paragraph
  icp_prompt    text NOT NULL,              -- ideal customer profile, used by the scoring step
  min_fit_score int  NOT NULL DEFAULT 60 CHECK (min_fit_score BETWEEN 0 AND 100),
  daily_limit   int  NOT NULL DEFAULT 20 CHECK (daily_limit > 0),
  step_days     int[] NOT NULL DEFAULT '{0,3,7}',  -- first email, then follow-ups on these days
  active        boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Companies found by discovery. The domain is the dedupe key.
CREATE TABLE companies (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  campaign_id   bigint REFERENCES campaigns(id),
  domain        text NOT NULL UNIQUE CHECK (domain = lower(domain) AND domain !~ '[/\s]'),  -- bare host, e.g. example.com
  name          text NOT NULL,
  industry      text,
  city          text,
  size_hint     text,                       -- e.g. "50-200 employees", as the website suggests
  summary       text,                       -- LLM summary of what the company does
  pain_points   text[],                     -- LLM guesses used for personalization
  source        text NOT NULL DEFAULT 'csv',
  status        text NOT NULL DEFAULT 'new'
                CHECK (status IN ('new','enriching','enriched','no_website','error','skipped')),
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX companies_status_idx ON companies (status);
CREATE TRIGGER companies_updated_at BEFORE UPDATE ON companies
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- People at those companies (decision-makers).
CREATE TABLE contacts (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  company_id    bigint NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  full_name     text NOT NULL,
  title         text,
  email         text,
  email_status  text NOT NULL DEFAULT 'unknown'
                CHECK (email_status IN ('unknown','valid','risky','invalid')),
  linkedin_url  text,                       -- stored for manual outreach only; never automated
  source        text NOT NULL DEFAULT 'website',  -- website | apollo | manual
  fit_score     int CHECK (fit_score BETWEEN 0 AND 100),
  fit_reason    text,
  stage         text NOT NULL DEFAULT 'new'
                CHECK (stage IN ('new','queued','contacted','replied','booked','won','lost','do_not_contact')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (company_id, full_name)
);
CREATE UNIQUE INDEX contacts_email_uidx ON contacts (lower(email)) WHERE email IS NOT NULL;
CREATE INDEX contacts_stage_idx ON contacts (stage);
CREATE TRIGGER contacts_updated_at BEFORE UPDATE ON contacts
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Every email in and out.
CREATE TABLE messages (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  contact_id    bigint NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  campaign_id   bigint NOT NULL REFERENCES campaigns(id),
  step          int NOT NULL DEFAULT 0,     -- 0 = first email, 1.. = follow-ups
  direction     text NOT NULL CHECK (direction IN ('out','in')),
  status        text NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','approved','rejected','queued','sent','received','failed')),
  subject       text,
  body          text NOT NULL,
  thread_id     text,
  scheduled_at  timestamptz,
  sent_at       timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_status_idx ON messages (status, scheduled_at);

-- LLM classification of incoming replies.
CREATE TABLE replies (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  message_id    bigint NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
  category      text NOT NULL
                CHECK (category IN ('interested','not_now','not_interested','out_of_office','unsubscribe','bounce','other')),
  confidence    numeric(3,2) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  next_action   text NOT NULL,
  needs_review  boolean NOT NULL DEFAULT false,  -- true when confidence is below the threshold
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE bookings (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  contact_id    bigint NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  start_at      timestamptz NOT NULL,
  cal_event_id  text UNIQUE,
  status        text NOT NULL DEFAULT 'scheduled'
                CHECK (status IN ('scheduled','rescheduled','cancelled','completed','no_show')),
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Never email these again. Checked before every send.
CREATE TABLE suppression (
  value         text PRIMARY KEY CHECK (value = lower(value)),  -- an email or a whole domain
  reason        text NOT NULL CHECK (reason IN ('unsubscribe','bounce','manual','complaint')),
  added_at      timestamptz NOT NULL DEFAULT now()
);

-- Cost of every LLM / API call, so cost per lead and per meeting is a query, not a guess.
CREATE TABLE costs (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  workflow      text NOT NULL,              -- e.g. 'WF2 Enrichment'
  provider      text NOT NULL,              -- e.g. 'llm', 'apollo', 'apify'
  model         text,
  units_in      int NOT NULL DEFAULT 0,     -- input tokens, credits, requests...
  units_out     int NOT NULL DEFAULT 0,
  usd           numeric(10,6) NOT NULL DEFAULT 0,
  company_id    bigint REFERENCES companies(id) ON DELETE SET NULL,
  contact_id    bigint REFERENCES contacts(id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX costs_created_idx ON costs (created_at);

-- Handy views for NocoDB / Metabase.
CREATE VIEW funnel AS
SELECT
  (SELECT count(*) FROM companies)                                  AS companies_found,
  (SELECT count(*) FROM companies WHERE status = 'enriched')        AS companies_enriched,
  (SELECT count(*) FROM contacts)                                   AS contacts_found,
  (SELECT count(*) FROM contacts WHERE email_status = 'valid')      AS contacts_verified,
  (SELECT count(*) FROM contacts WHERE stage IN ('contacted','replied','booked','won','lost')) AS contacted,
  (SELECT count(*) FROM contacts WHERE stage IN ('replied','booked','won'))                   AS replied,
  (SELECT count(*) FROM contacts WHERE stage IN ('booked','won'))                             AS booked;

CREATE VIEW cost_summary AS
SELECT
  date_trunc('day', created_at)::date AS day,
  workflow,
  count(*)                            AS calls,
  sum(units_in)                       AS units_in,
  sum(units_out)                      AS units_out,
  round(sum(usd), 4)                  AS usd
FROM costs
GROUP BY 1, 2
ORDER BY 1 DESC, 2;
