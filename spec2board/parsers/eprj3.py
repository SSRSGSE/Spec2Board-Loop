"""嘉立创 EDA 专业版 .eprj3 纯文本工程目录解析器。"""

from __future__ import annotations

import json
from pathlib import Path

from ..models import Eprj3ProjectData


class Eprj3ParseError(ValueError):
    """无法识别 .eprj3 工程目录或索引文件。"""


def parse_eprj3(project_dir: str | Path) -> Eprj3ProjectData:
    """读取 .eprj3 工程根目录，核对图页与 PCB 源码文件是否存在。"""
    root = Path(project_dir).resolve()
    if root.is_file() and root.suffix == ".eprj3":
        project_file = root
        root = root.parent
    else:
        candidates = sorted(root.glob("*.eprj3"))
        if not candidates:
            raise Eprj3ParseError(f"目录中未找到 .eprj3 索引文件: {root}")
        project_file = candidates[0]

    meta = json.loads(project_file.read_text(encoding="utf-8"))
    profile = meta.get("profile") or {}
    schematics = profile.get("schematics") or {}
    sheets_meta = profile.get("sheets") or {}
    pcbs_meta = profile.get("pcbs") or {}

    sch_name_by_uuid = {
        uid: info.get("name", "Schematic1")
        for uid, info in schematics.items()
        if isinstance(info, dict)
    }

    ordered_sheets = sorted(
        (info for info in sheets_meta.values() if isinstance(info, dict)),
        key=lambda item: item.get("zIndex") or 0,
    )
    sheets: list[str] = []
    missing_sheet_files: list[str] = []
    for info in ordered_sheets:
        title = info.get("title", "")
        sch_name = sch_name_by_uuid.get(info.get("schematic_uuid", ""), "Schematic1")
        rel = f"sch/{sch_name}/{title}.esch2"
        sheets.append(title)
        if not (root / rel).is_file():
            missing_sheet_files.append(rel)

    pcbs: list[str] = []
    pcb_has_content: dict[str, bool] = {}
    for info in pcbs_meta.values():
        if not isinstance(info, dict):
            continue
        title = info.get("title", "")
        pcbs.append(title)
        pcb_file = root / "pcb" / f"{title}.epcb2"
        # 空板通常只有 DOCHEAD/META 两行（< 1 KB），放置元件或走线后会明显增大
        pcb_has_content[title] = pcb_file.is_file() and pcb_file.stat().st_size > 1024

    return Eprj3ProjectData(
        root=root,
        project_file=project_file,
        name=meta.get("name", root.name),
        format_type=meta.get("format", "folder"),
        sheets=sheets,
        pcbs=pcbs,
        missing_sheet_files=missing_sheet_files,
        pcb_has_content=pcb_has_content,
    )
