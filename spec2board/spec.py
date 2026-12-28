"""硬件规格契约（spec.toml）加载与基础校验。"""

from __future__ import annotations

from pathlib import Path
import tomllib
from typing import Any


class SpecError(ValueError):
    """规格文件格式或必填字段错误。"""


def load_spec(spec_path: str | Path) -> tuple[Path, dict[str, Any]]:
    """读取 spec.toml 并做基础结构校验，返回解析后的绝对路径与字典。"""
    path = Path(spec_path).resolve()
    if not path.is_file():
        raise SpecError(f"找不到规格文件: {path}")

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise SpecError(f"规格文件 TOML 语法错误 ({path}): {exc}") from exc

    board = data.get("board")
    if not isinstance(board, dict) or not board.get("name"):
        raise SpecError("规格文件缺少必填段 [board] 或 board.name")

    artifacts = data.setdefault("artifacts", {})
    if not isinstance(artifacts, dict):
        raise SpecError("规格文件缺少必填段 [artifacts]")

    if "chip_card_policy" in board:
        data.setdefault("chip_card_policy", board["chip_card_policy"])
    return path, data


def required_artifacts(spec: dict) -> set[str]:
    rules = spec.get("rules", {})
    required = set()
    if "connectivity" in rules or rules.get("firmware", {}).get("pin_cross_checks"):
        required.add("netlist")
    if "bom" in rules or "component_constraints" in rules:
        required.update(("netlist", "bom"))
    if "firmware" in rules:
        required.add("firmware_config")
    if "project" in rules or "pcb" in rules:
        required.add("eprj3")
    return required


def required_auditors(spec: dict) -> set[str]:
    artifacts = spec["artifacts"]
    inputs = required_artifacts(spec) | {key for key, value in artifacts.items() if value}
    mapping = {"netlist": "connectivity", "bom": "bom", "firmware_config": "firmware", "eprj3": "project"}
    domains = {"spec_lint"} | {mapping[key] for key in inputs if key in mapping}
    if "pcb" in spec.get("rules", {}):
        domains.add("pcb")
    return domains


def resolve_artifact_path(spec_path: Path, rel_or_abs: str | None) -> Path | None:
    """将规格文件中相对路径按 spec.toml 所在目录解析为绝对路径。"""
    if not isinstance(rel_or_abs, str) or not rel_or_abs.strip():
        return None
    return (spec_path.parent / rel_or_abs).resolve()
