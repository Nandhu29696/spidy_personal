"""The schema uses the blueprint's names (§12.5, §12.10; DIS-01; ADR 0019).

No table keeps a Business-edition name, and every column that points at the
household is called `tenant_id`, so RLS policies and the shared engine can
rely on one name."""

from app.db.base import Base
import app.db.models  # noqa: F401  (registers every model)

OLD_TABLES = {"companies", "employees", "employee_documents"}
OLD_COLUMNS = {"company_id", "household_id", "employee_id"}


def test_no_table_or_column_keeps_an_old_name() -> None:
    tables = Base.metadata.tables
    assert {"family_groups", "family_members", "documents"} <= set(tables)
    assert not OLD_TABLES & set(tables)
    for table in tables.values():
        assert not OLD_COLUMNS & {c.name for c in table.columns}, table.name


def test_every_household_key_is_tenant_id() -> None:
    keyed = []
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            if fk.column.table.name == "family_groups":
                assert fk.parent.name == "tenant_id", f"{table.name}.{fk.parent.name}"
                keyed.append(table.name)
    # Every household table, documents included (its own key since ADR 0019).
    assert {"family_members", "documents", "tasks", "calendar_events", "shopping_lists", "shopping_list_items",
            "expenses", "budgets", "memory_records", "notifications"} <= set(keyed)


def test_every_table_has_a_schema_and_migration_0018_moves_it() -> None:
    """ADR 0031: a new table must be filed in core, ai or personal."""
    import importlib.util
    from pathlib import Path

    from app.db.schemas import SCHEMA_OF, SCHEMAS, table_schema

    assert set(SCHEMA_OF) == set(Base.metadata.tables), set(SCHEMA_OF) ^ set(Base.metadata.tables)
    assert set(SCHEMA_OF.values()) == set(SCHEMAS)
    assert table_schema("documents", "postgresql") == "personal" and table_schema("documents", "sqlite") is None
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0018_schemas.py"
    spec = importlib.util.spec_from_file_location("m0018", path)
    m0018 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0018)
    moved = {t: schema for schema, tables in m0018.SCHEMA_OF.items() for t in tables}
    # Tables added after 0018 are created in their schema by their own migration.
    created_later = {"conversations": "0021_conversations.py", "memory_embeddings": "0022_memory_embeddings.py",
                     **{t: "0024_voice.py" for t in ("voice_consent_records", "voice_profiles", "voice_settings", "voice_keys")},
                     **{t: "0025_voice_recordings.py" for t in ("voice_recordings", "voice_quality_reports")},
                     "item_embeddings": "0026_item_embeddings_pgvector.py", "consumed_events": "0027_consumed_events.py",
                     "insights": "0029_insights.py",
                     **{t: "0030_voice_speakers.py" for t in ("voice_speakers", "voice_speaker_takes")},
                     **{t: "0031_delivery.py" for t in ("delivery_addresses", "deliveries", "calendar_connections")},
                     "alert_emails": "0036_email_alerts.py", "ai_spend": "0037_ai_spend.py"}
    assert moved == {t: s for t, s in SCHEMA_OF.items() if t not in created_later}
    for table, migration in created_later.items():
        source = (path.parent / migration).read_text(encoding="utf-8")
        assert f"schema=table_schema('{table}'" in source, migration
