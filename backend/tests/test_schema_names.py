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
