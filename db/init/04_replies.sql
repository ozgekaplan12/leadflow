-- Week 3: incoming replies, booking emails, bookings and workflow errors. Safe to run again.

ALTER TABLE messages
  ADD COLUMN IF NOT EXISTS kind                text NOT NULL DEFAULT 'sequence',  -- sequence | booking
  ADD COLUMN IF NOT EXISTS classify_claimed_at timestamptz;

ALTER TABLE replies
  ADD COLUMN IF NOT EXISTS decided_by  text NOT NULL DEFAULT 'llm',               -- rule | llm | fallback
  ADD COLUMN IF NOT EXISTS reviewed_at timestamptz;                               -- set by a person in NocoDB

-- The same incoming email is stored once, however often the inbox is read.
CREATE UNIQUE INDEX IF NOT EXISTS messages_incoming_once ON messages (smtp_message_id) WHERE direction = 'in';

-- Cal.com gives a moved booking a new id. The old ones are kept, so late copies of old events are recognised.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS old_event_ids text[] NOT NULL DEFAULT '{}';

-- What went wrong, written by the error workflow and by steps that need a person.
CREATE TABLE IF NOT EXISTS workflow_errors (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  workflow     text NOT NULL,
  node         text,
  message      text NOT NULL,
  execution_id text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  resolved_at  timestamptz
);

-- Replies the model was not sure about, for NocoDB.
CREATE OR REPLACE VIEW review_queue AS
SELECT r.id AS reply_id, co.name AS company, ct.full_name, ct.email, r.category, r.confidence,
       r.next_action, m.body, m.created_at
FROM replies r
JOIN messages m ON m.id = r.message_id
JOIN contacts ct ON ct.id = m.contact_id
JOIN companies co ON co.id = ct.company_id
WHERE r.needs_review AND r.reviewed_at IS NULL
ORDER BY m.created_at;
