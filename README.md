# Spec2Board-Loop

基于嘉立创 EDA 专业版（EasyEDA Pro）的 AI 辅助硬件设计与验证闭环项目，记录从硬件需求规格、器件选型、原理图绘制、网表/BOM/固件自动化审计，到 AI 修复闭环的完整工程实践。

## 核心工作原理

```text
  spec.toml (设计任务书 & 安全红线)
       │
       ▼
  spec2board/parsers/    ──▶ 统一数据模型 (models.py)
  (网表 / BOM / .eprj3 / config.h)
       │
       ▼
  spec2board/auditors/   ──▶ 可插拔规则体检
  (连通性 · BOM成本 · 工程 · 软硬对账 · 供应链 · PCB预留)
       │
       ▼
  spec2board/reporter.py ──▶ Markdown 人工报告 + JSON next_actions (喂回 AI Agent 自动修复)
```

- **零外部依赖**：基于 Python 3.11+ 标准库编写，无需 `pip install` 第三方包即可直接运行。
- **声明式规则**：换一块新板子时无需改工具源码，只需用 `init-spec` 生成一份新的 `spec.toml`。

## 快速上手

在仓库根目录运行（Windows 若系统未配置 `python` 环境变量，可替换为完整 `python.exe` 路径）：

```bash
# 1. 运行 STM32H743 飞控 Rev1 离线全链路体检（输出中文 Markdown 报告）
python -m spec2board check cases/h743-fpv-fc/spec.toml

# 2. 输出供 AI Agent 自动修复闭环消费的 JSON 报告
python -m spec2board check cases/h743-fpv-fc/spec.toml --format json --out report.json

# 3. 启用立创商城实时库存与单价联网检查
python -m spec2board check cases/h743-fpv-fc/spec.toml --online

# 4. 为新板卡一键生成 spec.toml 规格模板
python -m spec2board init-spec cases/my-board/spec.toml --name MyBoard

# 5. 运行自动化回归与故障注入测试
python -m unittest discover -s tests -v
```

## 仓库结构

```text
Spec2Board-Loop/
├── pyproject.toml                   # Python 包配置（零第三方依赖）
├── README.md                        # 项目总览与运行指南
├── spec2board/                      # 核心验证与闭环工具链
│   ├── models.py                    # 统一数据模型（元件、网表、BOM、Finding 报告）
│   ├── spec.py                      # spec.toml 规格加载器
│   ├── parsers/                     # 解析器层（Protel 网表 / UTF-16 BOM / .eprj3 / Betaflight config.h）
│   ├── auditors/                    # 可插拔审计器（连通性、BOM/成本、工程/特批、软硬对账、供应链、PCB 占位）
│   ├── engine.py                    # 编排引擎
│   ├── reporter.py                  # Markdown / JSON 双格式报告器
│   └── cli.py                       # 命令行入口（check / summary / init-spec）
├── tests/                           # 回归测试与故障注入测试
└── cases/
    └── h743-fpv-fc/                 # 实战案例 1：STM32H743 4-6S FPV 飞控（Betaflight 4.5.4）
        ├── spec.toml                # 飞控 Rev1 声明式规格契约与安全红线
        ├── README.md                # 飞控硬件规格、设计亮点与待验证清单
        ├── docs/                    # 架构规划、功耗预算、引脚/DMA 核查、ECO 变更与 20x20 衍生草案
        ├── eda_project/             # 嘉立创 EDA 专业版 .eprj3 纯文本工程源文件
        ├── outputs/rev1/            # Rev1 原理图 PDF、网表、BOM 与 5 页 300dpi 核查图
        ├── firmware/                # Betaflight 4.5.4 Plan B1 目标配置文件与源码核查报告
        └── verification/            # 早期 Rev1 专用校验脚本（留作演进对照）
```

## 后续路线

1. 完成 `cases/h743-fpv-fc` 的 36×36 mm 6 层 PCB 布局布线，并激活 `spec2board/auditors/pcb_stub.py` 的外形、安装孔禁布区与元件面积占比实测规则。
2. 用 `spec2board init-spec` 启动 20×20 mm Mini 衍生版飞控的规格驱动设计。
3. 补齐与嘉立创 EDA MCP（`easyeda-gateway`）联动的自动修复闭环示例脚本。
