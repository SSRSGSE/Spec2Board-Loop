"""芯片红线卡片（Chip Card）缓存、检索与按需从数据手册抽取草稿。

工作流程：
1. 优先查本地卡片目录（先查 case 目录下 chips/，再查仓库根目录 chips/）；
2. 若未命中且启用按需联网（`fetch_and_create_card`），优先用网表自带的 Datasheet URL
   或 LCSC API 定位 PDF，下载到 `.spec2board_cache/datasheets/`，若环境装有 `pypdf`
   则自动扫描绝对最大额定值线索并生成一张 `verified = false` 的卡片；
3. 卡片默认在 `auto` 策略下无需人工转正即可生效；仅当用户主动开启 `--strict-cards`
   时才要求将 `verified` 改为 `true`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import tomllib
import urllib.error
import urllib.request

from .atomic import atomic_write
from .models import Component

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_ABS_MAX_V_RE = re.compile(
    r"(?:absolute maximum|supply voltage|input voltage|v(?:in|dd|bat|cc))\D{0,40}?(\d+(?:\.\d+)?)\s*V\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ChipPinLimit:
    """芯片单个引脚（或一组同类引脚）的物理红线。"""

    pins: list[str]                    # 如 ["6"] 或 ["10", "19", "26"]
    name: str
    max_v: float | None = None
    min_v: float | None = None
    must_be_ground: bool = False
    required_connected: bool = False
    role: str = ""
    must_not_be_ground: bool = False
    five_v_tolerant: bool | None = None
    page: str = ""
    note: str = ""


@dataclass(slots=True)
class ChipCard:
    """单颗芯片的物理红线卡片。"""

    part: str
    package: str
    verified: bool
    source: str
    card_path: Path
    aliases: list[str] = field(default_factory=list)
    abs_max_v: float | None = None
    abs_max_v_applies_all_pins: bool = False
    voltage_hints: list[float] = field(default_factory=list)
    pin_limits: list[ChipPinLimit] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def sanitize_part_name(part: str) -> str:
    return _SAFE_NAME_RE.sub("_", part.strip()).strip("_") or "UNKNOWN_CHIP"


def discover_chip_dirs(spec_path: Path | None = None) -> list[Path]:
    """返回芯片卡片检索目录列表（优先级：case 本地 chips/ -> 仓库根 chips/）。"""
    dirs: list[Path] = []
    if spec_path is not None:
        local_chips = spec_path.resolve().parent / "chips"
        if local_chips.is_dir():
            dirs.append(local_chips)
    repo_chips = Path(__file__).resolve().parents[1] / "chips"
    if repo_chips.is_dir() and repo_chips not in dirs:
        dirs.append(repo_chips)
    return dirs


def finite_voltage(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _validate_card(data: dict) -> None:
    chip = data.get("chip")
    if not isinstance(chip, dict) or not isinstance(chip.get("part"), str) or not chip["part"].strip():
        raise ValueError("必须声明非空字符串 chip.part")
    limits = data.get("pins", [])
    if not isinstance(limits, list) or not all(isinstance(item, dict) for item in limits):
        raise ValueError("pins 必须为 [[pins]] 表数组")
    for key in ("aliases", "notes", "voltage_hints"):
        values = chip.get(key, [])
        if not isinstance(values, list) or any(
            not (finite_voltage(v) if key == "voltage_hints" else isinstance(v, str)) for v in values
        ):
            raise ValueError(f"chip.{key} 数组或元素类型错误")
    for table in [chip, *limits]:
        for key in ("verified", "abs_max_v_applies_all_pins", "must_be_ground", "required_connected", "must_not_be_ground", "five_v_tolerant"):
            if key in table and type(table[key]) is not bool:
                raise ValueError(f"{key} 必须是布尔值")
        for key in ("min_v", "max_v", "abs_max_v"):
            if key in table and not finite_voltage(table[key]):
                raise ValueError(f"{key} 必须是有限数值")
        if table.get("min_v", -math.inf) > table.get("max_v", math.inf):
            raise ValueError("min_v 不能大于 max_v")
        for key in ("name", "source", "package", "note", "page", "role"):
            if key in table and not isinstance(table[key], str):
                raise ValueError(f"{key} 必须是字符串")
    for item in limits:
        pins = item.get("pins", [item.get("pin")])
        if not isinstance(pins, list) or not pins or any(
            type(pin) not in (str, int) or not str(pin).strip() or str(pin).strip() != str(pin) for pin in pins
        ):
            raise ValueError("pins 必须为非空引脚编号数组")


def load_chip_card(path: Path) -> ChipCard:
    """从单个 .toml 卡片文件加载 ChipCard。"""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        _validate_card(data)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    chip = data["chip"]
    part = str(chip.get("part") or path.stem)
    pin_limits: list[ChipPinLimit] = []
    for item in data.get("pins") or []:
        raw_pins = item.get("pins")
        if raw_pins is None and item.get("pin") is not None:
            raw_pins = [str(item["pin"])]
        pins = [str(p) for p in (raw_pins or [])]
        pin_limits.append(
            ChipPinLimit(
                pins=pins,
                name=str(item.get("name", "")),
                max_v=float(item["max_v"]) if item.get("max_v") is not None else None,
                min_v=float(item["min_v"]) if item.get("min_v") is not None else None,
                must_be_ground=bool(item.get("must_be_ground", False)),
                required_connected=item.get("required_connected") is True,
                role=item.get("role", ""),
                must_not_be_ground=item.get("must_not_be_ground", False),
                five_v_tolerant=item.get("five_v_tolerant"),
                page=str(item.get("page", "")),
                note=str(item.get("note", "")),
            )
        )

    return ChipCard(
        part=part,
        package=str(chip.get("package", "")),
        verified=bool(chip.get("verified", False)),
        source=str(chip.get("source", "")),
        card_path=path.resolve(),
        aliases=[str(a) for a in (chip.get("aliases") or [])],
        abs_max_v=float(chip["abs_max_v"]) if chip.get("abs_max_v") is not None else None,
        abs_max_v_applies_all_pins=chip.get("abs_max_v_applies_all_pins") is True,
        voltage_hints=[float(v) for v in chip.get("voltage_hints", [])],
        pin_limits=pin_limits,
        notes=[str(n) for n in (chip.get("notes") or [])],
    )


def load_chip_library(spec_path: Path | None = None) -> dict[str, ChipCard]:
    """加载所有可用芯片卡片，按标准型号和别名（均大写）建立索引。"""
    index: dict[str, ChipCard] = {}
    for directory in reversed(discover_chip_dirs(spec_path)):
        for toml_file in sorted(directory.glob("*.toml")):
            card = load_chip_card(toml_file)
            keys = [card.part, *card.aliases]
            for key in keys:
                if key:
                    index[key.upper()] = card
    return index


def resolve_datasheet_url(component: Component) -> str:
    """优先取网表自带的 Datasheet URL，否则按 LCSC C 码查询官方 PDF 地址。"""
    ds = (component.raw_attrs.get("Datasheet") or "").strip()
    if ds.startswith(("http://", "https://")) and ".pdf" in ds.lower():
        return ds
    code = component.supplier_part.strip()
    if code.startswith("C") and code[1:].isdigit():
        api_url = f"https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={code}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }
        try:
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            pdf_url = ((data.get("result") or {}).get("pdfUrl") or "").strip()
            if pdf_url.startswith(("http://", "https://")):
                return pdf_url
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
    return ""


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _extract_pdf_hints(pdf_path: Path) -> tuple[float | None, list[str]]:
    """若本机装有 pypdf，从手册前几页粗提电压上限线索与对应页码。"""
    try:
        import pypdf  # type: ignore
    except ImportError:
        return None, ["本机未安装 pypdf，仅记录 PDF 路径；可由 AI/人工补充引脚红线。"]

    try:
        reader = pypdf.PdfReader(str(pdf_path))
    except Exception as exc:
        return None, [f"PDF 解析失败（{exc}），请人工核对原手册。"]

    voltages: list[tuple[float, int]] = []
    max_pages = min(len(reader.pages), 12)
    for page_idx in range(max_pages):
        text = reader.pages[page_idx].extract_text() or ""
        for m in _ABS_MAX_V_RE.finditer(text):
            val = float(m.group(1))
            if 1.5 <= val <= 120.0:
                voltages.append((val, page_idx + 1))

    if not voltages:
        return None, [f"已扫描前 {max_pages} 页，未自动匹配到明确绝对最大电压值，建议补充 [[pins]]。"]

    # 取常见最大电压线索并记录首次出现的页码
    top_v, first_page = max(voltages, key=lambda item: item[0])
    return top_v, [f"从手册第 {first_page} 页自动提取到参考电压线索约 {top_v}V（请结合具体引脚核对）。"]


def fetch_and_create_card(
    component: Component,
    *,
    chips_dir: Path,
    cache_dir: Path,
) -> tuple[ChipCard | None, str]:
    """按需下载芯片手册 PDF 并生成默认可用的芯片卡片（verified = false）。"""
    part = (component.manufacturer_part or component.part_type or component.designator).strip()
    safe_name = sanitize_part_name(part)
    chips_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    url = resolve_datasheet_url(component)
    if not url:
        return None, f"{part} 未在网表或 LCSC 中找到可用手册链接"

    pdf_path = cache_dir / f"{safe_name}.pdf"
    cached = pdf_path.read_bytes() if pdf_path.is_file() else b""
    if not (cached.startswith(b"%PDF-") and b"%%EOF" in cached[-1024:]):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read()
            if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-1024:]:
                return None, f"下载 {part} 手册失败：响应不是完整 PDF"
            atomic_write(pdf_path, raw)
        except (OSError, ValueError) as exc:
            return None, f"下载 {part} 手册失败: {exc}"

    hint, notes = _extract_pdf_hints(pdf_path)
    card_path = chips_dir / f"{safe_name}.toml"
    lines = [
        "# 手册草稿：电压线索不作阻断依据，请按引脚补充红线。",
        "[chip]",
        f"part = {_toml_string(part)}",
        f"package = {_toml_string(component.footprint)}",
        "verified = false",
        f"source = {_toml_string(url)}",
        f"lcsc_part = {_toml_string(component.supplier_part)}",
        f"voltage_hints = {[] if hint is None else [hint]}",
        "notes = [" + ", ".join(_toml_string(note) for note in notes) + "]",
    ]
    lines.append("")
    lines.append("# 按需补充具体引脚物理红线示例：")
    lines.append("# [[pins]]")
    lines.append('# pins = ["1"]')
    lines.append('# name = "VDD"')
    lines.append("# max_v = 3.6")
    lines.append('# page = "p.1"')
    lines.append('# note = "绝对最大额定值"')
    lines.append("")

    text = "\n".join(lines)
    _validate_card(tomllib.loads(text))
    atomic_write(card_path, text.encode("utf-8"))
    return load_chip_card(card_path), f"已生成卡片 {card_path.name}（PDF 已缓存）"
