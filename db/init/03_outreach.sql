-- Week 2: email verification, scoring, drafts, approval and sending.
-- Safe to run again, so existing installs can apply it by hand (see README, "Updating").

ALTER TABLE companies ADD COLUMN IF NOT EXISTS has_production boolean;  -- found by WF2, used by WF4
ALTER TABLE companies ADD COLUMN IF NOT EXISTS enrich_attempts int NOT NULL DEFAULT 0;

ALTER TABLE contacts
  ADD COLUMN IF NOT EXISTS email_note        text,                       -- how the address was found or why it failed
  ADD COLUMN IF NOT EXISTS verify_attempts   int NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS verify_claimed_at timestamptz,                -- a claim older than one hour can be taken again
  ADD COLUMN IF NOT EXISTS score_attempts    int NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS score_claimed_at  timestamptz,
  ADD COLUMN IF NOT EXISTS draft_attempts    int NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS draft_claimed_at  timestamptz,
  ADD COLUMN IF NOT EXISTS last_error        text;

ALTER TABLE messages
  ADD COLUMN IF NOT EXISTS notified_at     timestamptz,                  -- draft was shown to the approver
  ADD COLUMN IF NOT EXISTS decided_at      timestamptz,
  ADD COLUMN IF NOT EXISTS decided_by      text,
  ADD COLUMN IF NOT EXISTS smtp_message_id text,
  ADD COLUMN IF NOT EXISTS error           text;

-- One live email per contact and step, whatever happens in the workflows.
CREATE UNIQUE INDEX IF NOT EXISTS messages_one_live_per_step
  ON messages (contact_id, step) WHERE direction = 'out' AND status <> 'rejected';

-- Small key/value store, e.g. the position in the Telegram update queue.
CREATE TABLE IF NOT EXISTS app_state (
  key        text PRIMARY KEY,
  value      text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- True when the address or its whole domain must never be emailed.
CREATE OR REPLACE FUNCTION is_suppressed(addr text) RETURNS boolean AS $$
  SELECT EXISTS (
    SELECT 1 FROM suppression
    WHERE value IN (lower(addr), split_part(lower(addr), '@', 2))
  );
$$ LANGUAGE sql STABLE;

-- Everything waiting for a person, for NocoDB.
CREATE OR REPLACE VIEW approval_queue AS
SELECT m.id AS message_id, co.name AS company, ct.full_name, ct.title, ct.email,
       ct.fit_score, m.step, m.subject, m.body, m.created_at
FROM messages m
JOIN contacts ct ON ct.id = m.contact_id
JOIN companies co ON co.id = ct.company_id
WHERE m.direction = 'out' AND m.status = 'draft'
ORDER BY m.created_at;
