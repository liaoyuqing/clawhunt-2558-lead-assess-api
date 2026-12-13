"""Verify that alembic upgrade head created every expected table."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

EXPECTED = {
    "crm_leads",
    "sai_assessment_tasks",
    "sai_assessment_versions",
    "sai_review_queue",
    "sai_writeback_log",
    "sai_auto_trigger_counters",
    "sai_event_inbox",
}


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "var/alembic_check.db")
    if not path.exists():
        print(f"database_missing={path}")
        return 1
    connection = sqlite3.connect(str(path))
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version' ORDER BY name"
    ).fetchall()
    found = {name for (name,) in rows}
    for name in sorted(found):
        columns = connection.execute(
            f"SELECT COUNT(*) FROM pragma_table_info('{name}')"
        ).fetchone()[0]
        print(f"table={name} columns={columns}")
    revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    print(f"alembic_revision={revision[0] if revision else 'none'}")
    connection.close()
    missing = EXPECTED - found
    extra = found - EXPECTED
    if missing or extra:
        print(f"schema_mismatch missing={sorted(missing)} extra={sorted(extra)}")
        return 1
    print(f"schema_ok tables={len(found)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
