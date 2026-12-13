"""Write the generated OpenAPI document to docs/openapi.json."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("CRM_EVENT_SIGNING_SECRET", "docs-signing-secret")

from app.config import Settings
from app.main import create_app


def main() -> int:
    settings = Settings(
        database_url="sqlite://",
        event_signing_secret="docs-signing-secret",
    )
    application = create_app(settings)
    spec = application.openapi()
    target = Path("docs") / "openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"openapi_written={target} paths={len(spec['paths'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
