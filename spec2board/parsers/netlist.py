"""EasyEDA Pro 导出的 PROTEL NETLIST 2.0 网表解析器。"""

from __future__ import annotations

from pathlib import Path

from ..models import Component, NetlistData, ParseIssue


def _as_bool(value: str | None, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"yes", "true", "1"}


def parse_protel_netlist(path: str | Path) -> NetlistData:
    file_path = Path(path).resolve()
    lines = [line.strip() for line in file_path.read_text(encoding="utf-8-sig").splitlines()]
    data = NetlistData(file_path, "PROTEL NETLIST 2.0", {}, {}, {})
    errors = data.parse_errors
    if not lines or lines[0] != data.format_name:
        errors.append(ParseIssue("INVALID_HEADER", 1, "缺少 PROTEL NETLIST 2.0 文件头"))
        return data

    idx = 1
    delimiters = {"[", "]", "(", ")"}
    while idx < len(lines):
        token = lines[idx]
        idx += 1
        if token not in {"[", "("}:
            if token in delimiters:
                errors.append(ParseIssue("UNEXPECTED_CLOSE", idx, f"多余结束符 {token}"))
            continue
        start = idx
        close = "]" if token == "[" else ")"
        while idx < len(lines) and lines[idx] not in delimiters:
            idx += 1
        block = lines[start:idx]
        if idx == len(lines) or lines[idx] != close:
            errors.append(ParseIssue("UNCLOSED_BLOCK", start, f"{token} 块缺少结束符 {close}"))
        else:
            idx += 1

        if token == "[":
            attrs = dict(zip(block[::2], block[1::2]))
            ref = attrs.get("DESIGNATOR") or attrs.get("Designator", "")
            if not ref:
                errors.append(ParseIssue("EMPTY_DESIGNATOR", start, "元件缺少位号"))
            elif ref in data.components:
                errors.append(ParseIssue("DUPLICATE_DESIGNATOR", start, f"重复位号 {ref}", [ref]))
            else:
                data.components[ref] = Component(
                    designator=ref,
                    footprint=attrs.get("FOOTPRINT", ""),
                    part_type=attrs.get("PARTTYPE", ""),
                    value=attrs.get("Value") or attrs.get("Name", ""),
                    manufacturer=attrs.get("Manufacturer", ""),
                    manufacturer_part=attrs.get("Manufacturer Part", ""),
                    supplier=attrs.get("Supplier", ""),
                    supplier_part=attrs.get("Supplier Part", ""),
                    jlc_part_class=attrs.get("JLCPCB Part Class", ""),
                    add_into_bom=_as_bool(attrs.get("Add into BOM")),
                    convert_to_pcb=_as_bool(attrs.get("Convert to PCB")),
                    raw_attrs=attrs,
                )
            continue

        if not block or not block[0]:
            errors.append(ParseIssue("EMPTY_NET_NAME", start, "网络名为空"))
            continue
        net = block[0]
        if net in data.nets:
            errors.append(ParseIssue("DUPLICATE_NET", start, f"重复网络名 {net}", [net]))
        endpoints = data.nets.setdefault(net, [])
        seen = set(endpoints)
        for line_no, line in enumerate(block[1:], start + 2):
            if not line:
                continue
            parts = line.split()
            pin = parts[0]
            if pin in seen:
                errors.append(ParseIssue("DUPLICATE_ENDPOINT", line_no, f"{net} 重复端点 {pin}", [pin, net]))
                continue
            seen.add(pin)
            endpoints.append(pin)
            if len(parts) > 1:
                data.pin_labels.setdefault(pin, parts[1])
            previous = data.pin_to_net.setdefault(pin, net)
            if previous != net:
                errors.append(ParseIssue("PIN_MULTIPLE_NETS", line_no,
                                         f"{pin} 同时连接 {previous} 和 {net}", [pin, previous, net]))
    return data
