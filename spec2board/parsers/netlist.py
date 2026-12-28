"""EasyEDA Pro 导出的 PROTEL NETLIST 2.0 网表解析器。"""

from __future__ import annotations

from pathlib import Path

from ..models import Component, NetlistData


class NetlistParseError(ValueError):
    """网表格式无法解析。"""


def _as_bool(value: str | None, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"yes", "true", "1"}


def parse_protel_netlist(path: str | Path) -> NetlistData:
    """解析 PROTEL NETLIST 2.0 文件，提取所有元器件属性与网络连接关系。"""
    file_path = Path(path).resolve()
    raw_lines = file_path.read_text(encoding="utf-8-sig").splitlines()
    if not raw_lines or raw_lines[0].strip() != "PROTEL NETLIST 2.0":
        raise NetlistParseError(f"不是有效的 PROTEL NETLIST 2.0 文件: {file_path}")

    components: dict[str, Component] = {}
    nets: dict[str, list[str]] = {}
    pin_to_net: dict[str, str] = {}

    idx = 1
    total = len(raw_lines)
    while idx < total:
        token = raw_lines[idx].strip()
        if token == "[":
            idx += 1
            attrs: dict[str, str] = {}
            while idx < total and raw_lines[idx].strip() != "]":
                key = raw_lines[idx].strip()
                idx += 1
                if idx >= total:
                    break
                val = raw_lines[idx].strip()
                idx += 1
                if key:
                    attrs[key] = val
            designator = attrs.get("DESIGNATOR") or attrs.get("Designator", "")
            if designator:
                components[designator] = Component(
                    designator=designator,
                    footprint=attrs.get("FOOTPRINT", ""),
                    part_type=attrs.get("PARTTYPE", ""),
                    value=attrs.get("Value") or attrs.get("Name", ""),
                    manufacturer=attrs.get("Manufacturer", ""),
                    manufacturer_part=attrs.get("Manufacturer Part", ""),
                    supplier=attrs.get("Supplier", ""),
                    supplier_part=attrs.get("Supplier Part", ""),
                    jlc_part_class=attrs.get("JLCPCB Part Class", ""),
                    add_into_bom=_as_bool(attrs.get("Add into BOM"), default=True),
                    convert_to_pcb=_as_bool(attrs.get("Convert to PCB"), default=True),
                    raw_attrs=attrs,
                )
        elif token == "(":
            idx += 1
            if idx >= total:
                break
            net_name = raw_lines[idx].strip()
            idx += 1
            endpoints: list[str] = []
            while idx < total and raw_lines[idx].strip() != ")":
                line = raw_lines[idx].strip()
                if line:
                    pin = line.split()[0]
                    endpoints.append(pin)
                    pin_to_net[pin] = net_name
                idx += 1
            nets[net_name] = endpoints
        idx += 1

    return NetlistData(
        source=file_path,
        format_name="PROTEL NETLIST 2.0",
        components=components,
        nets=nets,
        pin_to_net=pin_to_net,
    )
