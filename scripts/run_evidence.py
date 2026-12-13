"""Regenerate every docs/evidence artifact from real local runs."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"

BASE_ENV = os.environ.copy()
BASE_ENV["PYTHONIOENCODING"] = "utf-8"
BASE_ENV.setdefault("CRM_EVENT_SIGNING_SECRET", "test-signing-secret")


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
        f"$ {' '.join(args)}\n"
        f"exit_code={result.returncode}\n"
        f"recorded_at={datetime.now(tz=timezone.utc).isoformat()}\n\n"
    )
    target = EVIDENCE / log_name
    target.write_text(header + body, encoding="utf-8")
    print(f"{label}: exit={result.returncode} log={target.relative_to(ROOT)}")
    return result.returncode


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    var = ROOT / "var"
    var.mkdir(exist_ok=True)
    failures = 0

    pytest_log = EVIDENCE / "pytest.log"
    failures += run(
        "pytest",
        [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "--cov=app",
            "--cov-report=term-missing",
            "--cov-report=xml:docs/evidence/coverage.xml",
            "--junitxml=docs/evidence/pytest-junit.xml",
        ],
        pytest_log.name,
    )

    alembic_db = var / "alembic_check.db"
    if alembic_db.exists():
        alembic_db.unlink()
    failures += run(
        "alembic",
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        "alembic.log",
        {"SAI_DATABASE_URL": "sqlite:///./var/alembic_check.db"},
    )
    failures += run(
        "schema",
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
    print(f"EVIDENCE_FAILURES={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
