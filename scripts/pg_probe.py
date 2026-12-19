"""Read-only report of the PostgreSQL server, Alembic revision and key schema facts."""
from __future__ import annotations

import os

from sqlalchemy import create_engine, text

TABLES = (
    "crm_leads",
    "sai_assessment_tasks",
    "sai_assessment_versions",
    "sai_review_queue",
    "sai_writeback_log",
    "sai_auto_trigger_counters",
    "sai_event_inbox",
)


def main() -> int:
    url = os.getenv("SAI_DATABASE_URL", "").strip()
    if not url:
        print("SAI_DATABASE_URL is not set")
        return 1
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            database = connection.execute(text("SELECT current_database()")).scalar_one()
            server_version = connection.execute(text("SELECT version()")).scalar_one()
            print(f"database={database}")
            print(f"server_version={server_version}")
            try:
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one_or_none()
            except Exception:
                revision = None
            print(f"alembic_revision={revision or 'none'}")
            names_sql = ", ".join(f"'{name}'" for name in TABLES)
            rows = connection.execute(
                text(
                    "SELECT table_name, COUNT(*) FROM information_schema.columns "
                    "WHERE table_schema = 'public' "
                    f"AND table_name IN ({names_sql}) "
                    "GROUP BY table_name ORDER BY table_name"
                )
            ).all()
            for name, count in rows:
                print(f"table={name} columns={count}")
            column = connection.execute(
                text(
                    "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
                    "WHERE table_name = 'sai_assessment_tasks' AND column_name = 'task_type'"
                )
            ).one_or_none()
            if column is not None:
                data_type, nullable, default = column
                print(f"task_type: type={data_type} nullable={nullable} default={default}")
            constraints = connection.execute(
                text(
                    "SELECT c.conname, c.conrelid::regclass::text FROM pg_constraint c "
                    "JOIN pg_class r ON r.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = r.relnamespace "
                    "WHERE n.nspname = 'public' AND c.contype = 'u' ORDER BY c.conname"
                )
            ).all()
            for name, table_name in constraints:
                print(f"unique_constraint={name} table={table_name}")
            indexdefs = connection.execute(
                text(
                    "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
                    "AND indexname LIKE 'ix\\_%' ESCAPE '\\' ORDER BY indexname"
                )
            ).scalars().all()
            for indexdef in indexdefs:
                print(f"index={indexdef}")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
