"""软硬件交叉审计器：核对 Betaflight config.h 与原理图网表、DMA 静态分配。"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from ..models import AuditContext, Finding, FirmwareConfigData, Severity
from .base import BaseAuditor

# 规范 STM32 GPIO 形态：P + 端口 A-K + 十进制 0-15，无前导零（PE3 合法；PE03/PE16/PE999 非法）。
GPIO_PATTERN = re.compile(r"P[A-K](?:[0-9]|1[0-5])")


def pin_alias_groups(checks: object) -> dict[tuple[str, str, str], set[str]]:
    """返回显式声明 allow_alias 的完全相同映射组：key=(gpio, mcu_pin, net) -> 宏名集合。"""
    if not isinstance(checks, list):
        return {}
    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for item in checks:
        if not isinstance(item, dict):
            continue
        if not all(isinstance(item.get(key), str) and item[key].strip() for key in ("macro", "gpio", "mcu_pin", "net")):
            continue
        grouped[(item["gpio"], item["mcu_pin"].strip(), item["net"].strip())].append(item)
    return {
        key: {item["macro"] for item in items}
        for key, items in grouped.items()
        if len(items) > 1 and any(item.get("allow_alias") is True for item in items)
    }


@dataclass
class DmaLayout:
    maximum: int
    reserved: set[int]
    owners: dict[int, list[str]]
    invalid: list[tuple[str, int]]
    rule_errors: dict[str, str]

    def free_streams(self):
        if self.rule_errors or self.invalid:
            return iter(())
        return (i for i in range(self.maximum) if i not in self.reserved and i not in self.owners)


def dma_layout(fw: FirmwareConfigData, rules: dict) -> DmaLayout:
    maximum = rules.get("max_dma_streams", 16)
    streams = rules.get("reserved_dma_streams", [])
    rule_errors = {}
    if type(maximum) is not int or maximum <= 0:
        rule_errors["max_dma_streams"] = f"必须是正整数，实际为 {maximum!r}。"
    if not isinstance(streams, list) or any(type(stream) is not int for stream in streams):
        rule_errors["reserved_dma_streams"] = f"必须是整数数组，实际为 {streams!r}。"
    if rule_errors:
        return DmaLayout(0, set(), {}, [], rule_errors)
    reserved = set(streams)
    owners = defaultdict(list)
    invalid = []
    requests = list(fw.dma_options.items())
    requests.extend((f"TIMER_PIN_MAP[{idx}:{gpio}]", opt) for idx, gpio, _, opt in fw.timer_pin_map)
    for name, opt in requests:
        if 0 <= opt < maximum:
            owners[opt].append(name)
        else:
            invalid.append((name, opt))
    for stream in sorted(reserved):
        if not 0 <= stream < maximum:
            invalid.append(("reserved_dma_streams", stream))
    return DmaLayout(maximum, reserved, dict(owners), invalid, rule_errors)


class FirmwareAuditor(BaseAuditor):
    name = "firmware"
    description = "交叉核对固件宏定义、MCU 引脚与原理图网络映射，以及静态 DMA 流冲突"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.firmware is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.firmware is not None
        fw = ctx.firmware
        fw_rules = (ctx.spec.get("rules") or {}).get("firmware") or {}
        findings = [
            Finding(f"FW_{issue.code}", self.name, Severity.ERROR,
                    f"固件第 {issue.line} 行：{issue.detail}", issue.detail, issue.targets,
                    "按实际构建条件人工核对配置头文件。")
            for issue in fw.parse_errors
        ]

        # 1. 必填宏定义与取值核对
        define_rules = fw_rules.get("required_defines")
        if define_rules is None:
            define_rules = []
        elif not isinstance(define_rules, list):
            findings.append(Finding(
                "SPEC_FW_INVALID_DEFINE", self.name, Severity.ERROR,
                "required_defines 必须是表数组", f"实际类型为 {type(define_rules).__name__}。",
                ["required_defines"], "先修正规格中的必填宏规则。",
            ))
            define_rules = []
        for item in define_rules:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                findings.append(Finding(
                    "SPEC_FW_INVALID_DEFINE", self.name, Severity.ERROR,
                    "required_defines 条目无效", "每个条目必须是含非空字符串 name 的表。",
                    ["required_defines"], "先修正规格中的必填宏规则。",
                ))
                continue
            macro = item["name"]
            expected = item.get("value")
            if macro not in fw.defines:
                findings.append(
                    Finding(
                        rule_id="FW_MISSING_DEFINE",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"固件配置缺少必需宏 {macro}",
                        detail=str(item.get("reason") or f"规格要求 config.h 中定义 {macro}。"),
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
        for column, key in enumerate(("INDEX", "GPIO")):
            counts = Counter(row[column] for row in fw.timer_pin_map)
            for value, count in counts.items():
                if count > 1:
                    findings.append(Finding(
                        f"FW_TIMER_DUPLICATE_{key}", self.name, Severity.ERROR,
                        f"TIMER_PIN_MAPPING 中 {key}={value} 重复",
                        f"{key}={value} 共出现 {count} 次；每个索引和 GPIO 只能映射一次。",
                        ["TIMER_PIN_MAPPING", f"{key}={value}"], "核对整张定时器映射表。",
                    ))

        # 1.5 活动固件引脚宏的 GPIO 合法性与占用唯一性（包括未纳入对账表的宏）
        gpio_owners: dict[str, list[str]] = defaultdict(list)
        for macro_name, value in fw.defines.items():
            if not macro_name.endswith("_PIN") or not value:
                continue
            if not GPIO_PATTERN.fullmatch(value):
                if re.fullmatch(r"P[A-Za-z][0-9]+", value):
                    findings.append(Finding(
                        "FW_GPIO_INVALID", self.name, Severity.ERROR,
                        f"固件宏 {macro_name} 的 GPIO 值非法：{value}",
                        "GPIO 必须为 P<端口A-K><0-15> 规范格式（无前导零、编号不越界）。",
                        [macro_name, value], "核对目标 MCU 引脚编号后修正固件配置。",
                    ))
                continue
            gpio_owners[value].append(macro_name)
        allowed_alias = {key[0]: members for key, members in pin_alias_groups(fw_rules.get("pin_cross_checks")).items()}
        for gpio, names in sorted(gpio_owners.items()):
            if len(names) > 1 and set(names) <= allowed_alias.get(gpio, set()):
                continue  # 规格显式声明 allow_alias：完全相同的映射组按指定例外放行
            if len(names) > 1:
                findings.append(Finding(
                    "FW_GPIO_SHARED", self.name, Severity.ERROR,
                    f"固件活动引脚宏共享同一 GPIO {gpio}：{', '.join(names)}",
                    "多个引脚宏映射到同一 GPIO 会导致外设互相覆盖，包括未纳入对账表的宏。",
                    list(names), "核对固件引脚规划，为每个功能分配独立 GPIO。",
                ))

        checked_pins = 0
        checks = fw_rules.get("pin_cross_checks", [])
        if not isinstance(checks, list):
            findings.append(Finding("SPEC_FW_INVALID_PIN_CHECK", self.name, Severity.ERROR,
                                    "固件引脚对账规则类型错误", "pin_cross_checks 必须是表数组。", ["pin_cross_checks"]))
            checks = []
        for pos, item in enumerate(checks):
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) and item[key].strip() for key in ("macro", "gpio", "mcu_pin", "net")
            ):
                findings.append(Finding(
                    "SPEC_FW_INVALID_PIN_CHECK", self.name, Severity.ERROR,
                    f"pin_cross_checks[{pos}] 固件引脚对账规则无效",
                    "macro、gpio、mcu_pin、net 均须为非空字符串。", [f"pin_cross_checks[{pos}]"],
                    "先修正规格中的引脚对账规则。",
                ))
                continue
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
                label = ctx.netlist.pin_labels.get(mcu_pin, "")
                label_gpio = label.rsplit("-", 1)[-1] if "-" in label else ""
                if label_gpio and GPIO_PATTERN.fullmatch(label_gpio) and label_gpio != expected_gpio:
                    findings.append(Finding(
                        "FW_GPIO_PIN_MISMATCH", self.name, Severity.ERROR,
                        f"规格 {macro} 的 GPIO {expected_gpio} 与网表物理脚 {mcu_pin} 标签 {label} 不一致",
                        f"网表引脚功能标签表明 {mcu_pin} 实际为 {label_gpio}，禁止把固件改到 {expected_gpio}。",
                        [macro, mcu_pin, expected_gpio],
                        "先核对任务书与原理图引脚分配，修正规格后再审计固件。",
                    ))

            if "timer_index" in item or "occurrence" in item:
                index = item.get("timer_index")
                rows = [row for row in fw.timer_pin_map
                        if (row[0] == index if index is not None else row[1] == expected_gpio)]
                occurrence = item.get("occurrence")
                if len(rows) != 1 or rows[0][1] != expected_gpio or (occurrence is not None and rows[0][2] != occurrence):
                    findings.append(Finding(
                        "FW_TIMER_PIN_MISMATCH", self.name, Severity.ERROR,
                        f"{macro} 的 TIMER_PIN_MAPPING 与规格不一致",
                        f"期望 index={index}, GPIO={expected_gpio}, occurrence={occurrence}，实际 {rows}。",
                        [macro, mcu_pin, "TIMER_PIN_MAPPING"], "核对固件定时器映射、GPIO 和 occurrence。",
                    ))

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
        layout = dma_layout(fw, fw_rules)
        for name, detail in layout.rule_errors.items():
            findings.append(Finding(
                "SPEC_FW_INVALID_DMA_RULE", self.name, Severity.ERROR, f"DMA 规则 {name} 无效",
                detail, [name], "修正规格中的 DMA 流预算和预留编号。",
            ))
        for name, opt in layout.invalid:
            findings.append(Finding(
                "FW_DMA_OUT_OF_RANGE", self.name, Severity.ERROR,
                f"{name} DMA 编号 {opt} 越界", f"合法范围 0 <= opt < {layout.maximum}",
                [name], "核对 DMA 编号和规格中的可用流范围。",
            ))
        for stream_id, owners in sorted(layout.owners.items()):
            if stream_id in layout.reserved:
                owners = [f"reserved_dma_streams[{stream_id}]", *owners]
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

        max_streams = layout.maximum
        requested = sum(map(len, layout.owners.values())) + len(layout.reserved)
        if requested > max_streams:
            findings.append(
                Finding(
                    rule_id="FW_DMA_BUDGET_EXCEEDED",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"静态 DMA 流总数超限：{requested} > {max_streams}",
                    detail="分配的 DMA 流数量超过目标 MCU 的可用 DMA 流预算。",
                    targets=sorted(fw.dma_options),
                    suggestion="释放非关键外设 DMA（例如 UART DMA），优先保障 SPI/ADC/电机 DShot。",
                )
            )

        ctx.metrics["firmware"] = {
            "defines_count": len(fw.defines),
            "pin_cross_checks": checked_pins,
            "timer_pin_map_entries": len(fw.timer_pin_map),
            "allocated_dma_streams": len(layout.owners),
            "reserved_dma_streams": sorted(layout.reserved),
            "max_dma_streams": max_streams,
        }
        return findings
