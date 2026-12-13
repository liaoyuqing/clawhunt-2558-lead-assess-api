"""IAM stub: resolves the L1 reviewer directory.

Production replaces this with the S2-IAM directory API. The stub returns the
configured SAI_BD_SUPERVISOR_ID, or a stable per-org UUID derived from the
organisation id so automated tests remain deterministic.
"""
from __future__ import annotations

import uuid

from app.config import Settings

REVIEWER_NAMESPACE = uuid.UUID("5f0f6f9c-5b1e-4f5e-9d1a-2b7c3e4d5f60")


class IamStub:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def bd_supervisor_id(self, org_id: uuid.UUID) -> uuid.UUID:
        if self._settings.bd_supervisor_id is not None:
            return self._settings.bd_supervisor_id
        return uuid.uuid5(REVIEWER_NAMESPACE, f"{org_id}:bd-supervisor")
