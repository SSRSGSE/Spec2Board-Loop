"""Spec2Board-Loop 命令行入口。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import __version__
from .chips import fetch_and_create_card, load_chip_library
from .config import (
    VALID_POLICIES,
    default_config_path,
    load_user_config,
    prompt_chip_card_policy,
    reset_user_config,
    resolve_chip_card_policy,
    save_user_config,
)
from .engine import run_audit
from .parsers import parse_protel_netlist
from .reporter import format_json, format_markdown
from .spec import load_spec, resolve_artifact_path

_SPEC_TEMPLATE = """# Spec2Board-Loop 硬件规格契约模板
[board]
name = "{board_name}"
revision = "Rev0"
mcu = "STM32H743VIT6"
description = "在此填写板卡核心定位与关键指标"

# 可选：若想为这块板子单独锁定芯片卡片策略，取消下面注释（否则跟随用户首次运行选择的全局偏好）
# chip_card_policy = "auto"   # auto=免人工转正直接生效 | strict=需人工改 verified = true

[artifacts]
# 路径相对于本 spec.toml 文件所在目录
netlist = "outputs/rev0/board.net"
bom = "outputs/rev0/board_BOM.csv"
eprj3 = "eda_project/MyBoard"
firmware_config = "firmware/config.h"

[rails]
# 声明关键电源轨最高电压，供 Spec 自检与芯片红线卡片自动防错
VBAT_RAW = {{ max_v = 26.0, kind = "battery" }}
"+5V_SYS" = {{ max_v = 5.5, kind = "power" }}
"+3V3" = {{ max_v = 3.6, kind = "power" }}
GND = {{ max_v = 0.0, kind = "ground" }}

[rules.project]
expected_sheets = ["P1"]

[rules.pcb]
layers = 4
outline_mm = "36x36"
max_courtyard_fill_pct = 75

[rules.connectivity]
required_components = ["U1"]
forbidden_components = []
allow_single_pin_nets = []

[[rules.connectivity.required_pin_nets]]
pin = "U1-1"
net = "+3V3"
reason = "示例：主控关键电源引脚"

[[rules.connectivity.forbidden_pin_nets]]
pin = "U1-1"
nets = ["VBAT_RAW"]
reason = "示例：禁止将电池高压直接接到 3.3V 引脚"

[rules.bom]
expected_populated = []
expected_dnp = []
max_extended_rows_warn = 30

