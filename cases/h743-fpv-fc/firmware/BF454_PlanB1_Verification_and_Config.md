# 30.5 标准版｜Betaflight 4.5.4 与电机方案 B1 核验

**结论：B1 通过引脚、DMA 请求可达性和静态资源分配核验。** `TIM1_CH1–CH4` 都有独立请求，解除了旧 `TIM4_CH4` 缺请求的限制；同 GPIOE 的四电机也能使用一个 `TIM8_CH1` Bitbang 流。两种路径在源码和配置表层面成立，**未编译、未烧录、未实测，不是 100% 上板或飞行通过**。本交付不修改 EasyEDA、旧图纸、旧固件配置或导出网表。

## 1. 版本锁定与差异

- GitHub [tag ref](https://api.github.com/repos/betaflight/betaflight/git/ref/tags/4.5.4) 为直接 commit 引用：**`25356b59a96dc975d777844f896b7c7855ea90e6`**。[commit API](https://api.github.com/repos/betaflight/betaflight/git/commits/25356b59a96dc975d777844f896b7c7855ea90e6) 显示提交时间 `2026-05-07T19:37:18Z`、签名 `verified: true`；[固定树 API](https://api.github.com/repos/betaflight/betaflight/git/trees/c926c76b07575dc19a9ca2c210d9163b4b26e12c?recursive=1) 完整返回 4263 项（不是下载源文件全集）。
- 比较 4.5.2 `024f8e13d4e642eb6a380308685b9ea3aa3ef1a2` 的本地官方树快照 `bf452_src/firmware_tree.json`，匹配者用 `SHA1("blob " + 字节数 + NUL + 原始字节)` 回验本地源码；差异者通过 GitHub `git/blobs/{sha}` 取得两版内容、重新计算 Git blob SHA 后做逐行比对。未访问 raw.githubusercontent.com。源码引用路径以 Betaflight 仓库根为准。

|文件|4.5.4 Git blob|与 4.5.2 的差异|
|---|---|---|
|`src/main/drivers/barometer/barometer_dps310.c`|`96d9e1de57044c488ad472ba4da0fa338d36315e`|无|
|`src/main/drivers/stm32/timer_stm32h7xx.c`|`5e3a5976a352a2d7f3d3779a211c0bedac082b66`|无|
|`src/main/drivers/stm32/dma_reqmap_mcu.c`|`f3633517dc08299b7679a885fcbc9d7ab3e027d1`|无|
|`src/main/drivers/bus_spi_pinconfig.c`|`6e1f5a0c22606a3554e504822b4e1f8c75359583`|旧 `961980601fb66676962869b5096f31ab4b625e5c`；新第 405 行仅给 AT32 SPI3 MOSI 加 PB0 / `GPIO_MUX_7`。STM32H7 段不变：SPI1/2 AF5，SPI3 PB3/PB4/PB5 分别 AF6/6/7（219–231 行），不会占 PB0。|
|`src/main/drivers/stm32/system_stm32h7xx.c`|`8f4f8ce79b956d5098d1ac1d70cb2e4c01bb3012`|无|
|`src/main/startup/system_stm32h7xx.c`|`71eb2054773da6847cce2dd32aa1286ed3227017`|无|

STM32H7 HAL `stm32h7xx_hal_dma.h` blob `3c1f6fe1288fa417f00ee2f6837b642db2fab93b` 也相同。两版的 STM32 Bitbang、普通 DShot 及 HAL、WS2811 HAL、SPI DMA、ADC PG、motor PG、timer PG 和 `fc/init.c` 均查为相同。这里的同一性为上述文件逐个判断，并非宣称整个固件未变。沿用 `SYSTEM_HSE_MHZ 16`：启动源码 222–246、356–360 行按硅版本选 H743 Rev.V 480 MHz、其余覆盖修订版 400 MHz，526–534 行 USB 使用 HSI48；仍测 REV_ID、起振及 USB 枚举。

**气压计仍为条件主选。** `barometer_dps310.c:67–73,325–327` 接受 `0x11`（源码名 `SPL07_003_CHIP_ID`），不会转走 `0x10`；默认 7 位 `0x76`，沿用 I²C1。`:177–223` 仍分 9+9+4 字节读系数，最后 `0x22–0x25`，SPA06-003 仅规定 `0x22–0x24` 三个有效字节；多出的 `0x25` 不进入 `c31/c40`。补偿仍有四阶项（`:291–301`），`0x11` 用内部温度源配置（`:233–244`）。首板抓 0x76 的末块及前 21 字节，做冷/热启动、`TMP_EXT=0`、对照温压和有效更新率验证。若末读影响有效数据，须另行评审缩短最后一块或换料；本配置没有补丁，不能称该问题已修复。

## 2. LQFP100 改动与电气边界

已读取本地 `03_Datasheets/Active_BOM/STM32H743VIT6_DS12110_Rev7.pdf`（DS12110 Rev 7，357 页）。脚号用图 5 / p.55 及表 9 的 LQFP100 列，AF 用表 11 / p.90 和表 14 / pp.95–96；复位默认浮空输入见表 8 / p.63。下表的零基硬件行是 `fullTimerHardware` 的条目序，不是配置 `i`，也不是 occurrence。

|网络|脚号 / GPIO|I/O 结构|AF / 外设|BF 源码行 / 零基硬件行 / occurrence|
|---|---|---|---|---|
|M1|39 PE9|**TT_ha，非 5 V 容忍**|AF1 TIM1_CH1|`timer_stm32h7xx.c:130` / 59 / 1|
|M2|41 PE11|FT_ha|AF1 TIM1_CH2|`:132` / 61 / 1|
|M3|43 PE13|FT_h|AF1 TIM1_CH3|`:134` / 63 / 1|
|M4|44 PE14|FT_h|AF1 TIM1_CH4|`:135` / 64 / 1|
|LED_STRIP|34 PB0|FT_a|AF2 TIM3_CH3|`:99` / 36 / **2**（`:86` / 24 / 1 为 TIM1_CH2N，禁止选错）|
|LED0_STATUS|1 PE2|FT_h|GPIO，低有效|旧 NC；复位浮空，看作高阻|
|LED1_STATUS|2 PE3|FT_h|GPIO，低有效|旧 NC；复位浮空，看作高阻|

- PE9 在数字模式也不是 FT。按 DS12110 Rev 7 表 122、157–158，TT 正向不要超过 VDD+0.3 V；若启用模拟功能还需核 VDDA 限值和注入电流。统一按 **3.3 V 双向**要求验收四个 ESC 接口，测实际回传电平、过冲/下冲、地弹与 FC 断电时反灌。优先保证共地回路和短线，贴 MCU 预留 22–47 Ω 串联阻尼从 33 Ω 起试；先在最低协议速率测 TX、周转和 RX，再逐级提速。串阻不是电平转换。若有 5 V 回读/拉高，须用合适的带断电保护、可周转的电平适配，或禁止该 ESC 接法；不能插固定方向缓冲或强拉阻来“解决”双向回读。FT 脚也不是 5 V 输出，不能把其额定条件套给失电状态。
- PE2/PE3 不使能 TRACE（只留 SWD），按 `+3V3 → R → LED → IO`，上电默认熄灭；用弱上拉/先写高再使能 GPIO 保持复位与软件切换一致。PB0 专属 3.3 V 数字输出；若驱动 5 V 灯带仍按既有缓冲、掉电隔离和受控复位状态设计，不依赖 FT 标签去直推 5 V 逻辑。
- **真 NC：** PD12 #59、PD13 #60、PD14 #61、PD15 #62、PA8 #67 不接铜线/测试负载，不作 MCO、定时器或其他资源。以旧 §4 逐脚及旧 `H743_Full.net` 共 100 脚为基线：先移除上述 5 条与 PE13/PE14 的旧状态灯，再加 7 条（四电机、灯带、两状态灯），22 固定脚、41 新分配脚（含可选 LED1）、37 NC 不变。重合检查按物理脚及非共用信号名，`+3V3/GND/VDDA` 等允许多个供电端点。**63/63 是 B1 目标表静态证明，不是已经在 EasyEDA 对 B1 网表做 ERC。** 下一次导出应逐脚复核，P1 的 22 脚不改。

## 3. 两种双向 DShot 的静态分配

`src/main/drivers/stm32/dma_reqmap_mcu.c:236–253,313–364,470–553` 中，H7 请求与流独立：`dmaopt 0..7` → DMA1 S0..7，`8..15` → DMA2 S0..7。实际 DMAMUX1 输出通道号同此表的流槽，**请求号**是 HAL `DMA_REQUEST_*` 的值而非 `dmaopt`（HAL DMA 头文件 230–292 行）。下表假设三条 SPI 总线都分配双向 DMA，ADC1 扫描 PC0/PC1，灯带启用；UART 不开 DMA，I²C/USB 不计入此表，没有额外 TIM_UP 消费者。

|DMAMUX1 通道 / `dmaopt`|物理流|A：同口 Bitbang + 双向|B：普通 Timer-DMA + 双向|
|---:|---|---|---|
|0|DMA1 S0|TIM8_CH1 **47**，GPIOE 发送/采样分时|空|
|1|DMA1 S1|SPI1 RX **37**|同 A|
|2|DMA1 S2|SPI1 TX **38**|同 A|
|3|DMA1 S3|SPI2 RX **39**|同 A|
|4|DMA1 S4|SPI2 TX **40**|同 A|
|5|DMA1 S5|SPI3 RX **61**|同 A|
|6|DMA1 S6|SPI3 TX **62**|同 A|
|7|DMA1 S7|ADC1 **9**|同 A|
|8|DMA2 S0|空|M1 TIM1_CH1 **11**|
|9|DMA2 S1|空|M2 TIM1_CH2 **12**|
|10|DMA2 S2|空|M3 TIM1_CH3 **13**|
|11|DMA2 S3|空|M4 TIM1_CH4 **14**|
|12|DMA2 S4|灯带 TIM3_CH3 **25**|同 A|
|13|DMA2 S5|空|空|
|14|DMA2 S6|空|空|
|15|DMA2 S7|空|空|

**A 9/16、B 12/16**；各模式非空流和请求均唯一。两列使用同一份 [config_bf454_planB1.h](config_bf454_planB1.h)，是二选一，不是并开两套电机引擎。

- **A｜固定 TIM8、预留槽 0。** `dshot_bitbang.c:115–131` 的 pacer 表首项为 `DEF_TIM(TIM8, CH1, NONE, 0, 0, 0)`。H7 `timer_def.h:477–491,501–503,520–522,549–552` 和 `dma_reqmap_mcu.c:557–564` 把它落实到 DMA1 S0；不是选 DMA2 S0，也不是定义虚构的 `TIM8_CH1_DMA_OPT`。`dshot_bitbang.c:363–408` 按 TIM8 选择及 timer/stream owner 搜索；确保 TIM8 所有通道无其他 owner 且槽 0 空闲，故首选成立。四 pin 的 `IO_GPIOPortIdx` 相同，`:430–497` 只创建一个 port/申请一条流；`:318–354` 发送完成切换输入，`dshot_bitbang_ll.c:257–272` 在同一流切换 GPIOE BSRR 写和 IDR 读。PC6/7 等串口保持原 AF，不需要引出 TIM8 的物理 CH1 脚。四条 TIM1 pin-option 仍存在但不会被这一模式占用。
- **B｜每路各一个 CC DMA，关闭 burst。** `dma_reqmap_mcu.c:313–324` 与 HAL 都有 TIM1 四个独立 CC 请求。`pwm_output_dshot_hal.c:204–258,328–348,374–386` 取相应 pin-option、绑定四个 owner、设 CCR 地址及独立请求；`:63–135,171–200` 发送完成后按路把同一流从 OC 输出重设到 IC 双沿输入，非两路 DMA/电机。**不需要 `TIM1_UP`，也不启用 DMAR burst**。旧 TIM4 CH4 不仅硬件/HAL 缺请求，H7 生效分支 `timer_def.h:539–542,621–624` 还明确选 `NONE`；旧报告引用的 `:955` 是 G4 分支，不是 H7 映射。
- **共用外设。** `pg/bus_spi.c:79–87` 消费六个 `SPIx_{RX,TX}_DMA_OPT`；`drivers/bus_spi.c:586–685` 只对已启用总线申请，`-1` 会自动搜流，故这里明定 1–6，尤其不能用 0。已分配不代表每笔传输都用 DMA，短事务可依驱动策略走同步路径。`pg/adc.c:36–43,58–62,82–86` 消费 `ADC_INSTANCE ADC1` 和 `ADC1_DMA_OPT 7`，双通道共流；灯带 `light_ws2811strip_hal.c:58–83` 通过 GPIO tag 找 `TIM3_CH3` 并取 DMA option 12，与两个 motor timer 独立。H743 默认后置 SPI DMA 见 `target/STM32H743/target.h:81`、`fc/init.c:997–999`；此表不依赖 SPI 和电机抢占同一流的先后。

`src/main/pg/timerio.c:33–48` 宏是把语句放进 `TIMER_PIN_MAPPING`，条目间**不加逗号**（各条展开为语句块）。`i` 是 PG 数组槽；`occ` 是扫描同 pin 的 1 基出现次序。两模式均用：

```c
#define TIMER_PIN_MAPPING \
    TIMER_PIN_MAP(0, PE9,  1,  8) \
    TIMER_PIN_MAP(1, PE11, 1,  9) \
    TIMER_PIN_MAP(2, PE13, 1, 10) \
    TIMER_PIN_MAP(3, PE14, 1, 11) \
    TIMER_PIN_MAP(4, PB0,  2, 12)
#define ADC1_DMA_OPT 7
```

## 4. 集成与放行

1. **工具链未构建。** 选择本地唯一并经项目确认的 `BOARD_NAME`/`MANUFACTURER_ID` 和配置仓库快照，不能假借官方板名。核 `STM32H743xx`、`USE_TIMER_MGMT` / `USE_DMA_SPEC`、SPI/UART/I²C gates、台架所需 OSD/LED/ADC 等功能及 `HSE_VALUE=16000000`；检查链接 map 的 DMA 缓冲处在 DMA1/2 可达 SRAM 而非 DTCM，确认 H7 cache 对齐/清理/无效化。现环境未发现 `arm-none-eabi-gcc` 和 `make` 在 PATH；没有构建日志。不要沿用旧 PG 中的 PD12 等资源值。
2. **各模式分开重启测试（拆桨、限流）。** 初始头文件默认 DShot300、Bitbang ON、TIM8、burst OFF；双向 telemetry 默认 OFF，须在确认 ESC 支持且电平安全后启用。CLI 先 `get dshot` 核可用选项，再按 A 设置 `dshot_bitbang = ON`、`dshot_bitbang_timer = TIM8`、`dshot_bidir = ON`；B 设 `dshot_bitbang = OFF`、`dshot_burst = OFF`（若编译有此项）、`dshot_bidir = ON`。每次 `save` → 重启，导出 `resource`、`timer`、`dma`（含启用时的 `dma show` owner 信息）、`status`、`diff all`。若 CLI 不展示实际 DMA owner，调试读取 DMA 分配表/DMAMUX 寄存器对照。验证初始态和有无既存设置覆盖；仅 `USE_DSHOT_BITBANG` 或见到 timer AF 不是验收。
3. **实物与并发。** 核旧网释放、PE9 波形和每路电机顺序/反转，观察四路回读错误率和帧率；两引擎分别与 IMU DRDY、Flash 写、PAL/NTSC OSD 刷新、灯带、ADC 双通道、六 UART 共跑。记录 DMA 错误、过载、末块 I²C、USB 单供/DFU、图传使能/掉电回灌。OLED/数字图传不替代模拟 OSD 验证；当前比例、陀螺方向及 RX/串口等仍按实际硬件另配，`ADC_VBAT` 默认 scale 174 是待标定值。全套记录通过前不得签投板/飞行放行。
