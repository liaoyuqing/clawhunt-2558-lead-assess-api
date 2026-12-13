"""Scorecard arithmetic and band boundaries."""
from __future__ import annotations

import pytest

from app.scorecard import (
    BANDS,
    DIMENSIONS,
    LEVEL_POINTS,
    SCORECARD_VERSION,
    band_for,
    score_for,
    scorecard_payload,
)


def test_version_and_weights():
    assert SCORECARD_VERSION == "SAI-LEAD-V1"
    assert [item.key for item in DIMENSIONS] == [
        "industry_fit",
        "scale_fit",
        "intent_signal",
        "decision_access",
        "risk_control",
    ]
    assert sum(item.weight for item in DIMENSIONS) == 100
    assert LEVEL_POINTS == {"A": 100, "B": 80, "C": 60, "D": 30}


def test_bands_are_ordered_and_cover_zero():
    assert [band.grade for band in BANDS] == ["S", "A", "B", "C"]
    assert band_for(100).grade == "S"
    assert band_for(85).grade == "S"
    assert band_for(84).grade == "A"
    assert band_for(70).grade == "A"
    assert band_for(69).grade == "B"
    assert band_for(55).grade == "B"
    assert band_for(54).grade == "C"
    assert band_for(0).grade == "C"
    with pytest.raises(ValueError):
        band_for(101)


def test_extreme_scores():
    assert score_for({item.key: "A" for item in DIMENSIONS}) == 100
    assert score_for({item.key: "D" for item in DIMENSIONS}) == 30


def test_round_half_up():
    levels = {
        "industry_fit": "A",
        "scale_fit": "A",
        "intent_signal": "A",
        "decision_access": "D",
        "risk_control": "A",
    }
    # 8950 / 100 = 89.5 must round to 90, not 89.
    assert score_for(levels) == 90


def test_missing_or_invalid_level_rejected():
    with pytest.raises(ValueError):
        score_for({"industry_fit": "A"})
    levels = {item.key: "A" for item in DIMENSIONS}
    levels["risk_control"] = "E"
    with pytest.raises(ValueError):
        score_for(levels)


def test_scorecard_payload_is_complete():
    payload = scorecard_payload()
    assert payload["version"] == SCORECARD_VERSION
    assert len(payload["dimensions"]) == 5
    assert len(payload["bands"]) == 4
    assert len(payload["level_points"]) == 4
    assert "线索负责人" in payload["reviewer_policy"]
