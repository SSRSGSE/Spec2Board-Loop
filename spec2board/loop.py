"""只读分级工单与可回滚的固件配置修复闭环。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import hashlib
from pathlib import Path
import re
from tempfile import mkdtemp
from typing import Any

from .atomic import atomic_write
from .auditors.firmware_audit import GPIO_PATTERN, dma_layout, pin_alias_groups
from .engine import run_audit
from .models import AuditReport, Finding, FirmwareConfigData, Severity
from .parsers import parse_betaflight_config, parse_protel_netlist
from .parsers.firmware import decode_firmware, parse_firmware_text
from .spec import load_spec, required_auditors, resolve_artifact_path


@dataclass(slots=True)
class RepairAction:
    rule_id: str
    tier: str
    title: str
    targets: list[str]
    target_file: str = ""
    suggestion: str = ""
    mcp_steps: list[str] = field(default_factory=list)
    patch_meta: dict[str, Any] = field(default_factory=dict)
    domain: str = "schematic"
    original_tier: str = ""
    executable: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RoundSnapshot:
    round_index: int
    status: str
    errors: int
    warnings: int
    applied_patches: list[str] = field(default_factory=list)
    rolled_back: bool = False
    stop_reason: str = ""
    rollback_failed: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["round"] = data.pop("round_index")
        return data


@dataclass(slots=True)
class LoopResult:
    board_name: str
    revision: str
    spec_path: Path
    converged: bool
    apply_safe: bool
    max_rounds: int
    rounds: list[RoundSnapshot]
    final_report: AuditReport
    remaining_actions: list[RepairAction]
    backup_dir: str = ""
    rollback_failed: bool = False

    @property
    def blocked_by_human_confirm(self) -> bool:
        return any(a.original_tier == "human_confirm" for a in self.remaining_actions)

    def to_dict(self) -> dict[str, Any]:
        final_report = self.final_report.to_dict()
        if self.blocked_by_human_confirm:
            final_report["next_actions"] = []
        return {
            "board": {
                "name": self.board_name,
                "revision": self.revision,
                "spec_path": str(self.spec_path),
            },
            "converged": self.converged,
            "status": "PASS" if self.converged else "NEEDS_ACTION",
            "apply_safe": self.apply_safe,
            "rounds_run": len(self.rounds),
            "max_rounds": self.max_rounds,
            "error_trajectory": [r.errors for r in self.rounds],
            "backup_dir": self.backup_dir,
            "rollback_failed": self.rollback_failed,
            "rounds": [r.to_dict() for r in self.rounds],
            "blocked_by_human_confirm": self.blocked_by_human_confirm,
            "final_report": final_report,
            "remaining_actions": [a.to_dict() for a in self.remaining_actions],
            "agent_prompt": build_agent_repair_prompt(self),
        }


def _blocking(report: AuditReport) -> list[Finding]:
    return [f for f in report.findings if f.severity == Severity.ERROR and not f.waived]


def _error_keys(report: AuditReport) -> set[tuple[str, tuple[str, ...]]]:
    return {(f.rule_id, tuple(f.targets)) for f in _blocking(report)}


def _check_command(spec_path: Path) -> str:
    return f'python -m spec2board check "{spec_path}" --non-interactive'


def _domain(finding: Finding) -> str:
    rid = finding.rule_id
    if rid.startswith("SPEC_") or "reserved_dma_streams" in finding.targets:
        return "spec"
    if rid.startswith(("ARTIFACT_", "CONN_PARSE_", "PROJ_")) or rid in {
        "BOM_INVALID_QUANTITY", "BOM_QTY_MISMATCH", "BOM_ATTR_DRIFT",
        "BOM_MISSING_FROM_NETLIST", "BOM_EXTRA_NOT_IN_NETLIST",
    }:
        return "artifact"
    if rid.startswith("FW_") and rid != "FW_HW_NET_MISMATCH":
        return "firmware"
    if rid.startswith(("CONN_", "CHIP_NETLIST_", "BOM_")) or rid == "FW_HW_NET_MISMATCH":
        return "schematic"
    return finding.auditor


def _pin_label_gpio(pin_labels: dict[str, str], pin: str) -> str:
    """从网表端点功能标签（如 STM32H743VIT6-PE2）提取并确认 GPIO 形态。"""
    label = pin_labels.get(pin, "") or ""
    suffix = label.rsplit("-", 1)[-1] if "-" in label else ""
    return suffix if GPIO_PATTERN.fullmatch(suffix) else ""


def _firmware_meta(finding: Finding, fw: FirmwareConfigData, rules: dict, free,
                   spec_mapping_conflict: bool = False,
                   pin_labels: dict[str, str] | None = None) -> dict:
    if not finding.targets or fw.parse_errors or fw.has_active_include:
        return {}
    macro = finding.targets[0]
    rid = finding.rule_id
    if rid == "FW_DMA_CONFLICT":
        owners = finding.targets
        if any(name in fw.unsafe_macros for name in owners):
            return {}
        define_rules = rules.get("required_defines")
        fixed = {
            item["name"] for item in (define_rules if isinstance(define_rules, list) else [])
            if isinstance(item, dict) and isinstance(item.get("name"), str) and "value" in item
        }
        movable = [name for name in owners if name in fw.dma_options and name not in fixed]
        if len(movable) == len(owners):
            movable = movable[1:]
        if not movable or len(movable) != len(owners) - 1:
            return {}
        changes = {name: next(free, None) for name in movable}
        if None in changes.values():
            return {}
        return {"op": "resolve_dma_conflict", "owners": owners, "changes": changes}

    # 任务书映射自身冲突（含非法 GPIO、物理脚标签不符、重复映射、占用冲突）时，禁止生成任何 GPIO 自动补丁。
    if spec_mapping_conflict:
        return {}
    if macro in fw.unsafe_macros or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", macro):
        return {}
    checks = rules.get("pin_cross_checks")
    checks = checks if isinstance(checks, list) else []
    if rid == "FW_GPIO_MISMATCH":
        values = [r.get("gpio") for r in checks if isinstance(r, dict) and r.get("macro") == macro]
    elif rid in {"FW_DEFINE_MISMATCH", "FW_MISSING_DEFINE"}:
        define_rules = rules.get("required_defines")
        if not isinstance(define_rules, list) or any(
                not isinstance(r, dict) or not isinstance(r.get("name"), str) for r in define_rules):
            return {}
        values = [r.get("value") for r in define_rules if r["name"] == macro]
    else:
        return {}
    if len(values) != 1 or macro.endswith("_DMA_OPT") or macro == "TIMER_PIN_MAPPING":
        return {}
    value = "" if values[0] is None else str(values[0])
    if not re.fullmatch(r"[A-Za-z0-9_.+-]*", value):
        return {}
    if macro.endswith("_PIN") or rid == "FW_GPIO_MISMATCH":
        if not GPIO_PATTERN.fullmatch(value):
            return {}
        mcu_pin = finding.targets[1] if rid == "FW_GPIO_MISMATCH" and len(finding.targets) > 1 else ""
        if not mcu_pin:
            mcu_pin = next((str(r.get("mcu_pin", "")).strip() for r in checks
                            if isinstance(r, dict) and r.get("macro") == macro), "")
        # 物理脚位必须由网表引脚标签独立确认；无法确认时保守降级 human_confirm，不授权自动修复。
        if not mcu_pin or _pin_label_gpio(pin_labels or {}, mcu_pin) != value:
            return {}
        aliases: set[str] = set()
        for members in pin_alias_groups(checks).values():
            if macro in members:
                aliases |= members
        if any(name != macro and name not in aliases and val == value for name, val in fw.defines.items()):
            return {}
    return {"op": "set_define", "macro": macro, "value": value}


def _objects(action: RepairAction) -> set[str]:
    # 网络名和芯片型号是上下文，不应把同一电源轨上所有器件当成同一个目标。
    if action.rule_id.startswith(("BOM_", "FW_DMA_")):
        return set(action.targets)
    objects = {t for t in action.targets if re.fullmatch(r"[A-Za-z]+\d+-[\w.]+", t)}
    if action.rule_id.startswith("FW_") and action.targets:
        objects.add(action.targets[0])
    return objects or set(action.targets[:1])


def _freeze_overlaps(actions: list[RepairAction]) -> None:
    seen: set[str] = set()
    overlaps: set[str] = set()
    for action in actions:
        objects = _objects(action)
        overlaps.update(seen & objects)
        seen.update(objects)
    for action in actions:
        if overlaps & _objects(action):
            action.tier = "human_confirm"
            action.patch_meta.clear()
    if any(action.tier == "human_confirm" for action in actions):
        for action in actions:
            action.original_tier = action.original_tier or action.tier
            action.tier = "frozen"
            action.executable = False
            action.patch_meta.clear()
            action.mcp_steps.clear()
            action.suggestion = "本轮暂停所有写入，待工程师确认后重新审计。"


def plan_repairs(report: AuditReport, spec_path: Path) -> list[RepairAction]:
    findings = _blocking(report)
    if not findings:
        return []
    resolved, spec = load_spec(spec_path)
    artifacts = spec["artifacts"]
    rules = spec.get("rules", {}).get("firmware", {})
    fw_path = resolve_artifact_path(resolved, artifacts.get("firmware_config"))
    project = resolve_artifact_path(resolved, artifacts.get("eprj3"))
    fw = None
    if fw_path and fw_path.is_file():
        try:
            fw = parse_betaflight_config(fw_path)
        except (OSError, ValueError):
            fw = None
    netlist_path = resolve_artifact_path(resolved, artifacts.get("netlist"))
    pin_labels: dict[str, str] = {}
    if netlist_path and netlist_path.is_file():
        try:
            pin_labels = parse_protel_netlist(netlist_path).pin_labels
        except (OSError, ValueError):
            pin_labels = {}
    free = dma_layout(fw, rules).free_streams() if fw else iter(())
    actions = []
    critical_pins = {item.get("pin") for item in spec.get("rules", {}).get("connectivity", {}).get("required_pin_nets", [])
                     if isinstance(item, dict) and item.get("pin")
                     and (item.get("critical") is True or item.get("risk") == "safety")}
    critical_components = {str(item.get("designator", "")).strip()
                           for item in spec.get("rules", {}).get("component_constraints") or []
                           if isinstance(item, dict) and (item.get("critical") is True or item.get("risk") == "safety")}
    critical_components.discard("")
    spec_mapping_conflict = any(f.rule_id.startswith("SPEC_FW_") for f in findings)
    for finding in findings:
        rid = finding.rule_id
        domain = _domain(finding)
        action = RepairAction(rid, "human_confirm", finding.title, list(finding.targets),
                              str(resolved), finding.suggestion, domain=domain)
        if domain == "firmware":
            action.target_file = str(fw_path or resolved)
            if fw:
                action.patch_meta = _firmware_meta(finding, fw, rules, free, spec_mapping_conflict, pin_labels)
                if action.patch_meta:
                    action.tier = "auto_safe"
        elif domain == "artifact":
            if rid in {"ARTIFACT_UNDECLARED", "ARTIFACT_EMPTY"}:
                action.target_file = str(resolved)
            elif rid.startswith(("ARTIFACT_MISSING_", "ARTIFACT_PARSE_FAILED")) and finding.targets:
                action.target_file = finding.targets[0]
            else:
                key = "bom" if rid.startswith("BOM_") else "netlist" if rid.startswith("CONN_") else "eprj3"
                action.target_file = str(resolve_artifact_path(resolved, artifacts.get(key)) or resolved)
        elif domain == "schematic":
            action.target_file = str(project or resolved)
            if not rid.startswith("CHIP_NETLIST_") and rid != "CONN_FORBIDDEN_PIN_NET":
                action.tier = "agent_mcp"
                action.mcp_steps = [
                    "调用 easyeda-gateway `eda_project` 核对当前工程。",
                    f"调用 `eda_schematic` 核对并修正 {', '.join(action.targets[:5])}，保留已审批例外。",
                    "调用 `eda_export` 重新导出网表和 BOM。",
                    f"复检：`{_check_command(resolved)}`。",
                ]
        # 仅裸位号目标（如 BOM_COMPONENT_CONSTRAINT 的 U1）直接按关键器件提升；
        # 引脚级关键性由 required_pin_nets 的 critical 标记单独控制。
        if set(action.targets) & (critical_pins | critical_components):
            action.tier = "human_confirm"
            action.patch_meta.clear()
            action.mcp_steps.clear()
        actions.append(action)
    _freeze_overlaps(actions)
    return actions


def _apply_firmware_patch(text: str, action: RepairAction, rules: dict) -> tuple[str, str]:
    """只在内存中替换解析器定位的值，保留所有未修改的原始字符。"""
    path = Path(action.target_file)
    fw = parse_firmware_text(text, path)
    meta = action.patch_meta
    if meta["op"] == "resolve_dma_conflict":
        layout = dma_layout(fw, rules)
        changes = meta["changes"]
        free = layout.free_streams()
        for name, stream in changes.items():
            if name not in fw.dma_options or stream != next(free, None):
                raise ValueError("DMA 占用或预留状态已变化")
        changes = {name: str(stream) for name, stream in changes.items()}
    else:
        changes = {meta["macro"]: meta["value"]}
    if fw.parse_errors or fw.has_active_include or fw.unsafe_macros.intersection(changes):
        raise ValueError("宏位置不唯一或包含无法判定的预处理指令")

    lines = re.split(r"(\r\n|\r|\n)", text)
    for name, value in changes.items():
        if name not in fw.define_lines:
            newline = lines[1] if len(lines) > 1 else "\n"
            if lines[-1]:
                lines.append(newline)
            lines.append(f"#define {name}" + (f" {value}" if value else "") + newline)
            continue
        index = 2 * (fw.define_lines[name] - 1)
        left, right = fw.value_spans[name]
        line = lines[index]
        replacement = (" " if left == right and value else "") + value
        lines[index] = line[:left] + replacement + line[right:]
    candidate = "".join(lines)
    parsed = parse_firmware_text(candidate, path)
    if parsed.parse_errors or parsed.has_active_include or parsed.defines != fw.defines | changes or parsed.unsafe_macros.intersection(changes):
        raise ValueError("候选补丁改变了非目标宏或无法通过静态解析")
    return candidate, f"{path.name}：" + ", ".join(f"{name}={value}" for name, value in changes.items())


def _backup_file(path: Path, raw: bytes, spec_path: Path) -> Path:
    repo = Path(__file__).resolve().parents[1]
    root = repo if spec_path.is_relative_to(repo) else spec_path.parent
    base = root / ".spec2board_cache" / "backups"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(dir=base, prefix=datetime.now().strftime("%Y%m%d_%H%M%S_")))
    (folder / f"0_{path.name}").write_bytes(raw)
    return folder


def _snapshot(report: AuditReport, index: int) -> RoundSnapshot:
    return RoundSnapshot(index, "PASS" if report.passed else "FAIL", report.error_count, report.warning_count)


def _full_audit(path: Path, online: bool, policy: str | None) -> AuditReport:
    report = run_audit(path, online=online, chip_card_policy=policy)
    if report.passed:
        _, spec = load_spec(path)
        missing = required_auditors(spec) - set(report.executed_auditors)
        if missing or not set(report.executed_auditors).intersection({"firmware", "connectivity", "project", "bom"}):
            report.findings.append(Finding("ENGINE_INCOMPLETE_AUDIT", "engine", Severity.ERROR,
                                           "设计验证未完成", "必需域未执行，不能收敛。", sorted(missing)))
    return report


def run_repair_loop(
    spec_path: str | Path,
    *,
    apply_safe: bool = False,
    max_rounds: int = 3,
    online: bool = False,
    chip_card_policy: str | None = None,
) -> LoopResult:
    """max_rounds 限制写入尝试次数；轨迹包含初检及每次接受补丁后的复检。"""
    if max_rounds <= 0:
        raise ValueError("--max-rounds 必须大于 0")
    resolved = Path(spec_path).resolve()
    report = _full_audit(resolved, online, chip_card_policy)
    actions = plan_repairs(report, resolved)
    rounds = [_snapshot(report, 1)]
    backup_dir = ""
    rollback_failed = False

    for _ in range(max_rounds):
        if not apply_safe or report.passed or any(a.original_tier == "human_confirm" for a in actions):
            break
        safe = [a for a in actions if a.tier == "auto_safe"]
        if not safe:
            break
        current = rounds[-1]
        writing = False
        try:
            _, spec = load_spec(resolved)
            rules = spec.get("rules", {}).get("firmware", {})
            path = resolve_artifact_path(resolved, spec["artifacts"].get("firmware_config"))
            if not path or any(Path(a.target_file) != path for a in safe):
                raise ValueError("固件工件路径与修复计划不一致")
            original = path.read_bytes()
            original_hash = hashlib.sha256(original).digest()
            text, encoding = decode_firmware(original)
            messages = []
            for action in safe:
                text, message = _apply_firmware_patch(text, action, rules)
                messages.append(message)
            candidate = text.encode(encoding)
            if candidate == original:
                current.stop_reason = "候选补丁无变化"
                break
            if path.read_bytes() != original:
                raise ValueError("固件已被外部修改，停止本轮写入")
            folder = _backup_file(path, original, resolved)
            backup_dir = backup_dir or str(folder)
            if __import__("hashlib").sha256(path.read_bytes()).digest() != original_hash:
                raise ValueError(f"备份后检测到外部编辑，保留原内容；备份：{folder}")
            candidate_hash = hashlib.sha256(candidate).digest()
            writing = True
            atomic_write(path, candidate)
            next_report = _full_audit(resolved, online, chip_card_policy)
            if hashlib.sha256(path.read_bytes()).digest() != candidate_hash:
                writing = False
                current.stop_reason = f"复检期间检测到外部编辑，保留外部内容；原始备份：{folder}"
                break
            if _error_keys(next_report) - _error_keys(report):
                raise ValueError("引入新的阻断错误")
            if next_report.error_count >= report.error_count:
                raise ValueError("阻断错误数未减少")
            next_actions = plan_repairs(next_report, resolved)
            next_snapshot = _snapshot(next_report, len(rounds) + 1)
        except BaseException as exc:
            failure = f"{type(exc).__name__}: {exc}"
            if writing:
                try:
                    disk = path.read_bytes() if path.is_file() else b""
                    digest = hashlib.sha256(disk).digest()
                    if digest == candidate_hash:
                        atomic_write(path, original)
                        current.rolled_back = True
                    elif digest == original_hash:
                        current.rolled_back = True
                    else:
                        rollback_failed = True
                        current.rollback_failed = True
                        failure += f"；检测到外部内容，未覆盖；备份：{backup_dir}"
                except Exception as rollback_exc:
                    rollback_failed = True
                    current.rollback_failed = True
                    failure += f"；回滚失败 {type(rollback_exc).__name__}: {rollback_exc}；备份：{backup_dir}"
            if not isinstance(exc, Exception):
                raise
            current.stop_reason = failure + ("；请人工从备份目录恢复原文件。" if rollback_failed else "")
            if rollback_failed:
                for action in actions:
                    action.original_tier = "human_confirm"
                    action.tier = "frozen"
                    action.executable = False
                    action.patch_meta.clear()
                    action.mcp_steps.clear()
                    action.suggestion = f"回滚失败，必须先从 {backup_dir} 人工恢复并复检。"
            break
        current.applied_patches = messages
        report, actions = next_report, next_actions
        rounds.append(next_snapshot)

    return LoopResult(report.board_name, report.revision, resolved, report.passed and not rollback_failed, apply_safe,
                      max_rounds, rounds, report, actions, backup_dir, rollback_failed)


def build_agent_repair_prompt(result: LoopResult) -> str:
    if result.converged:
        return "所有阻断级规则已通过（PASS），无需进一步自动修复。"
    lines = [f"板卡 {result.board_name} ({result.revision})：剩余 {result.final_report.error_count} 项阻断错误。"]
    frozen = result.blocked_by_human_confirm
    if frozen:
        lines.append("存在 human_confirm：暂停全部自动写入和 MCP 操作，等待工程师确认。")
    if result.rounds[-1].stop_reason:
        lines.append(f"自动循环已停止：{result.rounds[-1].stop_reason}")
    for idx, action in enumerate(result.remaining_actions, 1):
        lines.append(f"{idx}. [{action.domain}/{action.tier}] {action.rule_id} — {action.title}（可执行={str(action.executable).lower()}）")
        if action.targets:
            lines.append(f"   对象：{', '.join(action.targets)}")
        if not frozen:
            if action.suggestion:
                lines.append(f"   {action.suggestion}")
            lines.extend(f"   {step}" for step in action.mcp_steps)
    lines.append(f"复检命令：`{_check_command(result.spec_path)}`。")
    return "\n".join(lines)


def format_loop_markdown(result: LoopResult) -> str:
    badge = "CONVERGED · PASS（闭环已收敛通过）" if result.converged else "NEEDS_ACTION（仍需处理）"
    trajectory = " -> ".join(str(r.errors) for r in result.rounds)
    lines = [
        f"# Spec2Board-Loop 闭环修复报告：{result.board_name} ({result.revision or 'N/A'})",
        "",
        f"- **闭环状态**：`{badge}`",
        f"- **运行模式**：`{'自动应用安全修复 (--apply-safe)' if result.apply_safe else '只读演练与工单规划 (dry-run)'}`",
        f"- **错误数收敛轨迹**：`{trajectory}`（共 {len(result.rounds)} 次审计快照）",
    ]
    if result.backup_dir:
        lines.append(f"- **修改前自动备份**：`{result.backup_dir}`")
    if result.blocked_by_human_confirm:
        lines.append("- **暂停全部写入与 MCP 操作，等待工程师确认。**")
    lines.extend(["", "## 逐轮执行记录", ""])
    for rnd in result.rounds:
        lines.append(f"- 第 {rnd.round_index} 次审计：`{rnd.status}`（Error={rnd.errors}, Warning={rnd.warnings}）")
        lines.extend(f"  - 自动应用补丁：{p}" for p in rnd.applied_patches)
        if rnd.stop_reason:
            lines.append(f"  - {'已回滚原文件' if rnd.rolled_back else '未写入'}：{rnd.stop_reason}")
    lines.extend(["", "## 剩余分级修复工单", ""])
    if not result.remaining_actions:
        lines.append("无剩余阻断项，所有规则已通过。")
    for act in result.remaining_actions:
        lines.extend([f"### [{act.domain}/{act.tier}] `{act.rule_id}` — {act.title}", ""])
        if act.targets:
            lines.append(f"- **涉及对象**：`{', '.join(act.targets)}`")
        if act.target_file:
            lines.append(f"- **目标文件**：`{act.target_file}`")
        if act.suggestion:
            lines.append(f"- **修复建议**：{act.suggestion}")
        lines.extend(f"- {step}" for step in act.mcp_steps)
        lines.append("")
    lines.append(f"复检：`{_check_command(result.spec_path)}`")
    return "\n".join(lines) + "\n"


def format_loop_json(result: LoopResult) -> str:
    return json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
