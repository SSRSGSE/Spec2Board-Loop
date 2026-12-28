"""EasyEDA Pro BOM 表解析器（自动兼容 UTF-16 LE TSV 与 UTF-8 CSV/TSV）。"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ..models import BomData, BomRow, ParseIssue


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def parse_bom(path: str | Path) -> BomData:
    """解析 BOM 文件，生成按行列表和按位号索引的映射。"""
    file_path = Path(path).resolve()
    text = _read_text_auto(file_path)
    first_line = text.splitlines()[0] if text else ""
    delimiter = "\t" if "\t" in first_line else ","

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    rows: list[BomRow] = []
    by_designator: dict[str, BomRow] = {}
    errors: list[ParseIssue] = []

    for rec in reader:
        designator_cell = (rec.get("Designator") or "").strip()
        designators = [item.strip() for item in designator_cell.split(",") if item.strip()]
        qty_str = (rec.get("Quantity") or "").strip()
        if not qty_str.isdecimal() or int(qty_str) <= 0:
            errors.append(ParseIssue("INVALID_QUANTITY", reader.line_num,
                                     f"Quantity={qty_str!r} 不是正整数", designators))
            quantity = 0
        else:
            quantity = int(qty_str)

        row = BomRow(
            row_no=(rec.get("No.") or "").strip(),
            quantity=quantity,
            designators=designators,
            footprint=(rec.get("Footprint") or "").strip(),
            value=(rec.get("Value") or "").strip(),
            comment=(rec.get("Comment") or "").strip(),
            manufacturer_part=(rec.get("Manufacturer Part") or "").strip(),
            manufacturer=(rec.get("Manufacturer") or "").strip(),
            supplier_part=(rec.get("Supplier Part") or "").strip(),
            supplier=(rec.get("Supplier") or "").strip(),
        )
        rows.append(row)
        for ref in designators:
            by_designator[ref] = row

    return BomData(source=file_path, rows=rows, by_designator=by_designator, parse_errors=errors)
