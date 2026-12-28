"""BOM 一致性、器件选型约束与嘉立创贴片换料费审计器。"""

from __future__ import annotations

import re

from ..models import AuditContext, Finding, Severity
from .base import BaseAuditor

_LCSC_CODE_RE = re.compile(r"^C\d+$")


class BomAuditor(BaseAuditor):
    name = "bom"
    description = "核对 BOM 与网表一致性、立创料号合法性、DNP 约束与 Basic/Extended 换料费"

    def is_applicable(self, ctx: AuditContext) -> bool:
        return ctx.bom is not None

    def run(self, ctx: AuditContext) -> list[Finding]:
        assert ctx.bom is not None
        bom = ctx.bom
        nl = ctx.netlist
        rules = ctx.spec.get("rules") or {}
        bom_rules = rules.get("bom") or {}
        findings = [
            Finding(f"BOM_{issue.code}", self.name, Severity.ERROR,
                    f"BOM 第 {issue.line} 行解析错误", issue.detail, issue.targets,
                    "检查 BOM 导出文件的 Quantity 列。")
            for issue in bom.parse_errors
        ]

        # 1. BOM 行内数量与 C 码格式检查
        seen_refs: set[str] = set()
        for row in bom.rows:
            if row.quantity and row.quantity != len(row.designators):
                findings.append(
                    Finding(
                        rule_id="BOM_QTY_MISMATCH",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"BOM 第 {row.row_no} 行数量与位号个数不一致",
                        detail=f"标注数量 {row.quantity}，但列出位号 {len(row.designators)} 个: {row.designators}",
                        targets=row.designators,
                        suggestion="从嘉立创 EDA 重新导出标准 BOM，勿手工删改单列。",
                    )
                )

            if not _LCSC_CODE_RE.match(row.supplier_part):
                findings.append(
                    Finding(
                        rule_id="BOM_MISSING_LCSC_CODE",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"BOM 行 {row.row_no} 缺少合法立创 C 编码",
                        detail=f"位号 {','.join(row.designators)} 的 Supplier Part='{row.supplier_part}' 不符合 C+数字 格式。",
                        targets=row.designators,
                        suggestion="在原理图元件属性中绑定有效的立创商城 C 编码后重新导出 BOM。",
                    )
                )

            for ref in row.designators:
                if ref in seen_refs:
                    findings.append(
                        Finding(
                            rule_id="BOM_DUPLICATE_DESIGNATOR",
                            auditor=self.name,
                            severity=Severity.ERROR,
                            title=f"BOM 中位号 {ref} 重复出现",
                            detail=f"位号 {ref} 出现在多行 BOM 中，会导致贴片重复采购或定位冲突。",
                            targets=[ref],
                            suggestion="检查原理图中是否存在重复位号并重新导出 BOM。",
                        )
                    )
                seen_refs.add(ref)

        # 2. 强制贴片 / 强制 DNP 检查
        for ref in bom_rules.get("expected_populated") or []:
            if ref not in bom.by_designator:
                findings.append(
                    Finding(
                        rule_id="BOM_EXPECTED_POPULATED",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"应贴片器件 {ref} 未出现在 BOM 中",
                        detail=f"规格要求 {ref} 必须纳入 BOM（例如直插跳线电阻），但当前 BOM 缺失。",
                        targets=[ref],
                        suggestion=f"将 {ref} 的 Add into BOM 改为 yes 并重新导出 BOM。",
                    )
                )

        for ref in bom_rules.get("expected_dnp") or []:
            if ref in bom.by_designator:
                findings.append(
                    Finding(
                        rule_id="BOM_EXPECTED_DNP",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title=f"应保持不贴(DNP)的位号 {ref} 误入了 BOM",
                        detail=f"规格要求 {ref} 保持空贴(DNP)或纯焊盘不进 BOM，但当前 BOM 包含该位号。",
                        targets=[ref],
                        suggestion=f"将 {ref} 的 Add into BOM 改为 no 后重新导出 BOM。",
                    )
                )

        # 3. 网表 vs BOM 交叉对账 + JLC Basic/Extended 统计
        basic_rows = 0
        extended_rows = 0
        unknown_rows = 0
        basic_pcs = 0
        extended_pcs = 0

        if nl is not None:
            nl_bom_refs = {ref for ref, comp in nl.components.items() if comp.add_into_bom}
            bom_refs = set(bom.by_designator)

            missing_in_bom = sorted(nl_bom_refs - bom_refs)
            extra_in_bom = sorted(bom_refs - nl_bom_refs)
            if missing_in_bom:
                findings.append(
                    Finding(
                        rule_id="BOM_MISSING_FROM_NETLIST",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title="网表中应贴片器件在 BOM 中缺失",
                        detail=f"共 {len(missing_in_bom)} 个位号未进入 BOM: {', '.join(missing_in_bom[:15])}",
                        targets=missing_in_bom[:15],
                        suggestion="同步原理图与 BOM 导出版本，确认两者来自同一次保存。",
                    )
                )
            if extra_in_bom:
                findings.append(
                    Finding(
                        rule_id="BOM_EXTRA_NOT_IN_NETLIST",
                        auditor=self.name,
                        severity=Severity.ERROR,
                        title="BOM 中包含网表未要求贴片的位号",
                        detail=f"共 {len(extra_in_bom)} 个多余位号: {', '.join(extra_in_bom[:15])}",
                        targets=extra_in_bom[:15],
                        suggestion="重新导出最新 BOM，清理过期文件。",
                    )
                )

            for ref in sorted(nl_bom_refs & bom_refs):
                comp = nl.components[ref]
                row = bom.by_designator[ref]
                diffs = []
                if row.supplier_part != comp.supplier_part:
                    diffs.append(f"C码(BOM={row.supplier_part}, 网表={comp.supplier_part})")
                if row.footprint != comp.footprint:
                    diffs.append(f"封装(BOM={row.footprint}, 网表={comp.footprint})")
                if row.manufacturer_part != comp.manufacturer_part:
                    diffs.append(f"型号(BOM={row.manufacturer_part}, 网表={comp.manufacturer_part})")
                if diffs:
                    findings.append(
                        Finding(
                            rule_id="BOM_ATTR_DRIFT",
                            auditor=self.name,
                            severity=Severity.ERROR,
                            title=f"位号 {ref} 的 BOM 属性与网表不一致",
                            detail="; ".join(diffs),
                            targets=[ref],
                            suggestion="以最新原理图为准同时重新导出网表与 BOM。",
                        )
                    )

            # 统计每一行 BOM 的嘉立创库别（Basic / Extended）
            for row in bom.rows:
                classes = {
                    nl.components[ref].jlc_part_class
                    for ref in row.designators
                    if ref in nl.components
                }
                if classes == {"Basic Part"}:
                    basic_rows += 1
                    basic_pcs += row.quantity
                elif classes == {"Extended Part"}:
                    extended_rows += 1
                    extended_pcs += row.quantity
                else:
                    unknown_rows += 1

            # 4. 关键器件约束（封装、C 码、型号、是否入 BOM）
            for constraint in rules.get("component_constraints") or []:
                ref = constraint["designator"]
                comp = nl.components.get(ref)
                if comp is None:
                    findings.append(
                        Finding(
                            rule_id="BOM_CONSTRAINT_MISSING_PART",
                            auditor=self.name,
                            severity=Severity.ERROR,
                            title=f"受约束器件 {ref} 不存在",
                            detail=f"规格对 {ref} 设定了封装/料号约束，但网表中找不到该位号。",
                            targets=[ref],
                            suggestion=f"检查原理图是否遗漏了 {ref}。",
                        )
                    )
                    continue

                checks = [
                    ("footprint", comp.footprint, "封装"),
                    ("supplier_part", comp.supplier_part, "立创 C 码"),
                    ("manufacturer_part", comp.manufacturer_part, "原厂型号"),
                ]
                for key, actual, label in checks:
                    expected = constraint.get(key)
                    if expected is not None and actual != expected:
                        findings.append(
                            Finding(
                                rule_id="BOM_COMPONENT_CONSTRAINT",
                                auditor=self.name,
                                severity=Severity.ERROR,
                                title=f"器件 {ref} 的{label}不符合规格锁定值",
                                detail=(
                                    f"期望 {expected}，实际为 {actual or '(空)'}"
                                    + (f"（说明：{constraint['reason']}）" if constraint.get("reason") else "")
                                ),
                                targets=[ref],
                                suggestion=f"将 {ref} 的{label}修正为 {expected}，勿随意替换。",
                            )
                        )
                if "add_into_bom" in constraint and comp.add_into_bom != bool(constraint["add_into_bom"]):
                    findings.append(
                        Finding(
                            rule_id="BOM_COMPONENT_CONSTRAINT",
                            auditor=self.name,
                            severity=Severity.ERROR,
                            title=f"器件 {ref} 的 Add into BOM 属性不符合约束",
                            detail=f"期望 {constraint['add_into_bom']}，实际为 {comp.add_into_bom}。",
                            targets=[ref],
                            suggestion=f"调整 {ref} 的 Add into BOM 属性。",
                        )
                    )

        max_ext_warn = bom_rules.get("max_extended_rows_warn")
        est_feeder_usd = extended_rows * 3
        if isinstance(max_ext_warn, int) and extended_rows > max_ext_warn:
            findings.append(
                Finding(
                    rule_id="BOM_EXTENDED_FEEDER_HIGH",
                    auditor=self.name,
                    severity=Severity.WARNING,
                    title=f"嘉立创扩展库（Extended）料号偏多：{extended_rows} 种（阈值 {max_ext_warn}）",
                    detail=(
                        f"当前 BOM 共 {len(bom.rows)} 行 / {len(bom.by_designator)} 颗，"
                        f"其中 Basic {basic_rows} 行({basic_pcs} 颗)、Extended {extended_rows} 行({extended_pcs} 颗)。"
                        f"按约 $3/种估算，仅换料费约 ${est_feeder_usd}。"
                    ),
                    targets=[],
                    suggestion="若希望压低首轮 SMT 打样费用，可合并非关键阻容为 Basic 料号，或采用基础件贴片+难焊 IC 之外手工焊接。",
                )
            )

        ctx.metrics["bom"] = {
            "rows_total": len(bom.rows),
            "assembled_pcs": len(bom.by_designator),
            "basic_rows": basic_rows,
            "basic_pcs": basic_pcs,
            "extended_rows": extended_rows,
            "extended_pcs": extended_pcs,
            "unknown_class_rows": unknown_rows,
            "est_jlc_feeder_fee_usd": est_feeder_usd,
        }
        return findings
