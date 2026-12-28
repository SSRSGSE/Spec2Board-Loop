"""Spec2Board-Loop 命令行入口。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import __version__
from .engine import run_audit
from .reporter import format_json, format_markdown

_SPEC_TEMPLATE = """# Spec2Board-Loop 硬件规格契约模板
[board]
name = "{board_name}"
revision = "Rev0"
mcu = "STM32H743VIT6"
description = "在此填写板卡核心定位与关键指标"

[artifacts]
# 路径相对于本 spec.toml 文件所在目录
netlist = "outputs/rev0/board.net"
bom = "outputs/rev0/board_BOM.csv"
eprj3 = "eda_project/MyBoard"
firmware_config = "firmware/config.h"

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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spec2board",
        description="Spec2Board-Loop：硬件规格驱动的设计验证与 AI 闭环审计工具链",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="按 spec.toml 运行完整闭环审计")
    p_check.add_argument("spec", help="spec.toml 文件路径")
    p_check.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="输出格式：md（人类可读）或 json（供 AI Agent 自动解析）",
    )
    p_check.add_argument("--out", help="可选：同时将报告写入指定文件")
    p_check.add_argument("--online", action="store_true", help="启用 LCSC 实时库存与单价联网查询")
    p_check.add_argument(
        "--only",
        help="仅运行指定审计模块，逗号分隔（如 connectivity,bom,firmware,project,pcb,supply_chain）",
    )

    p_sum = sub.add_parser("summary", help="快速查看板卡核心统计数据（离线、零联网）")
    p_sum.add_argument("spec", help="spec.toml 文件路径")

    p_init = sub.add_parser("init-spec", help="为新硬件项目生成一份带中文注释的 spec.toml 模板")
    p_init.add_argument("target", help="要生成的 spec.toml 路径")
    p_init.add_argument("--name", default="MyBoard", help="板卡名称")
    p_init.add_argument("--force", action="store_true", help="若目标文件已存在则允许覆盖")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "init-spec":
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
    report = run_audit(args.spec, online=online, only=only)

    if args.command == "summary":
        print(f"Board: {report.board_name} ({report.revision})")
        print(f"Status: {'PASS' if report.passed else 'FAIL'} (errors={report.error_count}, warnings={report.warning_count}, info={report.info_count})")
        for section, vals in report.metrics.items():
            print(f"  [{section}] {vals}")
        return 0 if report.passed else 1

    output = format_json(report) if args.format == "json" else format_markdown(report)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        print(f"报告已写入：{out_path}")
    else:
        # 避免 Windows 旧终端 GBK 编码导致中文/符号输出报错
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(output, end="")

    return 0 if report.passed else 1
