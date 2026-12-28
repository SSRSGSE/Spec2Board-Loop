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

from ..chips import ChipCard, load_chip_library
from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor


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

        for item in conn.get("forbidden_pin_nets") or []:
            pin = str(item.get("pin", "")).strip()
            forb_nets = {str(n).strip() for n in (item.get("nets") or []) if n}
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

        for item in fw.get("pin_cross_checks") or []:
            mcu_pin = str(item.get("mcu_pin", "")).strip()
            fw_net = str(item.get("net", "")).strip()
            if not mcu_pin:
                continue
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
        chip_library = load_chip_library(ctx.spec_path)
        rails = ctx.spec.get("rails") or {}
        policy = ctx.chip_card_policy
        strict_mode = policy == "strict"

        ic_parts: dict[str, str] = {}
        for ref, part in (ctx.spec.get("chips") or {}).items():
            ic_parts[str(ref)] = str(part)
        if ctx.netlist is not None:
            for ref, comp in ctx.netlist.components.items():
                if ref.startswith("U") and ref not in ic_parts:
                    model = comp.manufacturer_part or comp.part_type
                    if model:
                        ic_parts[ref] = model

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

        def _check_pin_assignment(
            *,
            source_kind: str,
            ref: str,
            pin_no: str,
            net_name: str,
            card: ChipCard,
            limit_name: str,
            max_v: float | None,
            must_be_ground: bool,
            page: str,
            note: str,
        ) -> None:
            rail_info = rails.get(net_name)
            if not isinstance(rail_info, dict):
                return
            rail_v = rail_info.get("max_v")
            rail_kind = str(rail_info.get("kind", "")).lower()
            sev = Severity.WARNING if (strict_mode and not card.verified) else Severity.ERROR
            card_tag = "人工已复核卡片" if card.verified else "自动抽取卡片"
            pin_id = f"{ref}-{pin_no}"

            if must_be_ground and rail_kind != "ground":
                findings.append(
                    Finding(
                        rule_id="SPEC_CHIP_GROUND_VIOLATION" if source_kind == "spec" else "CHIP_NETLIST_GROUND_VIOLATION",
                        auditor=self.name,
                        severity=sev,
                        title=f"{'任务书' if source_kind == 'spec' else '网表'}违反芯片接地红线：{pin_id}({limit_name}) 接到了 {net_name}",
                        detail=(
                            f"依据 {card.part}({card_tag}，{page or '手册'})，{pin_id} 必须接地(ground)，"
                            f"但当前分配给了非地网络 {net_name}({rail_kind or 'unknown'})。{note}"
                        ),
                        targets=[pin_id, net_name, card.part],
                        suggestion=f"将 {pin_id} 改接到 GND，并检查是否存在原理图或任务书写错。",
                    )
                )

            if max_v is not None and rail_v is not None and float(rail_v) > float(max_v):
                findings.append(
                    Finding(
                        rule_id="SPEC_CHIP_OVERVOLTAGE" if source_kind == "spec" else "CHIP_NETLIST_OVERVOLTAGE",
                        auditor=self.name,
                        severity=sev,
                        title=f"{'任务书' if source_kind == 'spec' else '网表'}违反芯片耐压红线：{pin_id}({limit_name}) 接入 {net_name}({rail_v}V > {max_v}V)",
                        detail=(
                            f"依据 {card.part}({card_tag}，{page or '手册'})，{pin_id} 允许上限为 {max_v}V，"
                            f"但网络 {net_name} 声明最高电压为 {rail_v}V。{note}"
                        ),
                        targets=[pin_id, net_name, card.part],
                        suggestion=f"立即检查 {pin_id} 的电源域设计，切勿将 {rail_v}V 网络接到最高耐压 {max_v}V 的引脚。",
                    )
                )

        checked_chip_pins = 0
        for ref, card in sorted(matched_cards.items()):
            covered_pins: set[str] = set()
            for limit in card.pin_limits:
                for pin_no in limit.pins:
                    covered_pins.add(pin_no)
                    pin_id = f"{ref}-{pin_no}"
                    checked_chip_pins += 1
                    if pin_id in req_map:
                        _check_pin_assignment(
                            source_kind="spec",
                            ref=ref,
                            pin_no=pin_no,
                            net_name=req_map[pin_id],
                            card=card,
                            limit_name=limit.name,
                            max_v=limit.max_v,
                            must_be_ground=limit.must_be_ground,
                            page=limit.page,
                            note=limit.note,
                        )
                    if ctx.netlist is not None and pin_id in ctx.netlist.pin_to_net:
                        _check_pin_assignment(
                            source_kind="netlist",
                            ref=ref,
                            pin_no=pin_no,
                            net_name=ctx.netlist.pin_to_net[pin_id],
                            card=card,
                            limit_name=limit.name,
                            max_v=limit.max_v,
                            must_be_ground=limit.must_be_ground,
                            page=limit.page,
                            note=limit.note,
                        )

            # 整芯片 abs_max_v 兜底：让刚自动抽出来的卡片无需手写 [[pins]] 也能立刻防整芯过压
            if card.abs_max_v is not None:
                prefix = f"{ref}-"
                candidate_pins: set[str] = set()
                for pin_id in req_map:
                    if pin_id.startswith(prefix):
                        candidate_pins.add(pin_id[len(prefix):])
                if ctx.netlist is not None:
                    for pin_id in ctx.netlist.pin_to_net:
                        if pin_id.startswith(prefix):
                            candidate_pins.add(pin_id[len(prefix):])
                for pin_no in sorted(candidate_pins - covered_pins):
                    pin_id = f"{ref}-{pin_no}"
                    checked_chip_pins += 1
                    if pin_id in req_map:
                        _check_pin_assignment(
                            source_kind="spec",
                            ref=ref,
                            pin_no=pin_no,
                            net_name=req_map[pin_id],
                            card=card,
                            limit_name="整芯耐压上限",
                            max_v=card.abs_max_v,
                            must_be_ground=False,
                            page="abs_max_v",
                            note="自动抽取的整芯电压上限兜底检查。",
                        )
                    if ctx.netlist is not None and pin_id in ctx.netlist.pin_to_net:
                        _check_pin_assignment(
                            source_kind="netlist",
                            ref=ref,
                            pin_no=pin_no,
                            net_name=ctx.netlist.pin_to_net[pin_id],
                            card=card,
                            limit_name="整芯耐压上限",
                            max_v=card.abs_max_v,
                            must_be_ground=False,
                            page="abs_max_v",
                            note="自动抽取的整芯电压上限兜底检查。",
                        )

        if missing_cards:
            findings.append(
                Finding(
                    rule_id="CHIP_CARDS_PARTIAL_COVERAGE",
                    auditor=self.name,
                    severity=Severity.INFO,
                    title=f"部分 IC 尚未缓存芯片红线卡片（已覆盖 {len(matched_cards)}/{len(ic_parts)} 颗）",
                    detail=f"未建卡 IC: {', '.join(missing_cards)}。",
                    targets=missing_cards,
                    suggestion="如需为新芯片按需拉手册建卡，可运行 `python -m spec2board chip fetch <spec.toml>`。",
                )
            )

        ctx.metrics["spec_lint"] = {
            "rails_declared": len(rails),
            "ics_total": len(ic_parts),
            "chip_cards_matched": len(matched_cards),
            "chip_pins_checked": checked_chip_pins,
            "missing_chip_cards": len(missing_cards),
            "card_policy": policy,
        }
        return findings
