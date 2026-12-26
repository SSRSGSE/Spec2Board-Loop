# Spec2Board-Loop

基于嘉立创 EDA 专业版（EasyEDA Pro）的 AI 辅助硬件设计与验证闭环项目，记录从硬件需求规格、器件选型、原理图自动/半自动绘制、网表与 BOM 规则校验，到固件引脚/DMA 静态核查的完整工程实践。

> 当前仓库处于早期建设阶段：首个复杂硬件实战案例 **STM32H743 FPV 飞控（Rev1 原理图）** 已完成归档与网表/BOM 闭环核查；自动化工具链代码与 6 层 PCB 布局布线将在后续提交中持续补充。

## 仓库结构

```text
Spec2Board-Loop/
├── README.md                        # 项目总览
├── .gitignore
└── cases/
    └── h743-fpv-fc/                 # 实战案例 1：STM32H743 4-6S FPV 飞控（Betaflight 4.5.4）
        ├── README.md                # 飞控硬件规格、设计亮点、BOM 成本与待验证清单
        ├── docs/                    # 架构规划、功耗预算、引脚/DMA 核查、ECO 变更与 20x20 衍生草案
        ├── eda_project/             # 嘉立创 EDA 专业版 .eprj3 纯文本工程源文件
        ├── outputs/rev1/            # Rev1 原理图 PDF、网表、BOM 与 5 页 300dpi 核查图
        ├── firmware/                # Betaflight 4.5.4 Plan B1 目标配置文件与源码核查报告
        └── verification/            # Rev1 网表与 BOM 自动化核查脚本
```

## 当前实战案例

- **[STM32H743 FPV 飞控（30.5×30.5 mm，Rev1）](./cases/h743-fpv-fc/README.md)**
  - **主控与固件基线**：`STM32H743VIT6`（LQFP-100），对齐 Betaflight 4.5.4（静态 DMAMUX1 核查通过，待编译与实测）
  - **电源架构**：4–6S 输入，双路独立 `LM76003` 同步降压（5 V / 9 V），9 V 支持飞控 `PINIO1` 默认常开软控；主 3.3 V（`TLV75733PDYDR`）与 IMU 独立低噪声 3.3 V（`LP5907`）分离
  - **传感器与图传**：单 `ICM-42605` IMU、`SPA06-003` 气压计、`W25Q128JVPIQ` 16 MB SPI NOR Flash、`AT7456E` 模拟 OSD + SH1.0-6P 高清/模拟图传直插接口
  - **当前状态**：5 页原理图（P1–P5）已完成 Rev1 ECO、网表校验（260 元件 / 143 网络 / 0 单端悬空网络）与 BOM 核查（70 行 / 187 颗）；**尚未进入 6 层 36×36 mm PCB 布局，尚未冻结下单**

## 后续路线

1. 完成 `cases/h743-fpv-fc` 的 36×36 mm 6 层 PCB 布局布线、DRC 校验与打样前冻结。
2. 推进 20×20 mm Mini 衍生版飞控原理图（保留模拟 OSD）。
3. 沉淀并开源 `Spec2Board-Loop` 通用规格校验、网表/BOM 自动化审计与 EDA 闭环工具代码。
