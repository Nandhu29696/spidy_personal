"""Which PostgreSQL schema each table lives in (blueprint §12.3 to §12.5, §12.10; ADR 0031).

- `core`: identity, households' membership, jobs and other engine tables.
- `ai`: agent traces, messages, pending actions, memory.
- `personal`: the household's own records.

The ORM models stay unqualified. On PostgreSQL the database's `search_path`
(set by migration 0018) finds each table in its schema; SQLite has no schemas
and keeps every table in one file. A new table must be added here, and its
migration must create it in this schema on PostgreSQL (see `table_schema`).
"""

from __future__ import annotations

CORE = "core"
AI = "ai"
PERSONAL = "personal"
SCHEMAS = (CORE, AI, PERSONAL)

# The order PostgreSQL searches. `public` first: an unqualified CREATE TABLE
# lands there, and tests/test_isolation_pg.py fails on any app table in public,
# so a table created without its schema is caught instead of silently filed.
SEARCH_PATH = ("public", CORE, AI, PERSONAL)

SCHEMA_OF: dict[str, str] = {
    # core (§12.3)
    "users": CORE,
    "oauth_accounts": CORE,
    "refresh_tokens": CORE,  # §12.10: becomes core.authentication_sessions
    "passkeys": CORE,
    "webauthn_challenges": CORE,
    "devices": CORE,
    "memberships": CORE,
    "roles": CORE,
    "permissions": CORE,
    "role_permissions": CORE,
    "invitations": CORE,
    "consents": CORE,
    "usage_records": CORE,
    "ai_spend": CORE,  # created in core by migration 0037 (ADR 0069)
    "notifications": CORE,
    "notification_preferences": CORE,
    "reminders": CORE,
    "jobs": CORE,
    "schedules": CORE,
    "domain_events": CORE,
    "consumed_events": CORE,  # created in core by migration 0027 (ADR 0047)
    "idempotency_keys": CORE,
    # ai (§12.4)
    "agent_events": AI,  # §12.10: becomes ai.agent_execution_steps
    "conversations": AI,  # created in ai by migration 0021 (ADR 0034)
    "conversation_messages": AI,  # §12.10: becomes ai.messages
    "pending_actions": AI,
    "memory_records": AI,
    "memory_embeddings": AI,  # created in ai by migration 0022 (ADR 0036)
    "item_embeddings": AI,  # created in ai by migration 0026 (ADR 0046)
    "insights": AI,  # created in ai by migration 0029 (ADR 0049)
    # personal (§12.5)
    "family_groups": PERSONAL,
    "family_members": PERSONAL,
    "documents": PERSONAL,
    "tasks": PERSONAL,
    "calendar_events": PERSONAL,
    "expenses": PERSONAL,
    "budgets": PERSONAL,
    "shopping_lists": PERSONAL,
    "shopping_list_items": PERSONAL,
    # personal voice (ADR 0041): created in personal by migration 0024, as the voice database design says
    "voice_consent_records": PERSONAL,
    "voice_profiles": PERSONAL,
    "voice_settings": PERSONAL,
    "voice_keys": PERSONAL,
    "voice_recordings": PERSONAL,  # V2 (ADR 0042), migration 0025
    "voice_quality_reports": PERSONAL,
    "voice_speakers": PERSONAL,  # ADR 0052, migration 0030
    "voice_speaker_takes": PERSONAL,
    "delivery_addresses": PERSONAL,  # ADR 0054, migration 0031
    "deliveries": PERSONAL,
    "calendar_connections": PERSONAL,
    "alert_emails": PERSONAL,  # ADR 0067, migration 0036
}


def table_schema(table: str, dialect: str) -> str | None:
    """The schema to create `table` in: its schema on PostgreSQL, none on SQLite."""
    return SCHEMA_OF[table] if dialect == "postgresql" else None
