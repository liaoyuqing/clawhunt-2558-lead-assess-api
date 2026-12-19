"""Regenerate every docs/evidence artifact from real local runs."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"

# SQLite evidence is always produced. When SAI_PG_DATABASE_URL is set, the
# PostgreSQL 16 evidence (version probe, migration round-trip and the full
# pytest suite) is produced as well. The URL is only read from the environment
# and is never written to a log.
PG_URL = os.getenv("SAI_PG_DATABASE_URL", "").strip()

BASE_ENV = os.environ.copy()
BASE_ENV["PYTHONIOENCODING"] = "utf-8"
BASE_ENV.setdefault("CRM_EVENT_SIGNING_SECRET", "test-signing-secret")
# The SQLite evidence runs must never inherit a PostgreSQL URL.
BASE_ENV.pop("SAI_DATABASE_URL", None)


def _display(args: list[str]) -> str:
    rendered = " ".join(args)
    rendered = rendered.replace(sys.executable, "python")
    rendered = rendered.replace(str(ROOT), "<repo>")
    return rendered


def _sanitize(text: str) -> str:
    """Keep evidence machine-independent: no local paths or interpreter location."""
    text = text.replace(sys.executable, "python")
    text = text.replace(str(ROOT / "app"), "app")
    text = text.replace(sys.prefix, "<python>")
    text = text.replace(str(ROOT), "<repo>")
    return text


def _sanitize_xml(path: Path) -> None:
    if not path.exists():
        return
    body = path.read_text(encoding="utf-8")
    body = body.replace(str(ROOT / "app"), "app").replace(str(ROOT), "<repo>")
    body = re.sub(r' hostname="[^"]*"', "", body)
    path.write_text(body, encoding="utf-8")


def run(label: str, args: list[str], log_name: str, extra_env: dict | None = None) -> int:
    env = dict(BASE_ENV)
    env.update(extra_env or {})
    result = subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    body = result.stdout
    if result.stderr:
        body = body + ("\n" if body and not body.endswith("\n") else "") + result.stderr
    header = (
        f"$ {_display(args)}\n"
        f"exit_code={result.returncode}\n"
        f"recorded_at={datetime.now(tz=timezone.utc).isoformat()}\n\n"
    )
    target = EVIDENCE / log_name
    target.write_text(_sanitize(header + body), encoding="utf-8")
    print(f"{label}: exit={result.returncode} log={target.relative_to(ROOT)}")
    return result.returncode


def _pytest_args(cov_xml: str, junit_xml: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "pytest",
        "tests",
        "--cov=app",
        "--cov-report=term-missing",
        f"--cov-report=xml:{cov_xml}",
        f"--junitxml={junit_xml}",
    ]


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    var = ROOT / "var"
    var.mkdir(exist_ok=True)
    failures = 0

    # ------------------------------------------------------------ SQLite default
    failures += run(
        "pytest-sqlite",
        _pytest_args("docs/evidence/coverage.xml", "docs/evidence/pytest-junit.xml"),
        "pytest.log",
    )
    _sanitize_xml(EVIDENCE / "coverage.xml")
    _sanitize_xml(EVIDENCE / "pytest-junit.xml")

    alembic_db = var / "alembic_check.db"
    if alembic_db.exists():
        alembic_db.unlink()
    failures += run(
        "alembic-sqlite",
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        "alembic.log",
        {"SAI_DATABASE_URL": "sqlite:///./var/alembic_check.db"},
    )
    failures += run(
        "schema-sqlite",
        [sys.executable, "scripts/verify_schema.py", str(alembic_db)],
        "schema.txt",
    )
    failures += run(
        "demo",
        [sys.executable, "scripts/demo_flow.py"],
        "demo-flow.log",
    )
    failures += run(
        "openapi",
        [sys.executable, "scripts/export_openapi.py"],
        "openapi-export.log",
    )

    # ------------------------------------------------------- PostgreSQL 16 optional
    if PG_URL:
        pg_env = {"SAI_DATABASE_URL": PG_URL}
        # Start from an empty schema on the dedicated PG16 database so the
        # upgrade log below records the real base -> 0001_initial -> head path.
        failures += run(
            "pg16-downgrade-base",
            [sys.executable, "-m", "alembic", "downgrade", "base"],
            "pg16-downgrade-base.log",
            pg_env,
        )
        failures += run(
            "pg16-probe-initial",
            [sys.executable, "scripts/pg_probe.py"],
            "pg16-version.log",
            pg_env,
        )
        failures += run(
            "pg16-alembic",
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            "pg16-alembic.log",
            pg_env,
        )
        failures += run(
            "pg16-downgrade",
            [sys.executable, "-m", "alembic", "downgrade", "0001_initial"],
            "pg16-downgrade.log",
            pg_env,
        )
        failures += run(
            "pg16-reupgrade",
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            "pg16-reupgrade.log",
            pg_env,
        )
        failures += run(
            "pg16-probe",
            [sys.executable, "scripts/pg_probe.py"],
            "pg16-schema.log",
            pg_env,
        )
        failures += run(
            "pg16-pytest",
            _pytest_args(
                "docs/evidence/pg16-coverage.xml",
                "docs/evidence/pg16-pytest-junit.xml",
            ),
            "pg16-pytest.log",
            pg_env,
        )
        _sanitize_xml(EVIDENCE / "pg16-coverage.xml")
        _sanitize_xml(EVIDENCE / "pg16-pytest-junit.xml")
    else:
        print("pg16: skipped (SAI_PG_DATABASE_URL not set)")

    print(f"EVIDENCE_FAILURES={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
