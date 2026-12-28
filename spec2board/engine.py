"""Spec2Board-Loop 核心编排引擎：串联规格加载、解析器与可插拔审计流水线。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .auditors import BaseAuditor, default_auditors
from .config import resolve_chip_card_policy
from .models import AuditContext, AuditReport, Finding, Severity
from .parsers import (
    parse_betaflight_config,
    parse_bom,
    parse_eprj3,
    parse_protel_netlist,
)
from .spec import load_spec, resolve_artifact_path


def run_audit(
    spec_path: str | Path,
    *,
    online: bool = False,
    chip_card_policy: str | None = None,
    auditors: Iterable[BaseAuditor] | None = None,
    only: set[str] | None = None,
) -> AuditReport:
    """按给定 spec.toml 执行全链路审计并返回 AuditReport。"""
    resolved_spec_path, spec = load_spec(spec_path)
    artifacts = spec.get("artifacts") or {}
    board = spec.get("board") or {}

    resolved_policy, _ = resolve_chip_card_policy(
        cli_policy=chip_card_policy,
        spec_policy=spec.get("chip_card_policy"),
        interactive=False,
    )

    ctx = AuditContext(
        spec_path=resolved_spec_path,
        spec=spec,
        online=online,
        chip_card_policy=resolved_policy,
    )
    findings: list[Finding] = []

    netlist_path = resolve_artifact_path(resolved_spec_path, artifacts.get("netlist"))
    if netlist_path is not None:
        if netlist_path.is_file():
            ctx.netlist = parse_protel_netlist(netlist_path)
        else:
            findings.append(
                Finding(
                    rule_id="ARTIFACT_MISSING_NETLIST",
                    auditor="engine",
                    severity=Severity.ERROR,
                    title="规格声明的网表文件不存在",
                    detail=f"找不到网表文件: {netlist_path}",
                    targets=[str(netlist_path)],
                    suggestion="从嘉立创 EDA 导出最新 Protel 2.0 网表，或修正 spec.toml 中 artifacts.netlist 路径。",
                )
            )

    bom_path = resolve_artifact_path(resolved_spec_path, artifacts.get("bom"))
    if bom_path is not None:
        if bom_path.is_file():
            ctx.bom = parse_bom(bom_path)
        else:
            findings.append(
                Finding(
                    rule_id="ARTIFACT_MISSING_BOM",
                    auditor="engine",
                    severity=Severity.ERROR,
                    title="规格声明的 BOM 文件不存在",
                    detail=f"找不到 BOM 文件: {bom_path}",
                    targets=[str(bom_path)],
                    suggestion="从嘉立创 EDA 导出最新 BOM，或修正 spec.toml 中 artifacts.bom 路径。",
                )
            )

    eprj3_path = resolve_artifact_path(resolved_spec_path, artifacts.get("eprj3"))
    if eprj3_path is not None:
        if eprj3_path.exists():
            ctx.eprj3 = parse_eprj3(eprj3_path)
        else:
            findings.append(
                Finding(
                    rule_id="ARTIFACT_MISSING_EPRJ3",
                    auditor="engine",
                    severity=Severity.ERROR,
                    title="规格声明的 .eprj3 工程目录不存在",
                    detail=f"找不到工程路径: {eprj3_path}",
                    targets=[str(eprj3_path)],
                    suggestion="检查 spec.toml 中 artifacts.eprj3 路径是否正确。",
                )
            )

    fw_path = resolve_artifact_path(resolved_spec_path, artifacts.get("firmware_config"))
    if fw_path is not None:
        if fw_path.is_file():
            ctx.firmware = parse_betaflight_config(fw_path)
        else:
            findings.append(
                Finding(
                    rule_id="ARTIFACT_MISSING_FIRMWARE",
                    auditor="engine",
                    severity=Severity.ERROR,
                    title="规格声明的固件配置文件不存在",
                    detail=f"找不到固件配置文件: {fw_path}",
                    targets=[str(fw_path)],
                    suggestion="检查 spec.toml 中 artifacts.firmware_config 路径是否正确。",
                )
            )

    pipeline = list(auditors) if auditors is not None else default_auditors()
    executed: list[str] = []
    for auditor in pipeline:
        if only and auditor.name not in only:
            continue
        if not auditor.is_applicable(ctx):
            continue
        executed.append(auditor.name)
        findings.extend(auditor.run(ctx))

    return AuditReport(
        board_name=str(board.get("name", "UnnamedBoard")),
        revision=str(board.get("revision", "")),
        spec_path=resolved_spec_path,
        findings=findings,
        metrics=ctx.metrics,
        executed_auditors=executed,
    )
