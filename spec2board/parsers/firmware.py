"""Betaflight 配置头文件的静态子集；仅为单行、无歧义的对象宏提供补丁位置。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from ..models import FirmwareConfigData, ParseIssue

_TOKEN = re.compile(r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|//[^\n]*|/\*.*?(?:\*/|\Z)''', re.S)
_DIRECTIVE = re.compile(r"^[ \t\f\v]*#[ \t\f\v]*(\w+)\b[ \t\f\v]*(.*)$")
_IDENTIFIER = re.compile(r"\b[A-Za-z_]\w*\b", re.ASCII)
_MACRO = re.compile(r"([A-Za-z_]\w*)(.*)$", re.ASCII)
_TIMER = re.compile(r"TIMER_PIN_MAP\s*\(\s*(\d+)\s*,\s*([A-Z]+\d+)\s*,\s*(\d+)\s*,\s*(\(*\s*[+-]?[\w]+\s*\)*)\s*\)")


@dataclass
class _Branch:
    parent: bool
    taken: bool
    seen_else: bool = False


def decode_firmware(raw: bytes) -> tuple[str, str]:
    for marker, encoding in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(marker):
            try:
                return raw.decode(encoding), encoding
            except UnicodeDecodeError as exc:
                # 截断或损坏的 UTF-16 必须作为结构化解析失败上报，而不是让调用方崩溃。
                raise ValueError(f"固件不是完整的 UTF-16 文本（疑似截断或损坏）: {exc}") from exc
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        # 旧编码注释按字节往返，不猜测代码页。
        return raw.decode("latin-1"), "latin-1"


def _integer(value: str) -> int:
    while value.startswith("(") and value.endswith(")"):
        value = value[1:-1].strip()
    if not re.fullmatch(r"[+-]?(?:0[xX][0-9a-fA-F]+|0[0-7]*|[1-9][0-9]*)", value):
        raise ValueError(value)
    base = 8 if re.fullmatch(r"[+-]?0[0-7]+", value) else 0
    return int(value, base)


def _condition(op: str, arg: str, defines: dict[str, str]) -> bool:
    if op in {"ifdef", "ifndef"}:
        if not _IDENTIFIER.fullmatch(arg):
            raise ValueError(arg)
        return (arg in defines) == (op == "ifdef")
    defined = re.fullmatch(r"(!?)\s*defined\b\s*(?:\(\s*([A-Za-z_]\w*)\s*\)|([A-Za-z_]\w*))", arg, re.ASCII)
    if defined:
        return ((defined[2] or defined[3]) in defines) != bool(defined[1])
    return bool(_integer(defines.get(arg, arg)))


def _logical_lines(text: str, errors: list[ParseIssue]):
    if text.startswith("\ufeff"):
        text = " " + text[1:]
    parts, positions = [], []
    pending = ""
    start = 1
    for number, line in enumerate(re.split(r"\r\n|\n|\r", text), 1):
        if line.endswith("\\"):
            pending += line[:-1]
            continue
        parts.append(pending + line)
        positions.append((start, start != number))
        pending = ""
        start = number + 1
    if start <= number:
        errors.append(ParseIssue("CONTINUATION", start, "文件末尾存在未完成的续行"))

    def mask(match: re.Match) -> str:
        token = match[0]
        if not token.startswith("/"):
            return token
        if token.startswith("/*") and not token.endswith("*/"):
            errors.append(ParseIssue("COMMENT", positions[match.string.count("\n", 0, match.start())][0], "未闭合块注释"))
        return re.sub(r"[^\n]", " ", token)

    masked = _TOKEN.sub(mask, "\n".join(parts))
    for (line_no, multiline), original, line in zip(positions, parts, masked.split("\n")):
        yield line_no, multiline, original, line


def parse_firmware_text(text: str, source: Path) -> FirmwareConfigData:
    fw = FirmwareConfigData(source, {}, [], {})
    stack: list[_Branch] = []
    active = True
    seen: set[str] = set()
    known_since_include: set[str] = set()
    for line_no, multiline, original, line in _logical_lines(text, fw.parse_errors):
        directive = _DIRECTIVE.match(line)
        if not directive:
            continue
        op, body = directive.groups()
        arg = body.strip()
        if op in {"if", "ifdef", "ifndef", "elif", "else", "endif"}:
            # 即使分支未被求值，修改或补入条件宏也可能改变编译结果。
            names = set(_IDENTIFIER.findall(arg))
            if op in {"if", "elif"}:
                names.discard("defined")
            if op not in {"else", "endif"}:
                fw.unsafe_macros.update(names)
            if op in {"if", "ifdef", "ifndef"}:
                stack.append(_Branch(active, False))
            elif not stack or (op != "endif" and stack[-1].seen_else):
                fw.parse_errors.append(ParseIssue("CONDITION", line_no, f"意外的 #{op}"))
                continue
            if op == "endif":
                active = stack.pop().parent
                continue
            branch = stack[-1]
            branch.seen_else = op == "else"
            active = branch.parent and not branch.taken
            if active and op != "else":
                try:
                    if fw.has_active_include and not names.issubset(known_since_include):
                        raise ValueError(arg)
                    active = _condition(op, arg, fw.defines)
                except ValueError:
                    fw.parse_errors.append(ParseIssue("CONDITION", line_no, f"无法静态判定 #{op} {arg}", sorted(names)))
                    active = False
                    branch.taken = True
            branch.taken |= active
            continue

        if active and op == "include":
            fw.has_active_include = True
            known_since_include.clear()
        if active and op == "error":
            fw.parse_errors.append(ParseIssue("ERROR", line_no, f"活动 #error {arg}".rstrip()))
        if op not in {"define", "undef"}:
            continue
        match = _MACRO.fullmatch(body)
        if not match:
            if active:
                fw.parse_errors.append(ParseIssue("MACRO", line_no, f"无效 #{op}"))
            continue
        name, rest = match.groups()
        if stack or name in seen or op == "undef" or multiline or rest.startswith("("):
            fw.unsafe_macros.add(name)
        seen.add(name)
        if not active:
            continue
        if fw.has_active_include:
            known_since_include.add(name)
        if op == "undef":
            fw.defines.pop(name, None)
            fw.define_lines.pop(name, None)
            fw.value_spans.pop(name, None)
            continue
        value = rest.strip()
        if name in fw.defines and fw.defines[name] != value:
            fw.parse_errors.append(ParseIssue("REDEFINITION", line_no, f"{name} 活动定义冲突", [name]))
        anchor = directive.start(2) + match.end(1)
        left = anchor + (len(rest) - len(rest.lstrip()) if value else 0)
        right = left + len(value)
        if original[left:right] != value:
            fw.unsafe_macros.add(name)
        fw.defines[name] = value
        fw.define_lines[name] = line_no
        fw.value_spans[name] = left, right
    if stack:
        fw.parse_errors.append(ParseIssue("CONDITION", line_no, "条件编译缺少 #endif"))

    for name, value in fw.defines.items():
        if name.endswith("_DMA_OPT"):
            try:
                fw.dma_options[name] = _integer(value)
            except ValueError:
                fw.parse_errors.append(ParseIssue("DMA_EXPRESSION", fw.define_lines[name],
                                                  f"无法解析 {name}={value!r}", [name]))
    mapping = fw.defines.get("TIMER_PIN_MAPPING", "")
    pos = 0
    for entry in _TIMER.finditer(mapping):
        if mapping[pos:entry.start()].strip(" ,\t\f\v"):
            break
        index, gpio, occurrence, option = entry.groups()
        try:
            row = int(index), gpio, int(occurrence), _integer(option.strip())
        except ValueError:
            break
        fw.timer_pin_map.append(row)
        pos = entry.end()
    if mapping[pos:].strip(" ,\t\f\v"):
        fw.parse_errors.append(ParseIssue("TIMER_MAPPING", fw.define_lines["TIMER_PIN_MAPPING"],
                                          "无法完整解析 TIMER_PIN_MAPPING", ["TIMER_PIN_MAPPING"]))
    return fw


def parse_betaflight_config(path: str | Path) -> FirmwareConfigData:
    source = Path(path).resolve()
    text, _ = decode_firmware(source.read_bytes())
    return parse_firmware_text(text, source)
