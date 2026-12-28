"""Spec2Board-Loop 核心编排引擎：规格、工件解析与可插拔审计流水线。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .auditors import BaseAuditor, default_auditors
from .config import resolve_chip_card_policy
from .models import AuditContext, AuditReport, Finding, Severity
from .parsers import parse_betaflight_config, parse_bom, parse_eprj3, parse_protel_netlist
from .spec import load_spec, required_artifacts, required_auditors, resolve_artifact_path

_INPUTS = {
    "netlist": ("netlist", parse_protel_netlist),
    "bom": ("bom", parse_bom),
    "eprj3": ("eprj3", parse_eprj3),
    "firmware_config": ("firmware", parse_betaflight_config),
}


def _load_inputs(ctx: AuditContext, full: bool) -> list[Finding]:
    artifacts = ctx.spec["artifacts"]
    required = required_artifacts(ctx.spec)
    findings = []
    if full and not required and not any(artifacts.get(key) for key in _INPUTS):
        findings.append(Finding("ARTIFACT_EMPTY", "engine", Severity.ERROR,
                                "完整审计缺少设计输入", "[artifacts] 没有声明任何可验证的工件。", ["artifacts"]))
    for key, (field, parse) in _INPUTS.items():
        path = resolve_artifact_path(ctx.spec_path, artifacts.get(key))
        if path is None:
            if key in required or key in artifacts:
                findings.append(Finding(
                    "ARTIFACT_UNDECLARED", "engine", Severity.ERROR, f"缺少 artifacts.{key} 声明",
                    "启用相应规则必须提供有效的工件路径。", [key], "补全规格中的工件声明。",
                ))
            continue
        if not (path.exists() if key == "eprj3" else path.is_file()):
            findings.append(Finding(
                f"ARTIFACT_MISSING_{field.upper()}", "engine", Severity.ERROR, f"工件 {key} 不存在",
                f"找不到工件：{path}", [str(path)], f"核对 artifacts.{key} 或重新导出。",
            ))
            continue
        try:
            data = parse(path)
        except (OSError, ValueError) as exc:
            findings.append(Finding("ARTIFACT_PARSE_FAILED", "engine", Severity.ERROR,
                                    f"工件 {key} 无法解析", str(exc), [str(path)]))
            continue
        setattr(ctx, field, data)
    return findings


def _unreported_errors(ctx: AuditContext, findings: list[Finding]) -> list[Finding]:
    # --only 只筛选审计模块，不能让已加载的损坏输入变成可信数据。
    reported = {(f.rule_id, tuple(f.targets), f.detail) for f in findings
                if f.severity == Severity.ERROR and not f.waived}
    errors = []
    for data, prefix in ((ctx.netlist, "CONN_PARSE_"), (ctx.bom, "BOM_"), (ctx.firmware, "FW_")):
        if data is None:
            continue
        for issue in data.parse_errors:
            rid = prefix + issue.code
            if (rid, tuple(issue.targets), issue.detail) not in reported:
                errors.append(Finding(rid, "engine", Severity.ERROR,
                                      f"{data.source.name} 第 {issue.line} 行解析错误", issue.detail, issue.targets))
    return errors


def run_audit(
    spec_path: str | Path,
    *,
    online: bool = False,
    chip_card_policy: str | None = None,
    auditors: Iterable[BaseAuditor] | None = None,
    only: set[str] | None = None,
) -> AuditReport:
    resolved, spec = load_spec(spec_path)
    board = spec["board"]
    policy, _ = resolve_chip_card_policy(
        cli_policy=chip_card_policy, spec_policy=spec.get("chip_card_policy"), interactive=False,
    )
    ctx = AuditContext(spec_path=resolved, spec=spec, online=online, chip_card_policy=policy)
    findings = _load_inputs(ctx, full=only is None)
    pipeline = list(auditors) if auditors is not None else default_auditors()
    executed: list[str] = []
    unknown = sorted((only or set()) - {auditor.name for auditor in pipeline})
    if unknown:
        findings.append(Finding(
            "ENGINE_UNKNOWN_AUDITOR", "engine", Severity.ERROR, "--only 指定未知审计模块",
            f"未知模块：{', '.join(unknown)}", unknown, "核对 --only 的模块名。",
        ))
    for auditor in pipeline:
        if only is not None and auditor.name not in only:
            continue
        if not auditor.is_applicable(ctx):
            continue
        executed.append(auditor.name)
        findings.extend(auditor.run(ctx))
    findings.extend(_unreported_errors(ctx, findings))
    missing = required_auditors(spec) - set(executed)
    if not executed and not unknown:
        findings.append(Finding(
            "ENGINE_NO_AUDITORS", "engine", Severity.ERROR, "没有可执行的审计模块",
            "指定的模块为空或不适用于当前输入。", sorted(only or []), "核对 --only 和 [artifacts]。",
        ))
    elif only is None and missing and not any(f.rule_id.startswith("ARTIFACT_") for f in findings):
        findings.append(Finding("ENGINE_INCOMPLETE_AUDIT", "engine", Severity.ERROR,
                                "必需审计模块未执行", "缺少：" + ", ".join(sorted(missing)), sorted(missing)))
    return AuditReport(str(board["name"]), str(board.get("revision", "")), resolved,
                       findings, ctx.metrics, executed)
