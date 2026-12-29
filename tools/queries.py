"""Read-only questions about the pipeline, shared by the dashboard and the MCP server."""
import os

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("DATABASE_URL", "postgresql://leadflow_ro@localhost:5432/leadflow")


def rows(sql, params=()):
    # Read-only twice: the role may only SELECT, and the session refuses writes as well.
    with psycopg.connect(DSN, row_factory=dict_row, connect_timeout=5, options="-c default_transaction_read_only=on") as c:
        return c.execute(sql, params).fetchall()


def funnel():
    """How many leads are at least this far. `contacted` counts everybody who was sent an email."""
    return rows("""
        SELECT (SELECT count(*) FROM companies) AS companies,
               (SELECT count(*) FROM companies WHERE status = 'enriched') AS enriched,
               (SELECT count(*) FROM contacts) AS people,
               (SELECT count(*) FROM contacts ct JOIN companies co ON co.id = ct.company_id
                  JOIN campaigns ca ON ca.id = co.campaign_id WHERE ct.fit_score >= ca.min_fit_score) AS good_fit,
               (SELECT count(DISTINCT contact_id) FROM messages WHERE direction = 'out' AND status = 'sent') AS contacted,
               (SELECT count(DISTINCT m.contact_id) FROM messages m JOIN replies r ON r.message_id = m.id
                  WHERE r.category NOT IN ('out_of_office', 'bounce')) AS replied,
               (SELECT count(DISTINCT contact_id) FROM bookings WHERE status IN ('scheduled', 'rescheduled', 'completed')) AS booked
    """)[0]


def leads(stage=None, min_score=0, limit=50):
    return rows("""
        SELECT ct.id, ct.full_name, ct.title, co.name AS company, co.industry, ct.fit_score, ct.fit_reason, ct.stage, ct.email_status
        FROM contacts ct JOIN companies co ON co.id = ct.company_id
        WHERE (%(stage)s::text IS NULL OR ct.stage = %(stage)s) AND COALESCE(ct.fit_score, 0) >= %(min)s
        ORDER BY ct.fit_score DESC NULLS LAST, ct.id LIMIT %(limit)s
    """, {"stage": stage, "min": min_score, "limit": max(1, min(limit, 200))})


def history(contact_id):
    return rows("""
        SELECT m.direction, m.kind, m.step, m.status, m.subject, m.body, COALESCE(m.sent_at, m.created_at) AS at,
               r.category, r.confidence, r.next_action
        FROM messages m LEFT JOIN replies r ON r.message_id = m.id
        WHERE m.contact_id = %s ORDER BY at, m.id
    """, (contact_id,))


def waiting():
    return rows("""
        SELECT q.message_id, q.company, q.full_name, q.title, q.fit_score, m.kind, q.step, q.subject, q.body, q.created_at
        FROM approval_queue q JOIN messages m ON m.id = q.message_id ORDER BY q.created_at LIMIT 50
    """)


def replies(limit=30):
    return rows("""
        SELECT co.name AS company, ct.full_name, r.category, r.confidence, r.decided_by,
               r.needs_review AND r.reviewed_at IS NULL AS needs_review, r.next_action, m.body, m.created_at
        FROM replies r JOIN messages m ON m.id = r.message_id
        JOIN contacts ct ON ct.id = m.contact_id JOIN companies co ON co.id = ct.company_id
        ORDER BY m.created_at DESC, r.id DESC LIMIT %s
    """, (max(1, min(limit, 200)),))


def bookings():
    return rows("""
        SELECT co.name AS company, ct.full_name, b.start_at, b.status
        FROM bookings b JOIN contacts ct ON ct.id = b.contact_id JOIN companies co ON co.id = ct.company_id
        ORDER BY b.start_at DESC LIMIT 50
    """)


def costs(days=30):
    return rows("""
        SELECT workflow, count(*) AS calls, sum(units_in) AS tokens_in, sum(units_out) AS tokens_out, round(sum(usd), 4) AS usd
        FROM costs WHERE created_at >= now() - %s * interval '1 day' GROUP BY 1 ORDER BY 1
    """, (max(1, min(days, 365)),))


def errors(limit=20):
    return rows("""
        SELECT workflow, node, message, created_at FROM workflow_errors
        WHERE resolved_at IS NULL ORDER BY created_at DESC LIMIT %s
    """, (max(1, min(limit, 100)),))


def rejected_drafts():
    return rows("SELECT full_name, last_error FROM contacts WHERE last_error LIKE 'Draft rejected by checks%%' ORDER BY id")
