"""审计报告格式化输出（人类可读 Markdown 与 AI Agent 可消费 JSON）。"""

from __future__ import annotations

import json

from .models import AuditReport, Severity


def format_json(report: AuditReport) -> str:
    """导出结构化 JSON 报告（含 next_actions，便于 AI Agent 驱动自动修复闭环）。"""
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def format_markdown(report: AuditReport) -> str:
    """导出人类可读的中文 Markdown 审计报告。"""
    status_badge = "PASS（通过）" if report.passed else "FAIL（存在阻断项）"
    lines: list[str] = [
        f"# Spec2Board-Loop 审计报告：{report.board_name} ({report.revision or 'N/A'})",
        "",
        f"- **结论**：`{status_badge}`",
        f"- **阻断错误 (Error)**：{report.error_count} | **风险提醒 (Warning)**：{report.warning_count} | **备注/特批 (Info)**：{report.info_count}",
        f"- **已执行审计模块**：{', '.join(report.executed_auditors) or '无'}",
        f"- **规格文件**：`{report.spec_path.name}`",
        "",
        "## 核心指标摘要",
        "",
    ]

    sl = report.metrics.get("spec_lint")
    if sl:
        lines.append(
            f"- **任务书与芯片红线自检**：电源轨 {sl['rails_declared']} 条，"
            f"命中卡片 {sl['chip_cards_matched']}/{sl['ics_total']} 颗，"
            f"有逐脚规则 {sl['chip_cards_with_pin_rules']} 颗，当前阻断 {sl['chip_cards_blocking']} 颗，"
            f"已核对物理引脚 {sl['chip_pins_checked']} 处（卡片策略：`{sl['card_policy']}`）"
        )

    nl = report.metrics.get("netlist")
    if nl:
        lines.append(
            f"- **网表**：{nl['components_total']} 元件 / {nl['nets_total']} 网络 / "
            f"{nl['endpoints_total']} 端点 / {nl['single_pin_nets']} 单端悬空网络"
        )

    bom = report.metrics.get("bom")
    if bom:
        lines.append(
            f"- **BOM 与贴片结构**：{bom['rows_total']} 行 / {bom['assembled_pcs']} 颗"
            f"（Basic {bom['basic_rows']} 行 {bom['basic_pcs']} 颗，"
            f"Extended {bom['extended_rows']} 行 {bom['extended_pcs']} 颗，"
            f"估算换料费约 ${bom['est_jlc_feeder_fee_usd']}）"
        )

    fw = report.metrics.get("firmware")
    if fw:
        max_s = fw.get("max_dma_streams")
        dma_text = f"{fw['allocated_dma_streams']}/{max_s}" if max_s else str(fw["allocated_dma_streams"])
        lines.append(
            f"- **固件交叉核对**：已核对 {fw['pin_cross_checks']} 路关键引脚映射，"
            f"静态 DMA 流占用 {dma_text}"
        )

    proj = report.metrics.get("project")
    if proj:
        lines.append(
            f"- **EDA 工程 (.eprj3)**：{proj['name']}，原理图页 {', '.join(proj['sheets'])}"
        )

    supply = report.metrics.get("supply_chain")
    if supply:
        lines.append(
            f"- **实时供应链 (LCSC)**：已报价 {supply['priced_rows']}/{supply['total_rows']} 行，"
            f"1+ 单板估算约 ${supply['est_unit_bom_usd_1x']}，0 库存件 {supply['out_of_stock_count']} 种"
        )

    lines.append("")
    lines.append("## 审计明细")
    lines.append("")

    if not report.findings:
        lines.append("所有规则均已通过，无异常发现。")
    else:
        order = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
        for item in sorted(report.findings, key=lambda f: (order[f.severity], f.auditor, f.rule_id)):
            tag = "WAIVED" if item.waived else item.severity.value.upper()
            lines.append(f"### [{tag}] `{item.rule_id}` — {item.title}")
            lines.append("")
            lines.append(f"- **模块**：`{item.auditor}`")
            if item.targets:
                lines.append(f"- **涉及对象**：`{', '.join(item.targets)}`")
            lines.append(f"- **详情**：{item.detail}")
            if item.suggestion:
                lines.append(f"- **建议动作**：{item.suggestion}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"
