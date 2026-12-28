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

    artifacts = data.get("artifacts")
    if not isinstance(artifacts, dict):
        raise SpecError("规格文件缺少必填段 [artifacts]")

    return path, data


def resolve_artifact_path(spec_path: Path, rel_or_abs: str | None) -> Path | None:
    """将规格文件中相对路径按 spec.toml 所在目录解析为绝对路径。"""
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (spec_path.parent / p).resolve()
