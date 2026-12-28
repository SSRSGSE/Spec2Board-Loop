"""电路连通性与电气红线审计器。"""

from __future__ import annotations

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


class ConnectivityAuditor(BaseAuditor):
    name = "connectivity"
    description = "检查网表完整性、单端悬空网络、必连/禁连引脚和关键器件在位情况"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.netlist is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.netlist is not None
        nl = ctx.netlist
        rules = ctx.spec.get("rules") or {}
        conn_rules = rules.get("connectivity") or {}
        findings = [
            Finding(f"CONN_PARSE_{issue.code}", self.name, Severity.ERROR,
                    f"网表第 {issue.line} 行解析错误", issue.detail, issue.targets,
                    "核对网表来源，修正冲突并重新导出后再审计。")
            for issue in nl.parse_errors
        ]

        # 1. 基础网表健康度：未编号位号、单端悬空网络、未知器件引脚
        bad_refs = [ref for ref in sorted(nl.components) if not ref or "?" in ref]
        if bad_refs:
            findings.append(
                Finding(
                    rule_id="CONN_INVALID_DESIGNATOR",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title="存在未完成编号的元器件位号",
                    detail=f"发现包含 '?' 或空白的位号: {', '.join(bad_refs)}",
                    targets=bad_refs,
                    suggestion="在嘉立创 EDA 中重新执行原理图自动编号，再重新导出网表。",
                )
            )

        allowed_single = set(conn_rules.get("allow_single_pin_nets") or [])
        single_nets = [
            net for net, pins in sorted(nl.nets.items())
            if len(pins) < 2 and net not in allowed_single
        ]
        for net in single_nets:
            findings.append(
                Finding(
                    rule_id="CONN_SINGLE_PIN_NET",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"发现单端悬空网络 {net}",
                    detail=f"网络 {net} 仅连接到 {nl.nets[net]}，可能存在漏连线或网络标签拼写不一致。",
                    targets=[net, *nl.nets[net]],
                    suggestion=f"检查原理图中网络标签 '{net}' 的拼写与跨页连接，或确认该引脚是否应设为 NC。",
                )
            )

        orphan_pins = [
            pin for pin in sorted(nl.pin_to_net)
            if pin.split("-", 1)[0] not in nl.components
        ]
        if orphan_pins:
            findings.append(
                Finding(
                    rule_id="CONN_UNKNOWN_COMPONENT",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title="网表网络引用了不存在的元器件",
                    detail=f"以下引脚找不到对应的器件定义: {', '.join(orphan_pins[:10])}",
                    targets=orphan_pins[:10],
                    suggestion="重新导出原理图网表并检查损坏的器件符号。",
                )
            )

        # 2. 强制在位器件 & 禁止回流的已删除旧器件
        for ref in conn_rules.get("required_components") or []:
            if ref not in nl.components:
                findings.append(
                    Finding(
                        rule_id="CONN_REQUIRED_COMPONENT",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"缺少规格要求的核心器件 {ref}",
                        detail=f"规格要求必须存在器件 {ref}，但当前网表中未找到。",
                        targets=[ref],
                        suggestion=f"确认原理图中是否误删了 {ref} 或修改了位号。",
                    )
                )

        for ref in conn_rules.get("forbidden_components") or []:
            if ref in nl.components:
                findings.append(
                    Finding(
                        rule_id="CONN_FORBIDDEN_COMPONENT",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"已废弃器件 {ref} 重新出现在网表中",
                        detail=f"规格明确禁止包含 {ref}，但当前网表中存在该器件。",
                        targets=[ref],
                        suggestion=f"按 ECO 变更单从原理图中删除 {ref}。",
                    )
                )

        # 3. 必连引脚规则：例如 U1-6 必须接 +3V3，J1-1..5 必须接 SWD 线序
        for rule in conn_rules.get("required_pin_nets") or []:
            pin = rule["pin"]
            expected_net = rule["net"]
            reason = rule.get("reason", "")
            actual_net = nl.pin_to_net.get(pin)
            if actual_net != expected_net:
                findings.append(
                    Finding(
                        rule_id="CONN_REQUIRED_PIN_NET",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"引脚 {pin} 连接网络不符合规格",
                        detail=(
                            f"期望 {pin} -> {expected_net}，实际为 {actual_net or '未连接(NC)'}"
                            + (f"（原因：{reason}）" if reason else "")
                        ),
                        targets=[pin, expected_net],
                        suggestion=f"在原理图中将 {pin} 改接到网络 {expected_net}。",
                    )
                )

        # 4. 电气安全红线（禁止连接）：例如 U1-6 绝不能接 VBAT_RAW，PE9 绝不能接 5V
        for rule in conn_rules.get("forbidden_pin_nets") or []:
            pin = rule["pin"]
            forbidden_nets = set(rule.get("nets") or [])
            reason = rule.get("reason", "")
            actual_net = nl.pin_to_net.get(pin)
            if actual_net in forbidden_nets:
                findings.append(
                    Finding(
                        rule_id="CONN_FORBIDDEN_PIN_NET",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"触发电气安全红线：{pin} 误接到 {actual_net}",
                        detail=(
                            f"规格严禁 {pin} 连接到 {', '.join(sorted(forbidden_nets))}，"
                            f"当前实际接到了 {actual_net}"
                            + (f"（风险：{reason}）" if reason else "")
                        ),
                        targets=[pin, actual_net],
                        suggestion=f"立即断开 {pin} 与 {actual_net} 的连接，改接安全电源/信号域。",
                    )
                )

        # 5. 预期悬空（NC）引脚核对：例如 Plan B1 释放出来的 PD12~15 / PA8
        for rule in conn_rules.get("expected_nc_pins") or []:
            pin = rule["pin"]
            reason = rule.get("reason", "")
            actual_net = nl.pin_to_net.get(pin)
            if actual_net is not None:
                findings.append(
                    Finding(
                        rule_id="CONN_EXPECTED_NC_PIN",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"预期释放的引脚 {pin} 仍连接到 {actual_net}",
                        detail=(
                            f"规格要求 {pin} 保持悬空(NC)，但当前仍连在网络 {actual_net}"
                            + (f"（说明：{reason}）" if reason else "")
                        ),
                        targets=[pin, actual_net],
                        suggestion=f"移除 {pin} 上残留的网络标签或导线。",
                    )
                )

        # 6. 所有元器件均应允许转为 PCB
        non_pcb = [ref for ref, comp in sorted(nl.components.items()) if not comp.convert_to_pcb]
        if non_pcb:
            findings.append(
                Finding(
                    rule_id="CONN_CONVERT_TO_PCB_FALSE",
                    auditor=self.name,
                    severity=Severity.WARNING,
                    title="存在未勾选 Convert to PCB 的元器件",
                    detail=f"以下位号在导入 PCB 时会被忽略: {', '.join(non_pcb)}",
                    targets=non_pcb,
                    suggestion="核对这些元件是否确实只需要出现在原理图而不进入 PCB。",
                )
            )

        ctx.metrics["netlist"] = {
            "components_total": len(nl.components),
            "nets_total": len(nl.nets),
            "endpoints_total": len(nl.pin_to_net),
            "single_pin_nets": len(single_nets),
        }
        return findings
