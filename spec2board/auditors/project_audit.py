"""嘉立创 EDA .eprj3 工程完整性与审批例外（Waivers）审计器。"""

from __future__ import annotations

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


class ProjectAuditor(BaseAuditor):
    name = "project"
    description = "检查 .eprj3 纯文本工程图页完整性，并记录已审批的 DRC/封装例外"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.eprj3 is not None or bool(ctx.spec.get("waivers"))

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        proj_rules = (ctx.spec.get("rules") or {}).get("project") or {}

        if ctx.eprj3 is not None:
            proj = ctx.eprj3
            expected_sheets = proj_rules.get("expected_sheets") or []
            if expected_sheets and proj.sheets != expected_sheets:
                findings.append(
                    Finding(
                        rule_id="PROJ_SHEET_LIST_MISMATCH",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=".eprj3 工程原理图页列表与规格不一致",
                        detail=f"期望图页 {expected_sheets}，实际为 {proj.sheets}。",
                        targets=proj.sheets,
                        suggestion="检查工程中是否缺少或重命名了原理图页。",
                    )
                )

            if proj.missing_sheet_files:
                findings.append(
                    Finding(
                        rule_id="PROJ_MISSING_SHEET_FILE",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=".eprj3 索引声明的图页源码文件缺失",
                        detail=f"磁盘上找不到以下文件: {', '.join(proj.missing_sheet_files)}",
                        targets=proj.missing_sheet_files,
                        suggestion="重新从嘉立创 EDA 同步完整的 .eprj3 工程目录。",
                    )
                )

            ctx.metrics["project"] = {
                "name": proj.name,
                "format": proj.format_type,
                "sheets": proj.sheets,
                "pcbs": proj.pcbs,
                "pcb_has_content": proj.pcb_has_content,
            }

        # 记录人工已审核通过的例外，防止 AI 闭环“过度热心”把特批项改坏
        for waiver in ctx.spec.get("waivers") or []:
            findings.append(
                Finding(
                    rule_id=waiver.get("id", "APPROVED_WAIVER"),
                    auditor=self.name,
                    severity=Severity.INFO,
                    title=f"已登记特批例外：{waiver.get('title', waiver.get('id', ''))}",
                    detail=waiver.get("reason", ""),
                    targets=list(waiver.get("targets") or []),
                    suggestion=waiver.get("guardrail", "保持现状，请勿自动回退。"),
                    waived=True,
                )
            )

        return findings