[rules.firmware]
max_dma_streams = 16
"""


def _configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spec2board",
        description="Spec2Board-Loop：硬件规格驱动的设计验证与 AI 闭环审计工具链",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="按 spec.toml 运行完整闭环审计（含任务书自检）")
    p_check.add_argument("spec", help="spec.toml 文件路径")
    p_check.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="输出格式：md（人类可读）或 json（供 AI Agent 自动解析）",
    )
    p_check.add_argument("--out", help="可选：同时将报告写入指定文件")
    p_check.add_argument("--online", action="store_true", help="启用 LCSC 实时库存与单价联网查询")
    policy_group = p_check.add_mutually_exclusive_group()
    policy_group.add_argument("--auto-cards", action="store_true", help="本次强制使用免人工转正模式（auto）")
    policy_group.add_argument("--strict-cards", action="store_true", help="本次强制使用严格人工复核模式（strict）")
    p_check.add_argument("--non-interactive", action="store_true", help="禁用首次运行交互选项弹窗（适合脚本/CI）")
    p_check.add_argument(
        "--only",
        help="仅运行指定审计模块，逗号分隔（如 spec_lint,connectivity,bom,firmware,project,pcb,supply_chain）",
    )

    p_sum = sub.add_parser("summary", help="快速查看板卡核心统计数据（离线、零联网）")
    p_sum.add_argument("spec", help="spec.toml 文件路径")
    p_sum.add_argument("--strict-cards", action="store_true", help="本次强制使用严格复核模式")

    p_init = sub.add_parser("init-spec", help="为新硬件项目生成一份带中文注释的 spec.toml 模板")
    p_init.add_argument("target", help="要生成的 spec.toml 路径")
    p_init.add_argument("--name", default="MyBoard", help="板卡名称")
    p_init.add_argument("--force", action="store_true", help="若目标文件已存在则允许覆盖")

    p_cfg = sub.add_parser("config", help="查看或修改 Spec 自检的芯片卡片偏好（首次选择后随时可改）")
    p_cfg.add_argument("--policy", choices=VALID_POLICIES, help="直接设置 chip_card_policy 为 auto 或 strict")
    p_cfg.add_argument("--reset", action="store_true", help="重置本地偏好，下次交互运行时重新弹出选择框")
    p_cfg.add_argument("--show", action="store_true", help="仅查看当前偏好，不进入交互选择")

    p_chip = sub.add_parser("chip", help="管理本地芯片红线卡片缓存（list / fetch）")
    chip_sub = p_chip.add_subparsers(dest="chip_action", required=True)

    p_chip_list = chip_sub.add_parser("list", help="列出当前可用的本地芯片红线卡片")
    p_chip_list.add_argument("--spec", help="可选：同时加载指定 spec.toml 同级 chips/ 目录")

    p_chip_fetch = chip_sub.add_parser("fetch", help="按需联网拉取缺失芯片手册并生成默认可用卡片")
    p_chip_fetch.add_argument("spec", help="spec.toml 文件路径")
    p_chip_fetch.add_argument("--part", help="可选：仅拉取指定型号或位号（如 U203 或 TLV75733PDYDR）")
    p_chip_fetch.add_argument("--out-dir", help="卡片保存目录（默认保存到仓库根 chips/）")

    return parser


def _handle_config(args: argparse.Namespace) -> int:
    _configure_stdout()
    cfg_path = default_config_path()
    if args.reset:
        removed = reset_user_config(cfg_path)
        print("已重置本地偏好，下次在终端运行 `spec2board check` 时将重新弹出选择框。" if removed else "当前尚未保存本地偏好，无需重置。")
        return 0

    cfg = load_user_config(cfg_path)
    if args.policy:
        cfg["chip_card_policy"] = args.policy
        save_user_config(cfg, cfg_path)
        print(f"已更新芯片卡片策略：chip_card_policy = {args.policy}（保存于 {cfg_path.name}）")
        return 0

    current = cfg.get("chip_card_policy")
    print(f"当前本地配置（{cfg_path.name}）：chip_card_policy = {current or '未设置（首次交互运行将弹出选择，非交互默认 auto）'}")
    if not args.show and sys.stdin.isatty():
        chosen = prompt_chip_card_policy()
        cfg["chip_card_policy"] = chosen
        save_user_config(cfg, cfg_path)
        print(f"已保存新偏好：chip_card_policy = {chosen}")
    return 0


def _handle_chip(args: argparse.Namespace) -> int:
    _configure_stdout()
    if args.chip_action == "list":
        spec_path = Path(args.spec).resolve() if args.spec else None
        lib = load_chip_library(spec_path)
        unique_cards = {card.card_path: card for card in lib.values()}
        if not unique_cards:
            print("当前未发现本地芯片红线卡片。")
            return 0
        for card in sorted(unique_cards.values(), key=lambda c: c.part):
            status = "verified" if card.verified else "auto-draft"
            pin_cnt = sum(len(p.pins) for p in card.pin_limits)
            print(f"- {card.part} [{status}] | 封装={card.package or '?'} | 红线引脚={pin_cnt} | {card.card_path}")
        return 0

    spec_path, spec = load_spec(args.spec)
    netlist_path = resolve_artifact_path(spec_path, (spec.get("artifacts") or {}).get("netlist"))
    if netlist_path is None or not netlist_path.is_file():
        print("错误：未找到有效网表文件，无法自动识别板卡上的芯片。", file=sys.stderr)
        return 2

    nl = parse_protel_netlist(netlist_path)
    lib = load_chip_library(spec_path)
    chips_dir = Path(args.out_dir).resolve() if args.out_dir else (Path(__file__).resolve().parents[1] / "chips")
    cache_dir = Path(__file__).resolve().parents[1] / ".spec2board_cache" / "datasheets"

    target_filter = (args.part or "").strip().upper()
    seen_models: set[str] = set()
    created = 0
    for ref, comp in sorted(nl.components.items()):
        if not ref.startswith("U"):
            continue
        model = (comp.manufacturer_part or comp.part_type).strip()
        if not model:
            continue
        if target_filter and target_filter not in {ref.upper(), model.upper()}:
            continue
        if model.upper() in seen_models or model.upper() in lib:
            continue
        seen_models.add(model.upper())
        card, msg = fetch_and_create_card(comp, chips_dir=chips_dir, cache_dir=cache_dir)
        print(f"[{ref}] {model}: {msg}")
        if card is not None:
            created += 1

    print(f"完成：新增芯片卡片 {created} 张（无需人工转正即可在默认 auto 模式下直接生效）。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "config":
        return _handle_config(args)

    if args.command == "chip":
        return _handle_chip(args)

    if args.command == "init-spec":
        _configure_stdout()
        target = Path(args.target)
        if target.exists() and not args.force:
            print(f"错误：目标文件已存在（如需覆盖请加 --force）：{target}", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_SPEC_TEMPLATE.format(board_name=args.name), encoding="utf-8")
        print(f"已生成规格模板：{target}")
        return 0

    only = {item.strip() for item in args.only.split(",") if item.strip()} if getattr(args, "only", None) else None
    online = bool(getattr(args, "online", False))

    cli_policy: str | None = None
    if getattr(args, "strict_cards", False):
        cli_policy = "strict"
    elif getattr(args, "auto_cards", False):
        cli_policy = "auto"

    # 若在交互终端首次运行 check，则弹出选择框让用户自由挑选并记住偏好
    resolved_policy = cli_policy
    if args.command == "check" and cli_policy is None:
        _, spec_data = load_spec(args.spec)
        interactive = (not args.non_interactive) and sys.stdin.isatty() and args.format == "md"
        resolved_policy, _ = resolve_chip_card_policy(
            cli_policy=None,
            spec_policy=spec_data.get("chip_card_policy"),
            interactive=interactive,
        )

    report = run_audit(
        args.spec,
        online=online,
        chip_card_policy=resolved_policy,
        only=only,
    )

    if args.command == "summary":
        _configure_stdout()
        print(f"Board: {report.board_name} ({report.revision})")
        print(
            f"Status: {'PASS' if report.passed else 'FAIL'} "
            f"(errors={report.error_count}, warnings={report.warning_count}, info={report.info_count})"
        )
        for section, vals in report.metrics.items():
            print(f"  [{section}] {vals}")
        return 0 if report.passed else 1

    output = format_json(report) if args.format == "json" else format_markdown(report)
    if args.out:
        _configure_stdout()
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        print(f"报告已写入：{out_path}")
    else:
        _configure_stdout()
        print(output, end="")

    return 0 if report.passed else 1
