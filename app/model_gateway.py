"""Model gateway stub (S5-GW replacement point).

The stub returns structured dimension levels plus evidence derived from CRM
lead fields and the accepted company enrichment. It is deterministic so the
integration tests can assert exact scores. In production the S5 gateway is
called through app.gateway.HttpModelGateway with the same GatewayResult shape.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.models import CrmLead

RULES_VERSION = "sai-lead-assess-rules/v1"

FOCUS_INDUSTRIES = ("智能制造", "生物医药", "新能源", "数字服务", "新材料")
ADJACENT_INDUSTRIES = (
    "物流与供应链",
    "节能环保",
    "工业设计",
    "企业服务",
    "产业园区运营",
)
EXECUTIVE_TITLES = ("创始人", "董事长", "首席执行官", "总裁", "总经理", "合伙人", "CEO")
SENIOR_TITLES = ("副总裁", "副总经理", "首席技术官", "首席运营官", "CTO", "COO", "总监")
MANAGER_TITLES = ("部门经理", "经理", "主管", "主任")
LEVEL_ORDER = ("A", "B", "C", "D")


@dataclass(frozen=True)
class DimensionAssessment:
    level: str
    evidence: tuple[dict, ...]


@dataclass(frozen=True)
class GatewayResult:
    provider: str
    model: str
    rules_version: str
    dimensions: dict[str, DimensionAssessment]


def _ev(kind: str, ref: str, value: object | None = None, note: str | None = None) -> dict:
    item: dict = {"kind": kind, "ref": ref}
    if value is not None:
        item["value"] = str(value)
    if note is not None:
        item["note"] = note
    return item


def _shift(level: str, steps: int) -> str:
    index = LEVEL_ORDER.index(level) + steps
    return LEVEL_ORDER[min(max(index, 0), len(LEVEL_ORDER) - 1)]


class ModelGatewayStub:
    """Deterministic stand-in for the S5 model gateway."""

    provider = "s5-gw-stub"
    model = "sai-lead-assess-v1"

    def assess(self, lead: CrmLead, enrichment: dict | None = None) -> GatewayResult:
        data = enrichment or {}
        dimensions = {
            "industry_fit": self._industry(lead),
            "scale_fit": self._scale(lead),
            "intent_signal": self._intent(lead, data),
            "decision_access": self._decision(lead),
            "risk_control": self._risk(data),
        }
        return GatewayResult(
            provider=self.provider,
            model=self.model,
            rules_version=RULES_VERSION,
            dimensions=dimensions,
        )

    def _industry(self, lead: CrmLead) -> DimensionAssessment:
        industry = (lead.industry or "").strip()
        if not industry or industry in ("未知", "未填写"):
            level = "D"
            note = "线索未填写行业，按最低档处理"
        elif industry in FOCUS_INDUSTRIES:
            level = "A"
            note = "命中重点产业清单"
        elif industry in ADJACENT_INDUSTRIES:
            level = "B"
            note = "属相邻产业，可承接但非重点"
        else:
            level = "C"
            note = "不在重点与相邻产业清单内"
        evidence = (
            _ev("crm_field", "crm.lead.industry", industry or None, note),
            _ev(
                "policy",
                "scorecard.industry_map/v1",
                None,
                "重点产业：" + "、".join(FOCUS_INDUSTRIES),
            ),
        )
        return DimensionAssessment(level=level, evidence=evidence)

    def _scale(self, lead: CrmLead) -> DimensionAssessment:
        employees = int(lead.employee_count or 0)
        revenue = int(lead.annual_revenue_cents or 0)
        if employees >= 300:
            base = "A"
        elif employees >= 100:
            base = "B"
        elif employees >= 30:
            base = "C"
        else:
            base = "D"
        level = base
        notes: list[str] = []
        if revenue >= 3_000_000_000:
            level = _shift(base, -1)
            notes.append("年营收达到重点体量，上浮一档")
        elif 0 < revenue < 5_000_000:
            level = _shift(base, 1)
            notes.append("年营收低于小微门槛，下调一档")
        note = "；".join(notes) if notes else "仅按人数定档"
        evidence = (
            _ev("crm_field", "crm.lead.employee_count", employees, "人数分档：300 及以上 A，100 至 299 B，30 至 99 C"),
            _ev("crm_field", "crm.lead.annual_revenue_cents", revenue, note),
        )
        return DimensionAssessment(level=level, evidence=evidence)

    def _intent(self, lead: CrmLead, enrichment: dict) -> DimensionAssessment:
        raw = (lead.intent_level or "unknown").strip().lower()
        mapping = {"high": "A", "medium": "B", "low": "C", "unknown": "D"}
        base = mapping.get(raw, "D")
        visits = int(enrichment.get("site_visits") or 0)
        level = base
        note = "按 CRM 意向等级定档"
        if visits >= 3:
            level = _shift(base, -1)
            note = "到访 3 次以上，上浮一档"
        evidence = (
            _ev("crm_field", "crm.lead.intent_level", raw, note),
        )
        if visits:
            evidence += (
                _ev("enrichment", "crm.enrichment.site_visits", visits, "近 90 天到访次数"),
            )
        return DimensionAssessment(level=level, evidence=evidence)

    def _decision(self, lead: CrmLead) -> DimensionAssessment:
        title = (lead.contact_title or "").strip()
        if not title:
            level = "D"
            note = "未登记对接人职务"
        elif any(token in title for token in SENIOR_TITLES):
            level = "B"
            note = "副总级对接人，可触达决策层"
        elif any(token in title for token in EXECUTIVE_TITLES):
            level = "A"
            note = "创始人级对接人，可直接决策"
        elif any(token in title for token in MANAGER_TITLES):
            level = "C"
            note = "经理级对接人，需向上引荐"
        else:
            level = "D"
            note = "职务不在决策链清单内"
        evidence = (_ev("crm_field", "crm.lead.contact_title", title or None, note),)
        return DimensionAssessment(level=level, evidence=evidence)

    def _risk(self, enrichment: dict) -> DimensionAssessment:
        if not enrichment:
            level = "C"
            note = "尚未收到企业信息补全，风险维度按保守档处理"
            flags: list[str] = []
        else:
            flags = [str(item) for item in (enrichment.get("risk_flags") or [])]
            if "经营异常" in flags:
                level = "D"
                note = "命中经营异常标记"
            elif "涉诉记录" in flags:
                level = "C"
                note = "命中涉诉记录标记"
            elif flags:
                level = "B"
                note = "存在轻微风险标记，需人工确认"
            else:
                level = "A"
                note = "企业信息补全结果无风险标记"
        evidence = (
            _ev(
                "enrichment",
                "crm.enrichment.risk_flags",
                "、".join(flags) if flags else "无",
                note,
            ),
        )
        return DimensionAssessment(level=level, evidence=evidence)
