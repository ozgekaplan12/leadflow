#!/bin/sh
# Plays the whole pipeline once with fictional companies and scripted model answers.
# Start the stack first (see README, "Try the demo"). Approvals are done by this script, only here.
set -eu
COMPOSE="${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.demo.yml}"
# The second port keeps this run apart from the n8n server in the same container.
N8N="${N8N:-$COMPOSE exec -T -e N8N_RUNNERS_BROKER_PORT=5690 n8n n8n}"
SQL="${SQL:-$COMPOSE exec -T postgres sh -c 'exec psql -q -U \"\$POSTGRES_USER\" -d leadflow'}"

sql() { printf '%s\n' "$1" | eval "$SQL"; }
run() {
  printf '%s\n' "- $2"
  if ! out=$($N8N execute --id="$1" 2>&1) || ! printf '%s' "$out" | grep -q 'Execution was successful'; then
    printf '%s\n' "$out" | tail -n 20 >&2; echo "$2 failed" >&2; exit 1
  fi
}
approve() { sql "UPDATE messages SET status = 'approved', decided_at = now(), decided_by = 'demo script' WHERE status = 'draft' AND direction = 'out';"; }

run lfWF1Discovery01 "WF1: import companies"
run lfWF2Enrichmnt01 "WF2: read websites, find people"
run lfWF3VerifyEml01 "WF3: guess addresses (first 5 people)"
run lfWF3VerifyEml01 "WF3: guess addresses (the rest)"
run lfWF4IcpScoring1 "WF4: score against the ideal customer profile"
run lfWF5EmailDraft1 "WF5: write drafts"
sql "UPDATE contacts SET draft_claimed_at = NULL;" # skip the one-hour wait before the rejected draft is tried again
run lfWF5EmailDraft1 "WF5: write the rest, and a new draft for the rejected one"
approve
run lfWF6SendEmails1 "WF6: send approved emails"
run lfWF7ReplyClass1 "WF7: read and sort the demo replies"
run lfWF8BookingLnk1 "WF8: draft the booking email"
approve
run lfWF6SendEmails1 "WF6: send the booking email"
sql "SELECT * FROM funnel;"
sql "SELECT ct.full_name, r.category, r.decided_by, ct.stage FROM replies r JOIN messages m ON m.id = r.message_id JOIN contacts ct ON ct.id = m.contact_id ORDER BY ct.full_name;"
echo "Done. Dashboard: http://localhost:8090   Sent emails: http://localhost:8025"
