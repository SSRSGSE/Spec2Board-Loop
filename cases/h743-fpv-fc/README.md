# STM32H743 FPV 飞控（Rev1 · 30.5×30.5 mm）

面向 **Betaflight 4.5.4** 的独立设计 4–6S FPV 无人机飞控（固定 36×36 mm 外形、30.5×30.5 mm 安装孔、计划 6 层板），使用嘉立创 EDA 专业版（`.eprj3` 格式）绘制并完成 Rev1 原理图全量核查。

> **状态声明**：当前已通过 Rev1 原理图网表、BOM 与目视核查，但**尚未开始 PCB 布局布线，尚未冻结打板下单，Betaflight 固件配置尚未经过工具链编译与板级实测**。

---

## 核心硬件规格（Rev1 基线）

| 模块 | 选型与设计要点 |
| :--- | :--- |
| **主控 MCU** | `STM32H743VIT6`（LQFP-100），16 MHz 单无源晶振（无 LSE），6 路完整 UART，USB-C |
| **电机与 LED（Plan B1）** | `M1–M4` = `PE9/PE11/PE13/PE14`（`TIM1_CH1–4`，支持 DShot/双向 DShot，注意 `PE9` 为 `TT_ha` 非 5 V 耐压）；`LED_STRIP` = `PB0`（`TIM3_CH3`）；`LED0/1` = `PE2/PE3` |
| **IMU / 气压计 / Flash** | `ICM-42605`（LGA-14）+ `SPA06-003`（I²C `0x76`，BF 4.5.4 `USE_BARO_DPS310`）+ `W25Q128JVPIQ`（16 MB WSON-8） |
| **模拟 OSD & 图传接口** | `AT7456E` + `TXU0104PWR` / `SN74LVC1G125` 电平隔离；`J3` SH1.0-6P 支持 9 V 图传直插（`UART2`） |
| **电源系统（4–6S）** | 双路独立 `LM76003RNPR` 同步降压（5 V / 9 V，500 kHz）；9 V 经 `PE15`（`PINIO1`）默认常开软控；`TPS2116` + `TPS2553` 负责 USB/5 V 电源切换与限流 |
| **3.3 V 轨** | 主 3.3 V `TLV75733PDYDR`（SOT-23-5 EP）+ IMU 专用低噪声 `LP5907MFX-3.3`；`TPS3805H33DCKR` 复位监控 |
| **电调与调试接口** | `J4` SH1.0-8P 纯表贴无孔封装（保留审定通过的 `ATTRMATCHCODE` 例外，勿自动回退为过孔封装）；`J1` 为 PCB 纯焊盘 5P SWD 触点 |

---

## 目录导航

- **[docs/](./docs/)**：全套设计文档（以 `07_Rev1_305_LM76003_Final_ECO.md` 与 `05_Rev1_305_Parts_and_36x36_Area_Plan.md` 为 Rev1 最新基准；早期的 `01_Power_Budget_and_BOM.md` 与 `02_Pin_Resource_and_BF452_Table.md` 保留作演进记录，并包含 `06_20x20_Mini_FC_Architecture_Draft.md` 20×20 衍生草案）
- **[eda_project/H743_FPV_FC_V1/](./eda_project/H743_FPV_FC_V1/)**：嘉立创 EDA 专业版 `.eprj3` 目录化文本工程，可直接导入 EasyEDA Pro 4.x 查看与编辑
- **[outputs/rev1/](./outputs/rev1/)**：
  - [H743_Rev1_Review.pdf](./outputs/rev1/H743_Rev1_Review.pdf)（5 页完整原理图）
  - [H743_Rev1.net](./outputs/rev1/H743_Rev1.net)（260 元件 / 143 网络 / 698 端点 / 0 单端网络）
  - [H743_Rev1_BOM.csv](./outputs/rev1/H743_Rev1_BOM.csv)（UTF-16 LE TSV，70 行 / 187 颗：Basic 27 行 123 颗，Extended 43 行 64 颗）
  - `H743_Rev1_P1_check.png` – `H743_Rev1_P5_check.png`（P1–P5 300 dpi 原理图核查图）
- **[firmware/](./firmware/)**：[config_bf454_planB1.h](./firmware/config_bf454_planB1.h) 与 [BF454_PlanB1_Verification_and_Config.md](./firmware/BF454_PlanB1_Verification_and_Config.md)
- **[verification/](./verification/)**：[verify_rev1.py](./verification/verify_rev1.py) 网表与 BOM 自动化校验脚本

---

## 原理图预览（Rev1）

| 页面 | 模块内容 | 预览图 |
| :---: | :--- | :--- |
| P1 | STM32H743 主控、16 MHz 时钟、SWD 与按键 | [H743_Rev1_P1_check.png](./outputs/rev1/H743_Rev1_P1_check.png) |
| P2 | IMU、Flash、AT7456E 模拟 OSD 与复位监控 | [H743_Rev1_P2_check.png](./outputs/rev1/H743_Rev1_P2_check.png) |
| P3 | 气压计、USB-C 防护与 SH1.0-6P 图传接口 | [H743_Rev1_P3_check.png](./outputs/rev1/H743_Rev1_P3_check.png) |
| P4 | SH1.0-8P 电调接口、UART/焊盘与电压采样 | [H743_Rev1_P4_check.png](./outputs/rev1/H743_Rev1_P4_check.png) |
| P5 | 双路 LM76003 5 V/9 V BEC、3.3 V LDO 与电源切换 | [H743_Rev1_P5_check.png](./outputs/rev1/H743_Rev1_P5_check.png) |

---

## 已知待验证与下单前必查项

1. **供应链库存**：2026-12-25 快照中 `STM32H743VIT6`（`C529058`/`C5271084`）、`SMBJ28A`（`C356769`）、`TPD2E2U06DCKR`（`C1855726`）、`TS-1088-AR02026`（`C52175904`）和 79 kΩ 电阻（`C2766869`）在 LCSC 实时库存为 0，打样下单前需替换或自备料。
2. **软硬件实测项**：
   - `config_bf454_planB1.h` 尚待 `arm-none-eabi-gcc` 编译与 DMA 运行时验证；
   - `STM32H743` 芯片版本（480 MHz vs 400 MHz）、16 MHz 晶振起振裕量与 `PE9` 3.3 V DShot 波形；
   - `SPA06-003` 在 Betaflight 4.5.4 下的气压读取兼容性；
   - `LM76003` 温升/短路保护/环路稳定性（双路 BEC 不可按 42 W 满载同时持续输出）、`TLV75733PDYDR` ≥300 mA 温升及 `TPS2116` 反灌与上电过冲测试。
