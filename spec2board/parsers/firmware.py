"""Betaflight 目标配置头文件（config.h）轻量静态解析器。"""

from __future__ import annotations

from pathlib import Path
import re

from ..models import FirmwareConfigData

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"//[^\n]*")
_DEFINE_RE = re.compile(r"^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(.*))?$")
_TIMER_MAP_RE = re.compile(
    r"TIMER_PIN_MAP\s*\(\s*(\d+)\s*,\s*([A-Z]+\d+)\s*,\s*(\d+)\s*,\s*(-?\d+)\s*\)"
)


def parse_betaflight_config(path: str | Path) -> FirmwareConfigData:
    """解析 Betaflight config.h 中的 #define 宏、TIMER_PIN_MAP 和 DMA 通道配置。"""
    file_path = Path(path).resolve()
    text = file_path.read_text(encoding="utf-8-sig")

    # 去除注释并合并反斜杠续行（例如多行 TIMER_PIN_MAPPING）
    text = _BLOCK_COMMENT_RE.sub("", text)
    text = _LINE_COMMENT_RE.sub("", text)
    text = re.sub(r"\\\r?\n", " ", text)

    defines: dict[str, str] = {}
    dma_options: dict[str, int] = {}

    for line in text.splitlines():
        m = _DEFINE_RE.match(line)
        if not m:
            continue
        name = m.group(1)
        val = (m.group(2) or "").strip()
        defines[name] = val
        if name.endswith("_DMA_OPT"):
            try:
                dma_options[name] = int(val)
            except ValueError:
                pass

    timer_pin_map: list[tuple[int, str, int, int]] = []
    mapping_body = defines.get("TIMER_PIN_MAPPING", "")
    for m in _TIMER_MAP_RE.finditer(mapping_body):
        timer_pin_map.append((int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))))

    return FirmwareConfigData(
        source=file_path,
        defines=defines,
        timer_pin_map=timer_pin_map,
        dma_options=dma_options,
    )
