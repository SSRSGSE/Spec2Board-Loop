"""Spec2Board-Loop 本地用户偏好管理（首次交互引导 + 随时可改）。"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Callable

DEFAULT_CONFIG_FILENAME = ".spec2board_config.json"
VALID_POLICIES = ("auto", "strict")


def default_config_path() -> Path:
    """默认将个人偏好保存在仓库根目录（不提交到 Git）。"""
    return Path(__file__).resolve().parents[1] / DEFAULT_CONFIG_FILENAME


def load_user_config(config_path: Path | None = None) -> dict[str, Any]:
    """读取已保存的用户偏好；若尚未配置返回空字典。"""
    path = config_path or default_config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_user_config(data: dict[str, Any], config_path: Path | None = None) -> Path:
    """保存用户偏好到本地 JSON 文件。"""
    path = config_path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def reset_user_config(config_path: Path | None = None) -> bool:
    """清除已保存偏好，使下次交互运行时重新弹出选择框。"""
    path = config_path or default_config_path()
    if path.is_file():
        path.unlink()
        return True
    return False


def prompt_chip_card_policy(
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> str:
    """首次运行或交互修改时，向用户展示芯片卡片策略选项并返回所选值。"""
    output_fn("")
    output_fn("【首次运行设置】请选择芯片红线卡片的校验方式（后续可随时用 `spec2board config` 修改）：")
    output_fn("  [1] 自动采用可用卡片（auto，推荐）：仅对已声明具体引脚的红线作阻断检查；无引脚规则的草稿不代表已覆盖")
    output_fn("  [2] 严格复核模式（strict）：未将卡片 verified = true 前仅作风险提示；具体引脚规则仍需先核对手册")
    while True:
        try:
            choice = input_fn("请输入选项 1 或 2（直接回车默认选 1）：").strip()
        except EOFError:
            return "auto"
        if choice in ("", "1", "auto"):
            return "auto"
        if choice in ("2", "strict"):
            return "strict"
        output_fn("输入无效，请输入 1 或 2。")


def resolve_chip_card_policy(
    *,
    cli_policy: str | None = None,
    spec_policy: str | None = None,
    config_path: Path | None = None,
    interactive: bool | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> tuple[str, str]:
    """按优先级解析芯片卡片策略：CLI 参数 > spec.toml 显式配置 > 本地用户偏好 > 首次交互弹窗 / 默认 auto。

    返回 (policy, source_desc)。
    """
    if cli_policy in VALID_POLICIES:
        return cli_policy, "cli"

    if spec_policy in VALID_POLICIES:
        return spec_policy, "spec"

    cfg = load_user_config(config_path)
    saved = cfg.get("chip_card_policy")
    if saved in VALID_POLICIES:
        return str(saved), "user_config"

    is_tty = sys.stdin.isatty() if interactive is None else interactive
    if is_tty:
        chosen = prompt_chip_card_policy(input_fn=input_fn, output_fn=output_fn)
        cfg["chip_card_policy"] = chosen
        saved_path = save_user_config(cfg, config_path)
        output_fn(f"已保存偏好 chip_card_policy = {chosen}（位置：{saved_path.name}，随时可用 `spec2board config` 更改）。\n")
        return chosen, "first_run_prompt"

    return "auto", "default"
