"""任务书自检（Spec Lint）与芯片物理红线审计器。

放在流水线第一位执行，解决“如果 spec.toml 自己写错了怎么办”：
1. 纯逻辑自检（不依赖任何芯片库）：查任务书内部前后矛盾（必连 vs 禁连、必连 vs NC、
   强制在位 vs 禁止回流、必贴 vs DNP、固件对账 vs 网表规则打架）。
2. 芯片物理红线自检（依赖本地 chips/*.toml 卡片 + [rails] 电压定义）：
   - 核对任务书自己的 required_pin_nets 是否违反芯片耐压或接地红线；
   - 核对实际网表连接是否违反芯片物理红线（即使任务书忘了手写 forbidden 规则也能拦住）；
   - 卡片策略由用户自由选择：auto（默认免人工转正直接生效）或 strict（要求人工复核 verified = true）。
"""

from __future__ import annotations

from ..chips import ChipCard, ChipPinLimit, finite_voltage, load_chip_card, load_chip_library
from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor
from .firmware_audit import GPIO_PATTERN, pin_alias_groups


class SpecLintAuditor(BaseAuditor):
    name = "spec_lint"
    description = "校验 spec.toml 自身逻辑一致性，并用芯片红线卡片交叉核对任务书与网表物理边界"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return True

    def run(self, ctx: AuditContext) -> list[Finding]:
        findings: list[Finding] = []
        rules = ctx.spec.get("rules") or {}
        conn = rules.get("connectivity") or {}
        bom = rules.get("bom") or {}
        fw = rules.get("firmware") or {}

        # ========================
        # 1. 纯逻辑自检（零芯片库依赖）
        # ========================
        req_map: dict[str, str] = {}
        for item in conn.get("required_pin_nets") or []:
            pin = str(item.get("pin", "")).strip()
            net = str(item.get("net", "")).strip()
            if not pin or not net:
                continue
            if pin in req_map and req_map[pin] != net:
                findings.append(
                    Finding(
                        rule_id="SPEC_DUPLICATE_PIN_RULE",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"任务书内部矛盾：引脚 {pin} 被要求连接到多个不同网络",
                        detail=f"required_pin_nets 中同时要求 {pin} -> {req_map[pin]} 与 {pin} -> {net}。",
                        targets=[pin, req_map[pin], net],
                        suggestion="检查 spec.toml 中重复的 [[rules.connectivity.required_pin_nets]] 条目并只保留正确项。",
                    )
                )
            req_map[pin] = net

        nc_pins = {str(item.get("pin", "")).strip() for item in (conn.get("expected_nc_pins") or []) if item.get("pin")}
        for pin in sorted(set(req_map) & nc_pins):
            findings.append(
                Finding(
                    rule_id="SPEC_RULE_CONFLICT_REQ_NC",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"任务书内部矛盾：引脚 {pin} 既要求连接又标为悬空(NC)",
                    detail=f"required_pin_nets 要求 {pin} -> {req_map[pin]}，但 expected_nc_pins 又要求 {pin} 保持 NC。",
                    targets=[pin, req_map[pin]],
                    suggestion="核对原理图设计意图，从 spec.toml 中删除矛盾的一侧。",
                )
            )

        forbidden: dict[str, set[str]] = {}
        for item in conn.get("forbidden_pin_nets") or []:
            pin = str(item.get("pin", "")).strip()
            forb_nets = {str(n).strip() for n in (item.get("nets") or []) if n}
            forbidden.setdefault(pin, set()).update(forb_nets)
            if pin in req_map and req_map[pin] in forb_nets:
                findings.append(
                    Finding(
                        rule_id="SPEC_RULE_CONFLICT_REQ_FORB",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"任务书内部矛盾：引脚 {pin} 既必连又禁连 {req_map[pin]}",
                        detail=f"required_pin_nets 要求 {pin} -> {req_map[pin]}，但 forbidden_pin_nets 又禁止该连接。",
                        targets=[pin, req_map[pin]],
                        suggestion="立刻人工核对 spec.toml 中该引脚的目标网络，修正写错的一边。",
                    )
                )

        req_comps = set(conn.get("required_components") or [])
        forb_comps = set(conn.get("forbidden_components") or [])
        for ref in sorted(req_comps & forb_comps):
            findings.append(
                Finding(
                    rule_id="SPEC_COMP_CONFLICT",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"任务书内部矛盾：位号 {ref} 同时出现在必选与禁止清单中",
                    detail=f"{ref} 既在 required_components 又在 forbidden_components。",
                    targets=[ref],
                    suggestion="检查该器件在当前改版（ECO）中是保留还是删除，清理 spec.toml 冲突。",
                )
            )

        pop_refs = set(bom.get("expected_populated") or [])
        dnp_refs = set(bom.get("expected_dnp") or [])
        for ref in sorted(pop_refs & dnp_refs):
            findings.append(
                Finding(
                    rule_id="SPEC_BOM_CONFLICT",
                    auditor=self.name,
                    severity=Severity.ERROR,
                    title=f"任务书内部矛盾：位号 {ref} 同时标为必贴与不贴(DNP)",
                    detail=f"{ref} 既在 expected_populated 又在 expected_dnp。",
                    targets=[ref],
                    suggestion="确认该位号是否贴片，并修正 spec.toml。",
                )
            )

        macros: set[str] = set()
        define_rules = fw.get("required_defines", [])
        if not isinstance(define_rules, list):
            findings.append(Finding("SPEC_FW_INVALID_DEFINE", self.name, Severity.ERROR,
                                    "required_defines 必须是表数组",
                                    f"实际类型为 {type(define_rules).__name__}。", ["required_defines"]))
            define_rules = []
        for item in define_rules:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
                findings.append(Finding("SPEC_FW_INVALID_DEFINE", self.name, Severity.ERROR,
                                        "required_defines 条目无效",
                                        "每个条目必须是含非空字符串 name 的 [[rules.firmware.required_defines]] 表。",
                                        ["required_defines"]))
                continue
            name = item["name"]
            if name in macros:
                findings.append(Finding("SPEC_FW_DUPLICATE_MACRO", self.name, Severity.ERROR,
                                        f"重复的固件规则 {name}", "同一宏只能声明一次。", [name]))
            macros.add(name)
        by_gpio: dict[str, tuple[str, str]] = {}
        by_pin: dict[str, tuple[str, str]] = {}
        by_net: dict[str, tuple[str, str]] = {}
        identical: dict[tuple[str, str, str], str] = {}
        fw_assignments: dict[str, str] = {}
        checks = fw.get("pin_cross_checks")
        if checks is None:
            checks = []
        elif not isinstance(checks, list):
            findings.append(Finding("SPEC_FW_INVALID_PIN_CHECK", self.name, Severity.ERROR,
                                    "pin_cross_checks 必须是表数组",
                                    f"实际类型为 {type(checks).__name__}。", ["pin_cross_checks"]))
            checks = []
        fw_gpio_owners: dict[str, set[str]] = {}
        if ctx.firmware is not None and not ctx.firmware.parse_errors:
            for macro_name, value in ctx.firmware.defines.items():
                if GPIO_PATTERN.fullmatch(value):
                    fw_gpio_owners.setdefault(value, set()).add(macro_name)
        alias_groups = pin_alias_groups(checks)
        reconciled_macros = {str(c.get("macro", "")).strip() for c in checks
                             if isinstance(c, dict) and isinstance(c.get("macro"), str)}
        for pos, item in enumerate(checks):
            if not isinstance(item, dict):
                findings.append(Finding(
                    "SPEC_FW_INVALID_PIN_CHECK", self.name, Severity.ERROR,
                    f"pin_cross_checks[{pos}] 对账条目无效",
                    "每个对账条目必须是 [[rules.firmware.pin_cross_checks]] 表。",
                    [f"pin_cross_checks[{pos}]"],
                    "先修正规格中的引脚对账规则。",
                ))
                continue
            macro = str(item.get("macro", ""))
            gpio = str(item.get("gpio", ""))
            mcu_pin = str(item.get("mcu_pin", "")).strip()
            fw_net = str(item.get("net", "")).strip()
            issues = []
            if not GPIO_PATTERN.fullmatch(gpio) or not mcu_pin or not fw_net or not macro:
                issues.append("非法 GPIO（须为 P<端口A-K><0-15> 规范格式，无前导零）或映射字段为空")
            if macro in macros:
                issues.append(f"重复宏 {macro}")
            macros.add(macro)
            identical_key = (gpio, mcu_pin, fw_net)
            alias_members = alias_groups.get(identical_key, set())
            if (identical_key in identical and identical[identical_key] != macro
                    and not {macro, identical[identical_key]} <= alias_members):
                issues.append(f"与宏 {identical[identical_key]} 共享完全相同的映射（不同宏不得复用同一 GPIO/物理脚/网络）")
            identical.setdefault(identical_key, macro)
            occupants = sorted(fw_gpio_owners.get(gpio, set()) - {macro} - (alias_members - {macro}))
            for occupant in occupants:
                if occupant in reconciled_macros:
                    issues.append(f"{gpio} 已被对账宏 {occupant} 占用（未声明 allow_alias 例外或映射不一致）")
                else:
                    issues.append(f"{gpio} 已被未纳入对账表的固件宏 {occupant} 占用")
            if ctx.netlist is not None:
                label = ctx.netlist.pin_labels.get(mcu_pin, "")
                label_gpio = label.rsplit("-", 1)[-1] if "-" in label else ""
                if label_gpio and GPIO_PATTERN.fullmatch(label_gpio) and label_gpio != gpio:
                    issues.append(f"网表引脚标签 {label} 表明 {mcu_pin} 实际 GPIO 为 {label_gpio}，与规格 {gpio} 不符")
            if by_gpio.setdefault(gpio, (mcu_pin, fw_net)) != (mcu_pin, fw_net):
                issues.append(f"{gpio} 已对应 {by_gpio[gpio]}")
            if by_pin.setdefault(mcu_pin, (gpio, fw_net)) != (gpio, fw_net):
                issues.append(f"{mcu_pin} 已对应 {by_pin[mcu_pin]}")
            if by_net.setdefault(fw_net, (gpio, mcu_pin)) != (gpio, mcu_pin):
                issues.append(f"{fw_net} 已对应 {by_net[fw_net]}")
            if fw_net in forbidden.get(mcu_pin, set()):
                issues.append(f"{mcu_pin} 禁连 {fw_net}")
            if issues:
                findings.append(Finding(
                    "SPEC_FW_MAPPING_CONFLICT", self.name, Severity.ERROR,
                    f"任务书固件映射冲突：{macro} / {gpio} / {mcu_pin} / {fw_net}", "；".join(issues),
                    [macro, gpio, mcu_pin, fw_net], "先核对任务书，禁止据此修改固件或原理图。",
                ))
            if req_map.get(mcu_pin) != fw_net:
                fw_assignments[mcu_pin] = fw_net
            if mcu_pin in nc_pins:
                findings.append(
                    Finding(
                        rule_id="SPEC_FW_PIN_CONFLICT",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"任务书内部矛盾：固件引脚 {mcu_pin} 被标为悬空(NC)",
                        detail=f"firmware.pin_cross_checks 期望 {mcu_pin} -> {fw_net}，但 expected_nc_pins 把它列为了 NC。",
                        targets=[mcu_pin, fw_net],
                        suggestion="检查固件引脚规划与已释放 NC 引脚表，修正 spec.toml 冲突。",
                    )
                )
            elif mcu_pin in req_map and req_map[mcu_pin] != fw_net:
                findings.append(
                    Finding(
                        rule_id="SPEC_FW_PIN_CONFLICT",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"任务书内部矛盾：{mcu_pin} 在网表规则与固件规则中网络名不一致",
                        detail=f"required_pin_nets 写的是 {req_map[mcu_pin]}，但 firmware.pin_cross_checks 写的是 {fw_net}。",
                        targets=[mcu_pin, req_map[mcu_pin], fw_net],
                        suggestion="统一 spec.toml 中该引脚在两部分规则里的网络名。",
                    )
                )

        # ========================
        # 2. 芯片物理红线自检（本地卡片缓存）
        # ========================
        try:
            chip_library = load_chip_library(ctx.spec_path)
        except (OSError, ValueError) as exc:
            findings.append(Finding("SPEC_INVALID_CHIP_CARD", self.name, Severity.ERROR,
                                    "芯片卡片格式无效，无法完成红线检查", str(exc), ["chips"]))
            chip_library = {}
        rails = ctx.spec.get("rails", {})
        if not isinstance(rails, dict):
            findings.append(Finding("SPEC_INVALID_RAIL", self.name, Severity.ERROR,
                                    "[rails] 必须是电源轨表", "电源轨声明类型无效。", ["rails"]))
            rails = {}
        for name, rail in rails.items():
            if not isinstance(rail, dict):
                rail = {}
            low, high = rail.get("min_v"), rail.get("max_v")
            if (not finite_voltage(low) or not finite_voltage(high) or low > high
                    or (str(rail.get("kind", "")).lower() == "ground" and high > 0.3)):
                findings.append(Finding(
                    "SPEC_INVALID_RAIL", self.name, Severity.ERROR, f"电源轨 {name} 电压范围无效",
                    f"min_v={low!r}, max_v={high!r}；必须为有限数且 min_v <= max_v，地轨最高不超过 0.3 V。",
                    [name], "核对电源轨的类型和工作电压范围。",
                ))
        policy = ctx.chip_card_policy
        strict_mode = policy == "strict"

        ic_parts: dict[str, str] = {}
        explicit_refs: dict[str, str] = {}
        explicit_chips = ctx.spec.get("chips") or {}
        if not isinstance(explicit_chips, dict):
            findings.append(Finding("SPEC_INVALID_CHIP_ASSIGNMENT", self.name, Severity.ERROR,
                                    "[chips] 必须是位号 -> 型号映射表",
                                    f"实际类型为 {type(explicit_chips).__name__}。", ["chips"]))
            explicit_chips = {}
        for ref, part in explicit_chips.items():
            model = str(part).strip()
            ic_parts[str(ref)] = model
            explicit_refs[str(ref)] = model
        if ctx.netlist is not None:
            for ref, comp in ctx.netlist.components.items():
                if ref.startswith("U") and ref not in ic_parts:
                    model = comp.manufacturer_part or comp.part_type
                    if model:
                        ic_parts[ref] = model
        # 显式指定的卡片必须解析到实际器件的同一张卡，否则正式红线被静默关闭；
        # 型号统一 strip 规范化后比较与查卡；一致且实际器件有卡片时直接使用实际卡片，
        # 错配时阻断并回退到真实型号卡片继续执行红线检查（避免错配同时掩盖断开/短地）。
        if ctx.netlist is not None:
            for ref, model in sorted(explicit_refs.items()):
                comp = ctx.netlist.components.get(ref)
                real = (comp.manufacturer_part or comp.part_type or "").strip() if comp else ""
                if not real:
                    continue
                card_real = chip_library.get(real.upper())
                card_explicit = chip_library.get(model.upper())
                same = model.upper() == real.upper() or (card_real is not None and card_explicit is card_real)
                if same:
                    if card_real is not None:
                        ic_parts[ref] = real
                    continue
                findings.append(Finding(
                    "SPEC_CHIP_ASSIGNMENT_MISMATCH", self.name, Severity.ERROR,
                    f"任务书显式指定 {ref} 为 {model}，与实际器件 {real} 不是同一张红线卡",
                    "BOM/网表型号完全正确时，错误的规格卡片指定会静默关闭正式芯片红线保护。",
                    [ref, model], "修正或删除 [chips] 中的错误指定，让卡片与实际器件一致。",
                ))
                ic_parts[ref] = real

        matched_cards: dict[str, ChipCard] = {}
        missing_cards: list[str] = []
        unverified_cards_used: set[str] = set()

        for ref, model in sorted(ic_parts.items()):
            card = chip_library.get(model.upper())
            if card is None:
                missing_cards.append(f"{ref}:{model}")
                continue
            matched_cards[ref] = card
            if not card.verified:
                unverified_cards_used.add(card.part)

        if strict_mode and unverified_cards_used:
            for part in sorted(unverified_cards_used):
                findings.append(
                    Finding(
                        rule_id="CHIP_CARD_UNVERIFIED",
                        auditor=self.name,
                        severity=Severity.WARNING,
                        title=f"严格模式提醒：芯片卡片 {part} 尚未人工复核转正",
                        detail="当前策略为 strict，该卡片处于 verified = false 自动抽取状态，暂按风险提示处理。",
                        targets=[part],
                        suggestion=f"对照手册将 chips/{part}.toml 中 verified 改为 true，或用 `spec2board config --policy auto` 切换为免转正模式。",
                    )
                )

        checked: set[str] = set()
        undeclared: set[str] = set()
        uncovered: set[str] = set()
        actual = ctx.netlist.pin_to_net if ctx.netlist else {}
        assigned = req_map.keys() | actual.keys() | fw_assignments.keys()
        for ref, card in sorted(matched_cards.items()):
            comp = ctx.netlist.components.get(ref) if ctx.netlist else None
            mounted = comp is not None and (comp.add_into_bom or (ctx.bom and ref in ctx.bom.by_designator))
            severity = Severity.WARNING if strict_mode and not card.verified else Severity.ERROR
            limits = list(card.pin_limits)
            modeled = {f"{ref}-{pin}" for limit in limits for pin in limit.pins}
            unknown = {pin for pin in assigned if pin.startswith(f"{ref}-")} - modeled
            if card.abs_max_v_applies_all_pins and card.abs_max_v is not None:
                limits.append(ChipPinLimit(
                    [pin.split("-", 1)[1] for pin in sorted(unknown)], "整芯上限",
                    max_v=card.abs_max_v, page="abs_max_v",
                ))
            else:
                uncovered.update(unknown)

            for limit in limits:
                for pin in limit.pins:
                    pin_id = f"{ref}-{pin}"
                    if mounted and limit.required_connected and pin_id not in actual:
                        checked.add(pin_id)
                        findings.append(Finding(
                            "CHIP_NETLIST_REQUIRED_NC", self.name, severity,
                            f"必接脚 {pin_id} ({limit.name}) 悬空",
                            f"{card.part} {limit.page}：贴装器件的必接脚未出现在网表。{limit.note}",
                            [pin_id, card.part], "核对引脚和供电域，确认后补齐连接并重新导出。",
                        ))
                    supply = limit.required_connected and (
                        (limit.min_v is not None and limit.min_v > 0)
                        or limit.role.lower() in {"power", "power_input", "supply", "supply_input", "power_in"}
                    )
                    for prefix, source, assignments in (
                        ("SPEC_CHIP", "任务书", req_map), ("SPEC_CHIP", "固件映射", fw_assignments),
                        ("CHIP_NETLIST", "网表", actual),
                    ):
                        net = assignments.get(pin_id)
                        if net is None:
                            continue
                        rail = rails.get(net)
                        if not isinstance(rail, dict):
                            undeclared.add(net)
                            rail = {}
                        kind = str(rail.get("kind", "")).lower()
                        low, high = rail.get("min_v"), rail.get("max_v")
                        low = low if finite_voltage(low) else None
                        high = high if finite_voltage(high) else None
                        if not (limit.must_be_ground or limit.must_not_be_ground or supply
                                or (limit.min_v is not None and kind == "ground")
                                or (high is not None and (limit.max_v is not None or limit.min_v is not None))):
                            continue
                        checked.add(pin_id)
                        violation = None
                        if limit.must_be_ground and kind != "ground":
                            violation = "GROUND_VIOLATION", "必须连接 [rails] 中 kind=ground 的地轨"
                        elif limit.must_not_be_ground and kind == "ground":
                            violation = "SHORT_TO_GROUND", "禁止短接地轨（功能/电源网络短路到地）"
                        elif (supply or limit.min_v is not None) and kind == "ground":
                            violation = "UNDERVOLTAGE", "电源脚短接地轨"
                        elif limit.min_v is not None and high is not None and (low if low is not None else high) < limit.min_v:
                            violation = "UNDERVOLTAGE", f"电压范围 {low}–{high} V 不满足下限 {limit.min_v} V"
                        elif limit.max_v is not None and high is not None and high > limit.max_v:
                            violation = "OVERVOLTAGE", f"过压：{high}V > {limit.max_v}V"
                        elif supply and (low is None or high is None or low <= 0 or low > high or kind not in {"power", "battery"}):
                            violation = "INVALID_SUPPLY", "必接电源脚需要已声明且有效的正电源轨电压范围"
                        if violation:
                            code, reason = violation
                            findings.append(Finding(
                                f"{prefix}_{code}", self.name, severity,
                                f"{source}：{pin_id} ({limit.name}) 接到 {net}，{reason}",
                                f"{card.part} {limit.page}：{reason}。{limit.note}",
                                [pin_id, net, card.part], f"核对 {pin_id} 的电源域、任务书及原理图连接。",
                            ))

        with_rules = {ref for ref, card in matched_cards.items() if any(
            limit.must_be_ground or limit.must_not_be_ground or limit.required_connected
            or limit.min_v is not None or limit.max_v is not None
            for limit in card.pin_limits
        )}
        drafts = [ref for ref in matched_cards if ref not in with_rules]
        if missing_cards or drafts:
            findings.append(
                Finding(
                    rule_id="CHIP_CARDS_PARTIAL_COVERAGE",
                    auditor=self.name,
                    severity=Severity.INFO,
                    title=f"具有逐脚规则的 IC：{len(with_rules)}/{len(ic_parts)} 颗",
                    detail=f"未建卡：{', '.join(missing_cards) or '无'}；无逐脚规则：{', '.join(drafts) or '无'}。",
                    targets=missing_cards + drafts,
                    suggestion="如需为新芯片按需拉手册建卡，可运行 `python -m spec2board chip fetch <spec.toml>`。",
                )
            )

        ctx.metrics["spec_lint"] = {
            "rails_declared": len(rails),
            "ics_total": len(ic_parts),
            "chip_cards_matched": len(matched_cards),
            "chip_cards_with_pin_rules": len(with_rules),
            "chip_cards_without_pin_rules": len(drafts),
            "chip_cards_blocking": sum(not strict_mode or matched_cards[ref].verified for ref in with_rules),
            "chip_pins_checked": len(checked),
            "chip_undeclared_nets": len(undeclared),
            "chip_pins_uncovered": len(uncovered),
            "missing_chip_cards": len(missing_cards),
            "card_policy": policy,
        }
        return findings
