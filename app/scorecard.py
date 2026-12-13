"""Scorecard SAI-LEAD-V1: dimension weights, level points and grade bands."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Mapping

SCORECARD_VERSION = "SAI-LEAD-V1"

LEVEL_POINTS: dict[str, int] = {"A": 100, "B": 80, "C": 60, "D": 30}
LEVEL_LABELS: dict[str, str] = {"A": "强", "B": "较强", "C": "一般", "D": "弱"}


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    weight: int
    description: str
    level_rule: str


@dataclass(frozen=True)
class Band:
    grade: str
    min_score: int
    label: str


DIMENSIONS: tuple[Dimension, ...] = (
    Dimension(
        "industry_fit",
        "产业契合度",
        25,
        "线索所处行业与会员空间重点产业的契合程度",
        "重点产业 A；相邻产业 B；其他已知行业 C；行业缺失 D",
    ),
    Dimension(
        "scale_fit",
        "规模匹配度",
        20,
        "按企业人数与年营收判断是否达到会员企业体量",
        "人数 300 及以上 A；100 至 299 B；30 至 99 C；30 以下 D；年营收达标上下浮动一档",
    ),
    Dimension(
        "intent_signal",
        "意向强度",
        25,
        "线索在 CRM 中体现的意向等级与到访信号",
        "高意向 A；中 B；低 C；未知 D；到访 3 次以上上浮一档",
    ),
    Dimension(
        "decision_access",
        "决策可达性",
        15,
        "对接人在企业中的决策层级",
        "创始人级 A；副总级 B；经理级 C；未知或基层 D",
    ),
    Dimension(
        "risk_control",
        "风险控制",
        15,
        "企业信息补全中的经营与舆情风险",
        "无风险标记 A；轻微标记 B；涉诉 C；经营异常 D；未补全按 C 处理",
    ),
)

DIMENSION_BY_KEY: dict[str, Dimension] = {item.key: item for item in DIMENSIONS}

BANDS: tuple[Band, ...] = (
    Band("S", 85, "优先跟进"),
    Band("A", 70, "重点培育"),
    Band("B", 55, "常规跟进"),
    Band("C", 0, "观察名单"),
)

assert sum(item.weight for item in DIMENSIONS) == 100, "维度权重合计必须为 100"


def band_for(score: int) -> Band:
    """Return the grade band for a program score in 0..100."""
    if score < 0 or score > 100:
        raise ValueError(f"score 越界: {score}")
    for band in BANDS:
        if score >= band.min_score:
            return band
    raise ValueError(f"没有匹配的分档: {score}")


def score_for(levels: Mapping[str, str]) -> int:
    """Weighted program score from dimension levels; integer 0..100."""
    total = 0
    weight_sum = 0
    for dimension in DIMENSIONS:
        if dimension.key not in levels:
            raise ValueError(f"缺少维度等级: {dimension.key}")
        level = levels[dimension.key]
        if level not in LEVEL_POINTS:
            raise ValueError(f"维度 {dimension.key} 的等级非法: {level}")
        total += dimension.weight * LEVEL_POINTS[level]
        weight_sum += dimension.weight
    raw = Decimal(total) / Decimal(weight_sum)
    return int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def scorecard_payload() -> dict:
    return {
        "version": SCORECARD_VERSION,
        "dimensions": [
            {
                "key": item.key,
                "label": item.label,
                "weight": item.weight,
                "description": item.description,
                "level_rule": item.level_rule,
            }
            for item in DIMENSIONS
        ],
        "bands": [
            {"grade": band.grade, "min_score": band.min_score, "label": band.label}
            for band in BANDS
        ],
        "level_points": [
            {"level": level, "points": points, "label": LEVEL_LABELS[level]}
            for level, points in LEVEL_POINTS.items()
        ],
        "reviewer_policy": (
            "AI 初判完成后进入 L1 复核队列：线索已分配时为线索负责人，"
            "未分配时为招商主管；业务员可在复核时修改维度等级并填写原因。"
        ),
    }
