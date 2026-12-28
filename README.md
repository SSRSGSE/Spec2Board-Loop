# Spec2Board-Loop

基于嘉立创 EDA 专业版（EasyEDA Pro）的 AI 辅助硬件设计与验证闭环项目，记录从硬件需求规格、器件选型、原理图绘制、任务书自检、网表/BOM/固件自动化审计，到 AI 修复闭环的完整工程实践。

## 核心工作原理

```text
  spec.toml (设计任务书 & 电源轨)  ◀──▶  chips/*.toml (芯片红线卡片 · 本地缓存/按需拉取)
       │                                      │
       ▼                                      ▼
  spec2board/parsers/    ──▶  spec_lint (先审任务书自身 + 芯片耐压/接地红线)
  (网表 / BOM / .eprj3 / config.h)            │
       │                                      ▼
       └──────────────────▶  spec2board/auditors/ (连通性 · BOM成本 · 工程 · 软硬对账 · 供应链 · PCB预留)
                                              │
                                              ▼
                             spec2board/reporter.py ──▶ Markdown 人工报告 + JSON next_actions (喂回 AI 闭环)
```

- **零外部依赖**：基于 Python 3.11+ 标准库编写，无需 `pip install` 第三方包即可直接运行（若本机装有 `pypdf`，`chip fetch` 会自动辅助扫描手册耐压线索）。
- **声明式规则**：换一块新板子时无需改工具源码，只需用 `init-spec` 生成一份新的 `spec.toml`。
- **任务书双层自检 + 可选人工复核**：先检查 `spec.toml` 自身逻辑冲突，再结合 `chips/*.toml` 核对物理耐压/接地红线。首次在终端运行 `check` 时会弹出选项框让用户自由选择芯片卡片策略（`auto` 直接使用已有具体引脚红线 / `strict` 需人工确认 `verified = true`；只有含具体 `[[pins]]` 规则的卡片参与引脚阻断），后续随时可用 `spec2board config` 更改。

## 快速上手

在仓库根目录运行（Windows 若系统未配置 `python` 环境变量，可替换为完整 `python.exe` 路径）：

```bash
# 1. 运行 STM32H743 飞控 Rev1 离线全链路体检（首次在终端运行会弹出卡片策略选择并自动记住；仅声明具体引脚规则的芯片卡片参与阻断）
python -m spec2board check cases/h743-fpv-fc/spec.toml

# 2. 查看或随时修改本地芯片卡片策略（auto 免转正 / strict 严格人工复核 / --reset 重新弹窗）
python -m spec2board config
python -m spec2board config --policy auto
python -m spec2board config --reset

# 3. 查看已缓存的芯片红线卡片，或按需从网表/LCSC 链接拉取新芯片手册生成卡片
python -m spec2board chip list
python -m spec2board chip fetch cases/h743-fpv-fc/spec.toml --part U2

# 4. 运行分级修复闭环（默认只读工单；加 --apply-safe 自动备份、安全修复并复检收敛）
python -m spec2board loop cases/h743-fpv-fc/spec.toml
python -m spec2board loop cases/h743-fpv-fc/spec.toml --apply-safe --format json

# 5. 输出供 AI Agent 消费的体检 JSON 报告（或启用 --online 查立创实时库存）
python -m spec2board check cases/h743-fpv-fc/spec.toml --format json --out report.json
python -m spec2board check cases/h743-fpv-fc/spec.toml --online

# 6. 运行自动化回归、Spec 自检与沙盒闭环测试
python -m unittest discover -s tests -v
```

## 仓库结构

```text
Spec2Board-Loop/
├── pyproject.toml                   # Python 包配置（零第三方依赖）
├── README.md                        # 项目总览与运行指南
├── chips/                           # 可复用芯片物理红线卡片缓存（支持按需拉手册自动扩充）
│   ├── STM32H743VIT6.toml           # STM32H743 LQFP-100 电源/TT_ha 非 5V 耐压红线
│   └── LM76003RNPR.toml             # LM76003 WQFN-30 输入/FB/接地红线
├── spec2board/                      # 核心验证与闭环工具链
│   ├── models.py                    # 统一数据模型（元件、网表、BOM、Finding 报告）
│   ├── spec.py                      # spec.toml 规格加载器
│   ├── config.py                    # 首次运行交互选择与本地偏好持久化（.spec2board_config.json）
│   ├── chips.py                     # 芯片红线卡片缓存检索与按需 PDF 拉取/抽取器
│   ├── parsers/                     # 解析器层（Protel 网表 / UTF-16 BOM / .eprj3 / Betaflight config.h）
│   ├── auditors/                    # 可插拔审计器（Spec 自检、连通性、BOM/成本、工程/特批、软硬对账、供应链、PCB 占位）
│   ├── engine.py                    # 编排引擎
│   ├── loop.py                      # 三级修复计划、自动备份回滚与闭环复检控制器
│   ├── reporter.py                  # Markdown / JSON 双格式报告器
│   └── cli.py                       # 命令行入口（check / loop / summary / config / chip / init-spec）
├── skills/
│   └── spec2board-loop/SKILL.md     # 嘉立创 EDA MCP（easyeda-gateway）AI Agent 闭环操作技能说明书
├── tests/                           # 回归测试、任务书自检、故障注入与沙盒自动修复闭环测试
└── cases/
    └── h743-fpv-fc/                 # 实战案例 1：STM32H743 4-6S FPV 飞控（Betaflight 4.5.4）
        ├── spec.toml                # 飞控 Rev1 声明式规格契约、电源轨与安全红线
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
