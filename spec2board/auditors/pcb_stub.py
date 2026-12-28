"""PCB 审计器扩展占位（后续接入 6 层板面积、安装孔禁布区与 DRC 规则）。"""

from __future__ import annotations

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


class PcbAuditorStub(BaseAuditor):
    name = "pcb"
    description = "PCB 布局布线规则插件预留接口（面积占比、安装孔禁布区、阻焊/钢网检查）"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.eprj3 is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.eprj3 is not None
        pcb_rules = (ctx.spec.get("rules") or {}).get("pcb") or {}
        has_any_pcb = any(ctx.eprj3.pcb_has_content.values())

        ctx.metrics["pcb"] = {
            "layout_started": has_any_pcb,
            "target_outline_mm": pcb_rules.get("outline_mm"),
            "target_layers": pcb_rules.get("layers"),
            "max_courtyard_fill_pct": pcb_rules.get("max_courtyard_fill_pct"),
        }

        if not has_any_pcb:
            return [
                Finding(
                    rule_id="PCB_LAYOUT_PENDING",
                    auditor=self.name,
                    severity=Severity.INFO,
                    title="PCB 尚未进入布局阶段（PCB 审计插件已就绪待激活）",
                    detail=(
                        f"检测到工程中的 PCB 文件仍为空板模板；规划目标为 "
                        f"{pcb_rules.get('layers', '?')} 层 {pcb_rules.get('outline_mm', '?')} mm。"
                    ),
                    targets=ctx.eprj3.pcbs,
                    suggestion="在嘉立创 EDA 导入网表并开始布局后，可在此插件中启用外形/禁布区/DRC 校验。",
                )
            ]
        return []
