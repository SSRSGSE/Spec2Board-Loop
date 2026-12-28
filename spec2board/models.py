"""Spec2Board-Loop 核心数据模型。

所有解析器（网表、BOM、.eprj3 工程、固件配置）和审计器都通过这里定义的
数据类交换信息，避免不同文件格式互相耦合。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Severity(str, Enum):
    """审计问题严重级别。"""

    ERROR = "error"      # 阻断级：必须修复，否则不能流片/打板
    WARNING = "warning"  # 风险级：需人工确认或下单前处理（如缺货/换料费偏高）
    INFO = "info"        # 提示级：已登记的特批例外或统计信息


@dataclass(slots=True)
class Component:
    """原理图网表中的单个元器件实例。"""

    designator: str
    footprint: str = ""
    part_type: str = ""
    value: str = ""
    manufacturer: str = ""
    manufacturer_part: str = ""
    supplier: str = ""
    supplier_part: str = ""
    jlc_part_class: str = ""
    add_into_bom: bool = True
    convert_to_pcb: bool = True
    raw_attrs: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ParseIssue:
    code: str
    line: int
    detail: str
    targets: list[str] = field(default_factory=list)


@dataclass(slots=True)
class NetlistData:
    """解析后的完整网表数据。"""

    source: Path
    format_name: str
    components: dict[str, Component]
    nets: dict[str, list[str]]        # net_name -> ["U1-6", "C1-1", ...]
    pin_to_net: dict[str, str]        # "U1-6" -> "+3V3"
    parse_errors: list[ParseIssue] = field(default_factory=list)
    pin_labels: dict[str, str] = field(default_factory=dict)  # "U1-1" -> "STM32H743VIT6-PE2"


@dataclass(slots=True)
class BomRow:
    """BOM 表中的一行聚合料号。"""

    row_no: str
    quantity: int
    designators: list[str]
    footprint: str
    value: str
    comment: str
    manufacturer_part: str
    manufacturer: str
    supplier_part: str
    supplier: str


@dataclass(slots=True)
class BomData:
    """解析后的 BOM 数据。"""

    source: Path
    rows: list[BomRow]
    by_designator: dict[str, BomRow]
    parse_errors: list[ParseIssue] = field(default_factory=list)


@dataclass(slots=True)
class Eprj3ProjectData:
    """解析后的嘉立创 EDA 专业版 .eprj3 纯文本工程元数据。"""

    root: Path
    project_file: Path
    name: str
    format_type: str
    sheets: list[str]
    pcbs: list[str]
    missing_sheet_files: list[str]
    pcb_has_content: dict[str, bool]


@dataclass(slots=True)
class FirmwareConfigData:
    """解析后的 Betaflight config.h 固件配置摘要。"""

    source: Path
    defines: dict[str, str]            # 宏名 -> 值（无值宏为空字符串）
    timer_pin_map: list[tuple[int, str, int, int]]  # (index, gpio, occurrence, dma_opt)
    dma_options: dict[str, int]        # 如 {"SPI1_RX_DMA_OPT": 1, ...}
    define_lines: dict[str, int] = field(default_factory=dict)
    value_spans: dict[str, tuple[int, int]] = field(default_factory=dict)
    unsafe_macros: set[str] = field(default_factory=set)
    parse_errors: list[ParseIssue] = field(default_factory=list)
    has_active_include: bool = False


@dataclass(slots=True)
class Finding:
    """单条审计结果（同时面向人类阅读与 AI Agent 自动修复）。"""

    rule_id: str
    auditor: str
    severity: Severity
    title: str
    detail: str
    targets: list[str] = field(default_factory=list)
    suggestion: str = ""
    waived: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "auditor": self.auditor,
            "severity": self.severity.value,
            "title": self.title,
            "detail": self.detail,
            "targets": self.targets,
            "suggestion": self.suggestion,
            "waived": self.waived,
        }


@dataclass(slots=True)
class AuditContext:
    """一次完整审计运行的共享上下文。"""

    spec_path: Path
    spec: dict[str, Any]
    netlist: NetlistData | None = None
    bom: BomData | None = None
    eprj3: Eprj3ProjectData | None = None
    firmware: FirmwareConfigData | None = None
    online: bool = False
    chip_card_policy: str = "auto"
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AuditReport:
    """一次闭环检查的最终输出报告。"""

    board_name: str
    revision: str
    spec_path: Path
    findings: list[Finding]
    metrics: dict[str, Any]
    executed_auditors: list[str]

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.ERROR and not f.waived)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.WARNING and not f.waived)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.INFO or f.waived)

    @property
    def passed(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": {
                "name": self.board_name,
                "revision": self.revision,
                "spec_path": str(self.spec_path),
            },
            "status": "PASS" if self.passed else "FAIL",
            "summary": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
                "executed_auditors": self.executed_auditors,
            },
            "metrics": self.metrics,
            "findings": [f.to_dict() for f in self.findings],
            "next_actions": [
                {
                    "rule_id": f.rule_id,
                    "severity": f.severity.value,
                    "targets": f.targets,
                    "suggestion": f.suggestion,
                }
                for f in self.findings
                if f.severity in (Severity.ERROR, Severity.WARNING) and not f.waived and f.suggestion
            ],
        }
