"""软硬件交叉审计器：核对 Betaflight config.h 与原理图网表、DMA 静态分配。"""

from __future__ import annotations

from collections import defaultdict

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


class FirmwareAuditor(BaseAuditor):
    name = "firmware"
    description = "交叉核对固件宏定义、MCU 引脚与原理图网络映射，以及静态 DMA 流冲突"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.firmware is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.firmware is not None
        fw = ctx.firmware
        fw_rules = (ctx.spec.get("rules") or {}).get("firmware") or {}
        findings: list[Finding] = []

        # 1. 必填宏定义与取值核对
        for item in fw_rules.get("required_defines") or []:
            macro = item["name"]
            expected = item.get("value")
            if macro not in fw.defines:
                findings.append(
                    Finding(
                        rule_id="FW_MISSING_DEFINE",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"固件配置缺少必需宏 {macro}",
                        detail=item.get("reason", f"规格要求 config.h 中定义 {macro}。"),
                        targets=[macro],
                        suggestion=f"在 {fw.source.name} 中补充 #define {macro} {expected or ''}".strip(),
                    )
                )
            elif expected is not None and fw.defines[macro] != str(expected):
                findings.append(
                    Finding(
                        rule_id="FW_DEFINE_MISMATCH",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"固件宏 {macro} 取值与硬件规格不一致",
                        detail=f"期望 '{expected}'，实际为 '{fw.defines[macro]}'。",
                        targets=[macro],
                        suggestion=f"将 {fw.source.name} 中的 {macro} 修改为 {expected}。",
                    )
                )

        # 2. 固件引脚宏 <-> 原理图网表双向对账
        checked_pins = 0
        for item in fw_rules.get("pin_cross_checks") or []:
            macro = item["macro"]
            expected_gpio = item["gpio"]
            mcu_pin = item["mcu_pin"]
            expected_net = item["net"]
            actual_gpio = fw.defines.get(macro)
            checked_pins += 1

            if actual_gpio != expected_gpio:
                findings.append(
                    Finding(
                        rule_id="FW_GPIO_MISMATCH",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"固件宏 {macro} 指向的 GPIO 与规格不符",
                        detail=f"期望 {expected_gpio}（对应 {mcu_pin} -> {expected_net}），固件中写的是 {actual_gpio or '未定义'}。",
                        targets=[macro, mcu_pin],
                        suggestion=f"将 {fw.source.name} 的 {macro} 改为 {expected_gpio}。",
                    )
                )

            if ctx.netlist is not None:
                actual_net = ctx.netlist.pin_to_net.get(mcu_pin)
                if actual_net != expected_net:
                    findings.append(
                        Finding(
                            rule_id="FW_HW_NET_MISMATCH",
                            auditor=self.name,
                            severity=Severity.ERROR,
                            title=f"软硬件引脚对账失败：{macro}({expected_gpio}/{mcu_pin})",
                            detail=f"固件配置对应网络应为 {expected_net}，但硬件网表 {mcu_pin} 实际连接在 {actual_net or 'NC'}。",
                            targets=[macro, mcu_pin, expected_net],
                            suggestion="检查原理图连线或固件 config.h，确保两边引脚完全一致。",
                        )
                    )

        # 3. 静态 DMA 流冲突与预算核查（DMAMUX1）
        stream_owners: dict[int, list[str]] = defaultdict(list)
        for name, opt in fw.dma_options.items():
            if opt >= 0:
                stream_owners[opt].append(name)
        for idx, gpio, _occ, dma_opt in fw.timer_pin_map:
            if dma_opt >= 0:
                stream_owners[dma_opt].append(f"TIMER_PIN_MAP[{idx}:{gpio}]")

        for stream_id, owners in sorted(stream_owners.items()):
            if len(owners) > 1:
                findings.append(
                    Finding(
                        rule_id="FW_DMA_CONFLICT",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"静态 DMA 通道 {stream_id} 发生冲突",
                        detail=f"以下外设同时申请了 DMA option {stream_id}: {', '.join(owners)}",
                        targets=owners,
                        suggestion="重新分配 *_DMA_OPT 或 TIMER_PIN_MAP 的 DMA 编号，避免共享同一通道。",
                    )
                )

        max_streams = fw_rules.get("max_dma_streams")
        if isinstance(max_streams, int) and len(stream_owners) > max_streams:
            findings.append(
                Finding(
                    rule_id="FW_DMA_BUDGET_EXCEEDED",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"静态 DMA 流总数超限：{len(stream_owners)} > {max_streams}",
                    detail="分配的 DMA 流数量超过目标 MCU 的可用 DMA 流预算。",
                    targets=sorted(fw.dma_options),
                    suggestion="释放非关键外设 DMA（例如 UART DMA），优先保障 SPI/ADC/电机 DShot。",
                )
            )

        ctx.metrics["firmware"] = {
            "defines_count": len(fw.defines),
            "pin_cross_checks": checked_pins,
            "timer_pin_map_entries": len(fw.timer_pin_map),
            "allocated_dma_streams": len(stream_owners),
            "max_dma_streams": max_streams,
        }
        return findings
