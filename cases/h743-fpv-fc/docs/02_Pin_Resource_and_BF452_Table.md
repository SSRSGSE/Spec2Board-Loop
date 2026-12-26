# STM32H743VIT6 · LQFP100 引脚与 Betaflight 4.5.2 资源表

供 FC-Schematic-Drawer 绘图和固件复核使用。以 U1 封装顶视图计号。P1 固定 22 脚，新分配 41 脚（含可选 LED1），预留 NC 37 脚。硬件分配按下表执行，全板 ERC、固件编译、台架测试及投板放行仍待完成。

**优先检查**　Pin 6 永远接 `+3V3`。电池采样用 PC0。PB5 的 SPI3_MOSI 用 **AF7**。UART7 两脚是 **TT_ha**。PA9 只接串口。四电机优先验证同端口 Bitbang 双向 DShot，普通定时器模式须另查 CH4 请求。不得用未核验的固件默认值反改 P1。

## 0　证据与适用范围

- 需求基线为桌面《飞控硬件规划与原理图交接书》V1.0 §§2、3、5–8、10–11。连接基线为桌面 `H743_P1_MCU.net`，U1 器件见行 3–36，全部网络见行 1484–1588。早期草稿的复用冲突与当前 P1 无关。P1 尚未分配 PA9、PA10、PA11、PC10、PC11、PC12，本次前三脚作串口及 USB，后三脚保持 NC。
- 指定内置 Python 探测到本地 `DS12110.pdf`、`H743ST.pdf`、`AN4938.pdf` 文件头均为 `<!doc`，无法作为 PDF 读取。实际用 pypdfium2 解析同目录 **`H743VI-LCSC.pdf`**，元数据 STMICROELECTRONICS，DocID **DS12110 Rev 7**，357 页，分销商副本。以下页码仅适用于该版。未把 HTML、AN4938 或更新版手册当成已读证据。
- ST 图 5 p.55 核顶视脚序，表 8 p.63 核图例，表 9 pp.64–88 仅取 LQFP100 列、I/O structure、Additional functions，表 10–14 pp.89–96 逐端口核 AF。ADC 参见 p.67 与表 185 p.283 注 3–5。另核 `p3osd.pdf` 杭州中科微 AT7456E-S402-V1.1 pp.2、4、6、20、36。
- 固件目标 `betaflight/betaflight` tag `4.5.2`。本次 raw 请求 `src/main/drivers/timer_stm32h7xx.c` 和 `src/main/drivers/dma_reqmap_stm32h7xx.c` 均遇传输错误，路径是否存在亦未证实。已通过 GitHub API 补查该 tag 的气压计源码（§6），未取得全量源码、配置仓库快照或 RM0433 正文。下文寄存器和时钟树方案供复核，**所有 BF 宏、AF 驱动表、DMA 实例及默认功能均待 BF 4.5.2 源码/编译核验**。无 commit、官方板号、编译通过或飞行验证声明。
- 交接书 §3 的历史证据只覆盖当时的 master。ICM426xx 识别 ICM-42605，滤波参数与 42688-P 有别。DPS310 有 I²C 路径，默认地址记录为 0x76。flash_m25p16 表含 W25Q128 0xEF4018、16 MiB。六串口与电机/灯带定时器候选存在于当时 H7 表。必须在 4.5.2 重查上述项目、普通 SPI Flash 后缀、模拟 OSD 兼容和 GPIO 资源机制。

## 1　P1 已固定 22 脚逐项复核

网络列按 Protel 网表逐字保留，去掉行尾空白。下列每一项均与图 5、表 9 及网表一致，禁止改线、改名或合并 VCAP。

|U1 脚|ST 名称|P1 网络|网表行|结果与约束|
|---:|---|---|---:|---|
|6|VBAT|+3V3|1486|一致，备用域供电，禁接动力电池|
|10|VSS|GND|1505|一致|
|11|VDD|+3V3|1487|一致|
|12|PH0-OSC_IN|HSE_IN|1533|一致，接 Y1-1|
|13|PH1-OSC_OUT|HSE_OUT|1539|一致，接 R3-2|
|14|NRST|NRST|1544|一致，SW2、J1-5|
|19|VSSA|GND|1506|一致，共地|
|20|VREF+|VDDA|1551|一致，外部参考同模拟电源|
|21|VDDA|VDDA|1552|一致，经 R1 供电|
|26|VSS|GND|1507|一致|
|27|VDD|+3V3|1488|一致|
|48|VCAP|VCAP_1|1559|一致，C8 独立|
|49|VSS|GND|1508|一致|
|50|VDD|+3V3|1489|一致|
|72|PA13|SWDIO|1564|一致，J1-2|
|73|VCAP|VCAP_2|1569|一致，C9 独立|
|74|VSS|GND|1509|一致|
|75|VDD|+3V3|1490|一致|
|76|PA14|SWCLK|1574|一致，J1-4|
|94|BOOT0|BOOT0|1579|一致，R2 下拉，SW1 接 +3V3|
|99|VSS|GND|1510|一致|
|100|VDD|+3V3|1491|一致|

`HSE_X` 只在 R3-1、Y1-3、C14-1 间，保持与 `HSE_OUT` 分网。J1-1 接 `+3V3`，J1-3 接 `GND`。不引出 VCAP 供外围使用。LQFP100 无独立 VDD33USB 引脚，图 5 的 75、100 等 VDD 维持原供电。USB 工作时核对 3.0–3.6 V 域要求。

## 2　待办 2 · 16 MHz HSE、系统与 USB 时钟

|环节|设计核算|证据与放行条件|
|---|---|---|
|晶体|Y1 X322516MLB4SI，16 MHz，晶体模式，禁用外部有源旁路|Rev V 表 141 p.235 支持 4–48 MHz。P1 C13/C14 各 10 pF，R3 0 Ω，保持现状|
|PLL1 输入|16 / M4 = 4 MHz|表 147 p.240，宽 VCO 输入 2–16 MHz。选择涵盖 4 MHz 的 PLL 输入档，核实边界编码|
|PLL1 VCO|4 × N240 = 960 MHz，整数模式|宽 VCO 192–960 MHz，恰在上限，不能外推超频。实际频偏也需核算|
|系统|960 / P2 = 480 MHz，CPU 分频 1，AHB /2 = 240 MHz，APB 再 /2 = 120 MHz|Rev V 表 122 pp.214–215，内部 LDO 开、VOS0、TJ ≤105 °C，核对电压就绪、Flash 等待周期、总线及 TIMPRE 倍频|
|修订版|先读 DBGMCU_IDCODE.REV_ID 并与相应勘误表匹配|Rev Y 表 50 pp.132–133 上限为 VCO 836 MHz、P 输出 400 MHz。不得直接套 480。可复核 M4/N200/P2 = 400 MHz 并相应降总线频率|
|USB FS|选 HSI48 并核对 CRS/同步及精度，或 HSE → PLL3 M4/N96/Q8，即 4 × 96 / 8 = 48 MHz|§3.40 p.52 明示 HSI48。PLL3Q 为备选计算，需核对 RCC USB 时钟选择、Q 输出使能及与其它内核时钟共享。不能把 480 MHz 当 USB 内核时钟|

固件草稿设 `SYSTEM_HSE_MHZ 16`，单位 MHz。检查预处理后 HSE_VALUE 等效 16000000 Hz、晶体启动、实际选择的 PLL/USB 分支和失败回退。宏本身不能证明实际频率。读回 RCC/PWR/FLASH、测串口波特率、计时器周期及 USB 枚举，PA8 已给灯带，不能常开 MCO1。

**待编译与实测验证**　晶体等效负载约 `10×10/(10+10) + C杂散 = 5 pF + C杂散`，按实际 CL、ESR、C0、寄生和温度核临界跨导、起振裕量与频偏。以晶体支路 RMS 电流及等效损耗核驱动功率，对照晶体额定值。冷/热启动、缓升、掉电重启、USB 单供及双供均测。表 141 的典型起振时间不能替代本板测量。

## 3　外设定稿与电气条件

### 3.1　六套完整硬串口与 USB

方向一律以飞控为准，按 TX、RX 顺序列出。线束接对端 RX、TX。默认 3.3 V 信号。

|外设|TX 脚 / 结构|RX 脚 / 结构|AF|5 V 数字输入能力与用途|
|---|---|---|---|---|
|USART1|PA9 #68 FT_u|PA10 #69 FT_u|7 / 7|有条件 FT，ELRS / CRSF|
|USART2|PD5 #86 FT_h|PD6 #87 FT_h|7 / 7|有条件 FT，DJI / Walksnail MSP DisplayPort|
|USART3|PD8 #55 FT_h|PD9 #56 FT_h|7 / 7|有条件 FT，GPS|
|UART4|PA0 #22 FT_a|PA1 #23 FT_ha|8 / 8|有条件 FT，SmartAudio / IRC Tramp 或通用，另核单线方向|
|USART6|PC6 #63 FT_h|PC7 #64 FT_h|7 / 7|有条件 FT，RX6 独立 ESC 遥测，TX6 仍引出|
|UART7|PE8 #38 TT_ha|PE7 #37 TT_ha|7 / 7|**两脚均不耐 5 V**，备用或 3.3 V 接收信号|

- 表 8 的 FT 指数字输入容忍能力。Rev V 表 122、157、158 pp.214–215、247–249 要求按相关电源取输入上限，FT 受 `min(相关电源)+3.6 V` 与 5.5 V 双重限制，超过相关最低电源 +0.3 V 时禁内部上拉/下拉。避免模拟通路、USB 功能、失电反灌或输出对打。TT 输入不得超过 VDD+0.3 V。所有 TX 仅输出本域逻辑，不能据 FT 承诺 5 V 输出。
- H743 USART/UART 可用 `USART_CR2.RXINV`、`TXINV` 分别反相引脚逻辑。标准反相 SBUS 接 RX 可原生反相，无需外置反相器。按接收机实际极性配置一次，核 100000、8E2 和 BF 接收路径。5 V SBUS 优先经合适电平适配接 FT RX，严禁直接接 PE7。DJI 接收线可用 RX7（先确认电平），不和 CRSF 并驱。反相与电平转换分别处理。
- PA11 #70、PA12 #71 均 FT_u，AF10 OTG_FS_DM、OTG_FS_DP。PA9 的 OTG_FS_VBUS 在表 9 p.80 为附加功能，PA10 还有 OTG_FS_ID。采用固定 USB 设备模式，关闭 PA9 专用 VBUS 感知，不用 ID。**禁止将 VBUS 直连 PA9**，也不在 PA9 并联检测分压。核 BF USB 初始化不重配两脚，核 ROM DFU 与串口外设同时连接时行为。
- 本版采用 PC8 #65 `USB_DETECT`，读取隔离前 `USB_VBUS`。上臂 15 kΩ、下臂 22 kΩ、1%，GPIO 无内部拉阻，高有效轮询。4.4–5.5 V 工程检查区间含阻差约 2.595–3.297 V，大于 3.6 V 供电下 CMOS VIH 2.52 V，仍需核漏电、插拔尖峰、掉电及地偏。只作插入判断，不作精密 USB 有效电压比较器。`USB_DETECT_PIN` 是否用于协议栈需查源码，GPIO 不能重映射硬件 VBUS。自供电时无 VBUS 禁止向总线宣告连接，必要时增加固件门控。USB-C 的 CC1、CC2 各自 5.1 kΩ 到地，D± 做低容保护并保持差分回流。

### 3.2　三路 SPI 与 I²C

|器件|SCK / SCL|MISO / SDA|MOSI|片选或接口|
|---|---|---|---|---|
|ICM-42605|PA5 #29 TT_ha AF5|PA6 #30 FT_a AF5|PA7 #31 TT_a AF5|PA4 #28 GPIO，PC4 #32 INT1，均邻近 SPI1|
|W25Q128JV|PB13 #52 FT_u AF5|PB14 #53 FT_u AF5|PB15 #54 FT_u AF5|PB12 #51 GPIO，SPI2 普通四线，WP#、HOLD# 依后缀上拉|
|AT7456E|PB3 #89 FT AF6|PB4 #90 FT AF6|PB5 #91 FT **AF7**|PB6 #92 FT GPIO，`OSD_CS` 即 SPI3_CS，固件必须支持逐脚 AF|
|SPA06-003（C30589048）条件主选 + 外扩|PB8 #95 FT_fh AF4|PB9 #96 FT_fh AF4|无|开漏 I²C1，4 SCK 接 PB8，3 SDA 接 PB9；2 CSB 接 +3V3，5 SDO 经 100 kΩ 下拉选 7 位 `0x76`，接高/默认 `0x77`。1/7 接地、6 VDDIO / 8 VDD 各 100 nF。ID `0x11` 原生识别，`0x25` 多读边界待首板验证，未签无条件放行。详见 [03 §2](03_Peripheral_Circuits_and_LCSC_Parts.md)|

I²C1 两线各预置 4.7 kΩ 到 `+3V3`，外扩禁止上拉到 5 V。按并联合成 R、总线电容及 `tr ≈ 0.8473RC` 复核速率和灌电流，外部短路会连带气压计。IMU 独立 LDO 与 MCU 共地，检查任一侧失电时 SPI/INT 不倒灌。Flash 核对 JEDEC 0xEF4018 和 128 Mbit = 16 MiB 实际擦写。

**5 V OSD 电平检查**

1. `p3osd.pdf` p.2，CS、SDIN、RESET、SCLK 的 VIH_min 2.0 V、VIL_max 0.8 V。CLKIN 的 0.65×DVDD 不能套给 SPI。ST 表 158 在 3.3 V、±8 mA 时 VOH_min 2.9 V、VOL_max 0.4 V，输出高低裕量分别为 0.9、0.4 V。CS 仅上拉至 MCU 3.3 V，禁止上拉 5 V 与推挽输出对打。
2. SDOUT 在 4 mA 下 VOH_min 2.4 V、VOL_max 0.45 V，PB4 为 FT。表 157 保守 CMOS 门限在 3.3 V 为 2.31/0.99 V，裕量 0.09/0.54 V。若 VDD 到 3.6 V，CMOS 高门限按 2.52 V 计算已无正裕量。表 157 另列 TTL 高门限 `0.47×VDD+0.25`，3.6 V 时为 1.942 V。直连须确认适用门限、过冲、噪声、实际电源偏差和时序。优先预留 3.3 V 供电、输入耐 5 V、VIH ≤2.0 V 且带断电隔离的单向缓冲位置。若装缓冲，SDOUT 侧用 `OSD_SDOUT`，MCU 侧仍为 `SPI3_MISO`。
3. 复位 PB3 为 JTDO/TRACESWO，PB4 为 NJTRST，不能按普通浮空用。仅保留 PA13/14 SWD，关全 JTAG、SWO 和 trace。上电硬件保证 CS 高，CS 高时 SDOUT 高阻，先预置 GPIO 输出高、关闭 PB4 内拉、配置 SPI3 各 AF 再允许选通。OSD 未供电时串口引脚极限为 DVDD+0.3 V。OSD 由合路供电，单 USB 仍有电。若可能独立掉电，输出三线使用带 Ioff、掉电高阻的缓冲隔离，MCU 端保持 3.3 V 上拉，OSD 端分别命名 `OSD_SCLK`、`OSD_SDIN`、`OSD_CS_N`，后者单独上拉到 OSD 域。回读缓冲也须防反灌，串阻不能替代隔离。
4. p.4、6、20、36，SCLK 周期 ≥100 ns（≤10 MHz），高低各 ≥40 ns，CS 高 ≥100 ns，CS 高至 SDOUT 高阻最长 300 ns。独立 27 MHz 时钟。`OSD_RESET_N` 本地按 POR 要求上拉至 OSD 域，无 MCU 驱动。若使用硬复位，稳定后低脉冲 >1 µs 再释放并至少等 50 ms，另核状态位。同步输出不用时按具体封装处理。

### 3.3　GPIO、ADC 与上电约束

表 8 约定普通 I/O 复位为浮空输入。下表 HZ 表示外部看见高阻、无可靠电平，不能依赖软件先执行。电阻为首版建议，需按最终负载复核。控制脚先写安全输出锁存值再使能输出。

|标准网络|脚 / I/O|功能|复位与板上偏置|
|---|---|---|---|
|IMU_CS|28 PA4 TT_a|GPIO，低有效|HZ，10 kΩ 上拉至 IMU_3V3，禁用 DAC|
|IMU_INT1|32 PC4 TT_a|GPIO 输入，EXTI4|HZ，按高有效推挽 DRDY 预留 47 kΩ 下拉，软件设上升沿，核驱动极性。仅 PC4 映射线 4，PA4 作输出，PB4 为 MISO，均不用 EXTI4|
|FLASH_CS|51 PB12 FT_u|GPIO，低有效|HZ，10 kΩ 上拉 +3V3|
|OSD_CS|92 PB6 FT_f|GPIO，低有效|HZ，4.7–10 kΩ 上拉 +3V3，核两电源先后顺序|
|ADC_VBAT|15 PC0 FT_a|ADC123_INP10，选 ADC1 INP10|HZ，仅前端分压下臂到地，禁内部上下拉|
|ADC_CURR|16 PC1 FT_ha|ADC123_INP11，选 ADC1 INP11|HZ，前端下臂或弱下拉防拔线悬空，禁内部上下拉|
|BEEPER|42 PE12 FT_h|高有效驱动低侧开关|HZ，栅极/基极 47 kΩ 下拉，另设驱动限流和感性负载续流，禁止直接带蜂鸣器|
|LED0_STATUS|43 PE13 FT_h|低有效，灌电流|HZ，+3V3 → 限流电阻 → LED → IO，预置高，预留 47 kΩ 上拉|
|LED1_STATUS|44 PE14 FT_h|同上，可选装|HZ，同上，DNP 时仍保留资源|
|VTX_9V_EN|45 PE15 FT_h|PINIO1，高有效|HZ，10 kΩ 上拉 +3V3，电池在位默认开。低关，高或释放开，详见下表|
|USB_DETECT|65 PC8 FT_h|普通输入，轮询|HZ，15 kΩ / 22 kΩ 分压，无 VBUS 低，不占 EXTI|

ADC1/2 都能读上述 10、11 正输入。按表 185 属 Fast，无需 PC2_C/PC3_C 模拟开关。PC1 的 INN10 不用于本设计。ADC1 两路单端扫描，共用一条 DMA。禁止按 FT 标签给模拟脚加 5 V。以 `VDDA` 上的 VREF+ 为满量程，核实际最小参考、保护钳位和断电注入。与 `01_Power_Budget_and_BOM.md` §2 对齐，电池前端上臂 2 × 82 kΩ 串联、下臂 10 kΩ，比例 17.4，25.2 V → 1.448 V，45.4 V → 2.609 V，等效源阻约 9.43 kΩ，10 nF 时 τ ≈ 94 µs。核分压容差、浪涌、RC 建立时间、采样周期和连续切换串扰，按实板标定。`ESC_CURR` 量程未定，先查电调最大输出、零点及 V/A，再定分压或缓冲，不能直接接未确认电平。

**电源页接口契约**　按 `01_Power_Budget_and_BOM.md` §1 的 Q202 反相级和 Q201 开漏级，PE15 只标 `VTX_9V_EN`，高允许，低关闭。禁止把 EN 高压偏置接 PE15。电源页实图与网表仍须按下表验收。

|工况|PE15|电源页要求|
|---|---|---|
|电池在位且 +3V3 有效，复位/刷机/控制线释放|HZ，外部上拉|P 沟道 Q202 截止，R213 下拉使 Q201 截止，U202 自身 EN 网络允许启动，9 V 默认开|
|正常运行，未请求关断|高或释放|9 V 开，BF 初始状态与复位一致，防初始化低脉冲|
|请求关闭|低|Q202 导通，经 R212 使 Q201 导通，EN 拉低，9 V 关，查残压及 TX2/RX2 寄生供电。主控与独立接收机不掉电，使用图传接收链路时禁关|
|仅 USB|任意|9 V 输入无电，硬件不允许由 USB 拉起图传|
|+3V3 未建立或失电|HZ，上拉尚无效|核 Q201 栅极泄放、无回灌和电源建立时序，避免短暂误关。不能假定 MCU 失电等于带电复位|

### 3.4　电机、灯带与 DMAMUX1 并发预算

PD12–15 #59–62，依序 AF2 TIM4_CH1–CH4，整组同 GPIO D、同计时基准。PA8 #67 AF1 TIM1_CH1 专供 `LED_STRIP`。电机复位 HZ，预留弱偏置并按 ESC 空闲电平和双向周转实测选择，勿用单向缓冲或强拉阻阻断回读。灯带信号预设 47 kΩ 下拉，5 V 逻辑缓冲与输出使能须防复位闪烁。PA8 不兼作 MCO、USB SOF 或 IMU 中断。

按 DMAMUX1 通道 0–7 对应 DMA1 Stream0–7，8–15 对应 DMA2 Stream0–7 规划。下表的序号为**输出通道/流槽**，不是请求 ID 或 BF `dmaopt`。A、B 是二选一模板。三 SPI 一律按各同时占 RX 和 TX 估算，LED 一条，ADC1 一条。I²C 和六串口按 IRQ/轮询预算，USB 不占此表的通用 DMA 流。若固件另行启用串口、I²C、额外 ADC 或其他 DMA，须重排。

|MUX1|物理流|A 同口 Bitbang 双向|B 普通 Timer DMA 双向候选|
|---:|---|---|---|
|0|DMA1 S0|SPI1_RX|SPI1_RX|
|1|DMA1 S1|SPI1_TX|SPI1_TX|
|2|DMA1 S2|SPI2_RX|SPI2_RX|
|3|DMA1 S3|SPI2_TX|SPI2_TX|
|4|DMA1 S4|SPI3_RX|SPI3_RX|
|5|DMA1 S5|SPI3_TX|SPI3_TX|
|6|DMA1 S6|ADC1 扫描|ADC1 扫描|
|7|DMA1 S7|空|空|
|8|DMA2 S0|独立节拍 TIM8_CH1 候选，写 GPIOD_BSRR|TIM4_CH1 输出/捕获分时|
|9|DMA2 S1|保守预留 TIM8_CH2 候选，读 GPIOD_IDR|TIM4_CH2 输出/捕获分时|
|10|DMA2 S2|空|TIM4_CH3 输出/捕获分时|
|11|DMA2 S3|空|CH4 所需流槽，**请求可达性未证实**|
|12|DMA2 S4|空|若使用 DMAR burst，预留 TIM4_UP|
|13|DMA2 S5|TIM1_CH1 灯带|TIM1_CH1 灯带|
|14|DMA2 S6|空|空|
|15|DMA2 S7|空|空|

- **A 优先**　同口四位可按同一时基成组写 BSRR，周转后输入采样读 IDR，再逐位解码。仅改 PD12–15 的模式/输出，保留串口位。TIM8 内部节拍无需占 PC6/7 的 AF。两相重配同一流时 `6+1+1+1=9` 条，余 7。按两条分开预留 `6+1+1+2=10` 条，余 6。两相应错时开启，不能让一个外设请求同时驱动两个流。实际 BF 节拍 TIM、端口分组和流复用方式待核。
- **B 条件方案**　四 CC 请求各自收发分时，预算 `6+1+1+4=12` 条，余 4。若还常驻 UP，最多 13 条，余 3。单用 TIM4_UP 经 DMAR 成组更新 CCR1–4 可压缩发送预算，单向仅 9 条。**不得由 AF2 或剩余流数推断 TIM4_CH4 一定有独立 DMA 请求**。必须查 RM0433 DMAMUX1 请求表、对应 HAL 定义及 BF 映射，尤其 CH4 捕获和 burst 与遥测兼容性。UP 发送不解决第四路独立回读。无 CH4 请求或驱动不支持即禁用该四路普通双向路径，保留同口 A，不改引脚。
- 两列内非空流各自唯一，电机节拍和灯带不共用 TIM，故**静态流槽无重叠**。这是容量与分配证明，尚不能证明 BF 实际分配、可路由性和最坏延迟无冲突。全部请求编号、流选项、优先级、双向模式及灯带请求均**待 BF 4.5.2 源码/编译核验**。
- 放行时记录每个 owner、请求源、真实 DMA 控制器/Stream、IRQ 和空闲量。缓冲放 DMA 可达 SRAM，核缓存一致性及对齐，避开 DMA1/2 不可达的 DTCM。拆桨从保守速率同时跑四路回读、IMU DRDY、Flash 持续写、OSD 刷新、ADC、灯带和六串口，记录各路遥测错误率、丢采样、DMA 错误、日志完整性及示波器周转波形。

## 4　U1 全量表（1–100）

结构列 `S` 表供电脚（原表结构栏为横线），`B` 为专用 BOOT0，`RST` 内带弱上拉。FT/TT 后缀沿用原表，f 表 FM+、a 表模拟选项、u 表 USB 选项、h 表高速低压选项。NC 统一写 `—`，不创建同名 NC 网络。表中为 MCU 侧网络，端口扩展件两侧不得误短接。

|脚号|ST 引脚名|I/O 结构|网络名|模块|AF / 外设 / 通道|状态|
|---:|---|---|---|---|---|---|
|1|PE2|FT_h|—|备用|—|预留NC|
|2|PE3|FT_h|—|备用|—|预留NC|
|3|PE4|FT_h|—|备用|—|预留NC|
|4|PE5|FT_h|—|备用|—|预留NC|
|5|PE6|FT_h|—|备用|—|预留NC|
|6|VBAT|S|+3V3|备用域|供电|P1已固定|
|7|PC13|FT|—|备用|—|预留NC|
|8|PC14-OSC32_IN|FT|—|无 LSE|—|预留NC|
|9|PC15-OSC32_OUT|FT|—|无 LSE|—|预留NC|
|10|VSS|S|GND|数字地|地|P1已固定|
|11|VDD|S|+3V3|数字电源|供电|P1已固定|
|12|PH0-OSC_IN|FT|HSE_IN|晶体|OSC_IN|P1已固定|
|13|PH1-OSC_OUT|FT|HSE_OUT|晶体|OSC_OUT|P1已固定|
|14|NRST|RST|NRST|复位|低有效|P1已固定|
|15|PC0|FT_a|ADC_VBAT|电压|ADC123_INP10|新分配|
|16|PC1|FT_ha|ADC_CURR|电流|ADC123_INP11|新分配|
|17|PC2_C|TT_a|—|模拟开关|ANA|预留NC|
|18|PC3_C|TT_a|—|模拟开关|ANA|预留NC|
|19|VSSA|S|GND|模拟地|地|P1已固定|
|20|VREF+|S|VDDA|参考|外部参考|P1已固定|
|21|VDDA|S|VDDA|模拟电源|供电|P1已固定|
|22|PA0|FT_a|UART4_TX|模拟控制|AF8 UART4_TX|新分配|
|23|PA1|FT_ha|UART4_RX|模拟控制|AF8 UART4_RX|新分配|
|24|PA2|FT_a|—|备用|—|预留NC|
|25|PA3|FT_ha|—|备用|—|预留NC|
|26|VSS|S|GND|数字地|地|P1已固定|
|27|VDD|S|+3V3|数字电源|供电|P1已固定|
|28|PA4|TT_a|IMU_CS|IMU|GPIO CS#|新分配|
|29|PA5|TT_ha|SPI1_SCK|IMU|AF5 SPI1_SCK|新分配|
|30|PA6|FT_a|SPI1_MISO|IMU|AF5 SPI1_MISO|新分配|
|31|PA7|TT_a|SPI1_MOSI|IMU|AF5 SPI1_MOSI|新分配|
|32|PC4|TT_a|IMU_INT1|IMU|EXTI4|新分配|
|33|PC5|TT_a|—|备用|—|预留NC|
|34|PB0|FT_a|—|备用|—|预留NC|
|35|PB1|TT_u|—|备用|—|预留NC|
|36|PB2|FT_ha|—|备用|—|预留NC|
|37|PE7|TT_ha|UART7_RX|备用串口|AF7 UART7_RX|新分配|
|38|PE8|TT_ha|UART7_TX|备用串口|AF7 UART7_TX|新分配|
|39|PE9|TT_ha|—|备用|—|预留NC|
|40|PE10|FT_ha|—|备用|—|预留NC|
|41|PE11|FT_ha|—|备用|—|预留NC|
|42|PE12|FT_h|BEEPER|蜂鸣器|GPIO 高有效|新分配|
|43|PE13|FT_h|LED0_STATUS|状态灯|GPIO 低有效|新分配|
|44|PE14|FT_h|LED1_STATUS|可选状态灯|GPIO 低有效|新分配|
|45|PE15|FT_h|VTX_9V_EN|图传开关|GPIO PINIO1 高开|新分配|
|46|PB10|FT_f|—|备用|—|预留NC|
|47|PB11|FT_f|—|备用|—|预留NC|
|48|VCAP|S|VCAP_1|内部 LDO|C8|P1已固定|
|49|VSS|S|GND|数字地|地|P1已固定|
|50|VDD|S|+3V3|数字电源|供电|P1已固定|
|51|PB12|FT_u|FLASH_CS|Flash|GPIO CS#|新分配|
|52|PB13|FT_u|SPI2_SCK|Flash|AF5 SPI2_SCK|新分配|
|53|PB14|FT_u|SPI2_MISO|Flash|AF5 SPI2_MISO|新分配|
|54|PB15|FT_u|SPI2_MOSI|Flash|AF5 SPI2_MOSI|新分配|
|55|PD8|FT_h|UART3_TX|GPS|AF7 USART3_TX|新分配|
|56|PD9|FT_h|UART3_RX|GPS|AF7 USART3_RX|新分配|
|57|PD10|FT_h|—|备用|—|预留NC|
|58|PD11|FT_h|—|备用|—|预留NC|
|59|PD12|FT_fh|M1|电机 1|AF2 TIM4_CH1|新分配|
|60|PD13|FT_fh|M2|电机 2|AF2 TIM4_CH2|新分配|
|61|PD14|FT_h|M3|电机 3|AF2 TIM4_CH3|新分配|
|62|PD15|FT_h|M4|电机 4|AF2 TIM4_CH4|新分配|
|63|PC6|FT_h|UART6_TX|ESC / 通用|AF7 USART6_TX|新分配|
|64|PC7|FT_h|UART6_RX|ESC 遥测|AF7 USART6_RX|新分配|
|65|PC8|FT_h|USB_DETECT|插入检测|GPIO 输入|新分配|
|66|PC9|FT_fh|—|备用|—|预留NC|
|67|PA8|FT_fha|LED_STRIP|灯带|AF1 TIM1_CH1|新分配|
|68|PA9|FT_u|UART1_TX|接收机|AF7 USART1_TX|新分配|
|69|PA10|FT_u|UART1_RX|接收机|AF7 USART1_RX|新分配|
|70|PA11|FT_u|USB_DM|USB|AF10 OTG_FS_DM|新分配|
|71|PA12|FT_u|USB_DP|USB|AF10 OTG_FS_DP|新分配|
|72|PA13|FT|SWDIO|调试|AF0 JTMS-SWDIO|P1已固定|
|73|VCAP|S|VCAP_2|内部 LDO|C9|P1已固定|
|74|VSS|S|GND|数字地|地|P1已固定|
|75|VDD|S|+3V3|数字电源|供电|P1已固定|
|76|PA14|FT|SWCLK|调试|AF0 JTCK-SWCLK|P1已固定|
|77|PA15|FT|—|调试保留|复位 JTDI|预留NC|
|78|PC10|FT_ha|—|备用|—|预留NC|
|79|PC11|FT_h|—|备用|—|预留NC|
|80|PC12|FT_h|—|备用|—|预留NC|
|81|PD0|FT_h|—|备用|—|预留NC|
|82|PD1|FT_h|—|备用|—|预留NC|
|83|PD2|FT_h|—|备用|—|预留NC|
|84|PD3|FT_h|—|备用|—|预留NC|
|85|PD4|FT_h|—|备用|—|预留NC|
|86|PD5|FT_h|UART2_TX|数字图传|AF7 USART2_TX|新分配|
|87|PD6|FT_h|UART2_RX|数字图传|AF7 USART2_RX|新分配|
|88|PD7|FT_h|—|备用|—|预留NC|
|89|PB3|FT|SPI3_SCK|OSD|AF6 SPI3_SCK|新分配|
|90|PB4|FT|SPI3_MISO|OSD|AF6 SPI3_MISO|新分配|
|91|PB5|FT|SPI3_MOSI|OSD|AF7 SPI3_MOSI|新分配|
|92|PB6|FT_f|OSD_CS|OSD|GPIO CS#|新分配|
|93|PB7|FT_fa|—|备用|—|预留NC|
|94|BOOT0|B|BOOT0|启动|专用输入|P1已固定|
|95|PB8|FT_fh|I2C1_SCL|气压 / 外扩|AF4 I2C1_SCL|新分配|
|96|PB9|FT_fh|I2C1_SDA|气压 / 外扩|AF4 I2C1_SDA|新分配|
|97|PE0|FT_h|—|备用|—|预留NC|
|98|PE1|FT_h|—|备用|—|预留NC|
|99|VSS|S|GND|数字地|地|P1已固定|
|100|VDD|S|+3V3|数字电源|供电|P1已固定|

## 5　FC-Schematic-Drawer 页间接口清单

按交接书 §8 的工作项编号分组，不强制更改工程页号。反引号内为精确网络名。§4 是 U1 端的唯一命名基准。只在未连接的对应 U1 脚引出新接口，不改 P1 已有连接，不复制 U1。跨保护器、分压器、缓冲器、开关或串阻时两侧分网。新电源域名供后续页统一使用，额定电流、开关拓扑、线序和封装仍须单独确认。

|项 / 模块|MCU 信号网|电源、接口侧与执行条件|
|---|---|---|
|3 · IMU|`SPI1_SCK` `SPI1_MISO` `SPI1_MOSI` `IMU_CS` `IMU_INT1`|`IMU_3V3` `GND`，由 `+5V_SYS` 经低噪声 LDO 供电，USB 单供须可用。标旋转方向、核保留脚|
|4 · SPA06-003 条件主选 / I²C 焊盘|`I2C1_SCL` `I2C1_SDA`|`+3V3` `GND`，同一组上拉，标 3.3 V，气孔避光防风|
|5 · Flash|`SPI2_SCK` `SPI2_MISO` `SPI2_MOSI` `FLASH_CS`|`+3V3` `GND`，禁与 OSD 共片选|
|5 · OSD|`SPI3_SCK` `SPI3_MISO` `SPI3_MOSI` `OSD_CS`|`+5V_SYS` `GND`，滤波后端 `OSD_5V`。核仅 USB 时 OSD 用电预算。本地 `OSD_RESET_N` `OSD_CLKIN` `OSD_XFB`。如装回读缓冲，用 `OSD_SDOUT`。`CAM_VIDEO_IN` → `OSD_VIN` → `OSD_VOUT` → `VTX_VIDEO_OUT`，按参考电路端接耦合|
|6 · 接收机|`UART1_TX` `UART1_RX`|`+5V_BEC` `GND`，按模块电压确认，USB 默认不带外部负载|
|6 · 数字图传|`UART2_TX` `UART2_RX`，可选 `UART7_RX`|`+9V_VTX` `GND`，只接支持该电压的型号。可选接收输入与备用 RX7 焊盘不可同时驱动|
|6 · GPS|`UART3_TX` `UART3_RX`|`+5V_BEC` `GND` 仅用于支持 5 V 供电的模块|
|6 · 模拟控制|`UART4_TX` `UART4_RX`|`GND` `VTX_VIDEO_OUT`，单线控制优先 TX4，保留 RX4。视频设备供电按型号选择，禁止并接不同电源|
|6 · ESC 遥测|`UART6_TX` `UART6_RX`|`GND`，`UART6_RX` 直达遥测脚，不另命名同一网。与 DShot 回读相互独立|
|6 · 通用串口|`UART7_TX` `UART7_RX`|`GND`，丝印 3V3 LOGIC，不容忍 5 V|
|6 · USB-C|`USB_DM` `USB_DP` `USB_DETECT`|`USB_VBUS` `USB_CC1` `USB_CC2` `GND`，分压取自座端。若有数据串阻，座端用 `USB_DM_CONN` `USB_DP_CONN`|
|7 · ESC / ADC|`M1` `M2` `M3` `M4` `ADC_VBAT` `ADC_CURR`|插座接 `VBAT_RAW` `GND` `ESC_CURR` `UART6_RX` 及四路信号。受保护的 `VBAT_PROT` 分压至 `ADC_VBAT`，`ESC_CURR` 调理至 `ADC_CURR`。如串阻，外侧用 `ESC_M1` `ESC_M2` `ESC_M3` `ESC_M4`。连接器针号及观察方向随最终器件锁定|
|7 · 蜂鸣器|`BEEPER`|低侧开关输出 `BEEPER_NEG`，另引 `+5V_BEC` `GND`，区分自供寻机器触发线和地|
|7 · 灯带 / 指示|`LED_STRIP` `LED0_STATUS` `LED1_STATUS`|缓冲后 `LED_STRIP_5V_DATA`，外接 `+5V_BEC` `GND`。状态灯用 `+3V3`。电源指示仅跨供电域与地串限流，不占 GPIO|
|8 · 电源|`VTX_9V_EN`，复用第 6 项接口中的 `USB_VBUS` 取电|外部支路保险后 `VBAT_PROT` → 独立 `+5V_BEC` 和 `+9V_VTX`。`USB_VBUS` 与 `+5V_BEC` 分别防倒灌后经电源 MUX 输出 `+5V_SYS`，再生成 `+3V3`、`IMU_3V3`。全部共 `GND`，按 §3.3 真值执行|

P1 仅向新页复用 `+3V3` 和 `GND`，模拟参考按 P1 `VDDA` 理解。`HSE_IN`、`HSE_OUT`、`HSE_X`、`NRST`、`BOOT0`、`SWDIO`、`SWCLK`、`VCAP_1`、`VCAP_2` 不另作外设网。新页绘完重导出网表，比对 P1 每个原始端点均保留、41 个新网唯一、37 脚 NC、不把任意 `VBAT_RAW`、`VBAT_PROT`、`ADC_VBAT` 接到 Pin 6。

## 6　Betaflight 4.5.2 `config.h` 参考宏

**未编译、未实测草稿。待 BF 4.5.2 源码/编译核验。** 以下为移植时的候选拼写与取值，不代表已读取定义。检查每个宏在相应 tag 的实际引用及预处理结果。未被消费的宏即使编译成功也不能视为生效。不虚构厂家标识、官方板名、TIM 映射索引或 DMA 选项数值。

```c
#pragma once
#define SYSTEM_HSE_MHZ 16
#define USE_VCP
#define USE_USB_DETECT
#define USB_DETECT_PIN PC8
// USB FS DM=PA11, DP=PA12. Disable dedicated PA9 VBUS sensing.

#define USE_UART1
#define UART1_TX_PIN PA9
#define UART1_RX_PIN PA10
#define USE_UART2
#define UART2_TX_PIN PD5
#define UART2_RX_PIN PD6
#define USE_UART3
#define UART3_TX_PIN PD8
#define UART3_RX_PIN PD9
#define USE_UART4
#define UART4_TX_PIN PA0
#define UART4_RX_PIN PA1
#define USE_UART6
#define UART6_TX_PIN PC6
#define UART6_RX_PIN PC7
#define USE_UART7
#define UART7_TX_PIN PE8
#define UART7_RX_PIN PE7

#define USE_SPI
#define USE_SPI_DEVICE_1
#define SPI1_SCK_PIN PA5
#define SPI1_MISO_PIN PA6
#define SPI1_MOSI_PIN PA7
#define USE_GYRO
#define USE_ACC
#define USE_GYRO_SPI_ICM42605
#define USE_ACC_SPI_ICM42605
#define GYRO_1_SPI_INSTANCE SPI1
#define GYRO_1_CS_PIN PA4
#define GYRO_1_EXTI_PIN PC4
#define USE_EXTI
#define USE_GYRO_EXTI

#define USE_I2C
#define USE_I2C_DEVICE_1
#define I2C1_SCL_PIN PB8
#define I2C1_SDA_PIN PB9
#define USE_BARO
// SPA06-003, ID 0x11: existing SPL07_003 branch. Verify the extra 0x25 read on hardware.
// SDO pulled low selects the DPS310 driver's default 0x76.
#define USE_BARO_DPS310
#define BARO_I2C_INSTANCE I2CDEV_1

#define USE_SPI_DEVICE_2
#define SPI2_SCK_PIN PB13
#define SPI2_MISO_PIN PB14
#define SPI2_MOSI_PIN PB15
#define USE_FLASH
#define USE_FLASHFS
#define USE_FLASH_M25P16
#define FLASH_SPI_INSTANCE SPI2
#define FLASH_CS_PIN PB12

#define USE_SPI_DEVICE_3
#define SPI3_SCK_PIN PB3
#define SPI3_MISO_PIN PB4
#define SPI3_MOSI_PIN PB5
#define USE_OSD
#define USE_MAX7456
#define MAX7456_SPI_INSTANCE SPI3
#define MAX7456_CS_PIN PB6

#define USE_DSHOT
#define USE_DSHOT_TELEMETRY
#define USE_DSHOT_BITBANG
#define MOTOR1_PIN PD12
#define MOTOR2_PIN PD13
#define MOTOR3_PIN PD14
#define MOTOR4_PIN PD15
#define USE_LED_STRIP
#define LED_STRIP_PIN PA8
#define USE_ADC
#define ADC_INSTANCE ADC1
#define ADC_VBAT_PIN PC0
#define ADC_CURR_PIN PC1
#define USE_BEEPER
#define BEEPER_PIN PE12
#define LED0_PIN PE13
#define LED1_PIN PE14
#define USE_PINIO
#define USE_PINIOBOX
#define PINIO1_PIN PE15
```

### 气压计驱动与地址（SPA06-003 C30589048，条件主选）

- **核验方式与版本**：直接读取 [4.5.2 气压计目录 Contents API](https://api.github.com/repos/betaflight/betaflight/contents/src/main/drivers/barometer?ref=4.5.2)、[DPS310 驱动 API](https://api.github.com/repos/betaflight/betaflight/contents/src/main/drivers/barometer/barometer_dps310.c?ref=4.5.2) 和 [传感器层 API](https://api.github.com/repos/betaflight/betaflight/contents/src/main/sensors/barometer.c?ref=4.5.2)，解码 API `content`，没有读取不可靠的 raw 端点。保存为 `bf452_barometer_dps310.c`（blob SHA `96d9e1de57044c488ad472ba4da0fa338d36315e`）与 `bf452_sensor_barometer.c`（blob SHA `4900b2d111bb903f26066ce6f74b7ff079f70128`）。目录没有独立 SPA06/SPL06 驱动；不能据文件名缺失断言不支持。
- **原生识别成立**：SPA 原厂 Ver2.0 p.32 §7.10 明确 `0x0D=0x11`，不是 `0x10`。驱动第 67–73、325–327 行原生接受 `0x10` 与 `0x11`，后者常量名为 `SPL07_003_CHIP_ID`，SPA 会走此现成分支。`sensors/barometer.c` 第 87–91、136–150、262–269 行已核 `USE_BARO` + `USE_BARO_DPS310` + `BARO_I2C_INSTANCE I2CDEV_1` 的 I²C 路径，检测成功报告 `BARO_DPS310`，不另报告 SPA06。驱动第 53、396–398 行默认 **`0x76`**，不自动轮询 `0x77`；选后者时显式设 `DEFAULT_BARO_I2C_ADDRESS 0x77` 并检查已保存配置，默认地址 0 仅表示使用驱动默认值。
- **有效补偿寄存器和算法匹配**：SPA p.33 表 10 的 `0x10–0x21` 18 字节与 DPS310/SPL06-001 原有系数位域相同；SPA 另有 `0x22:c31[11:4]`、`0x23:c31[3:0]/c40[11:8]`、`0x24:c40[7:0]`，总 **21 个有效字节**。源码第 191–223 行逐位解码一致，第 291–301 行 `0x11` 分支含 `c40·Psc⁴` 与 `c31·Tsc·Psc³`，与 SPA pp.13–15 相符，温度仍为 `c0/2+c1·Tsc`；16 倍过采样 kP/kT=253952。不能用 `0x10` 的 18 字节三阶路径代替。
- **温度源匹配，旧说明作废**：SPA p.27 的 `0x07[7:4]` 为四位速率；p.28 的温度源是 `0x08[3] TMP_EXT`，0（内部 ASIC）为推荐值。驱动第 233–234 行对 `0x11` 不读 `0x28`，写 32 Hz/16 倍 `0x07=0x54`，复位后第 244 行只将 `0x08[2:0]` 置 7，保留 `TMP_EXT=0`。不得给 SPA 套用 SPL06-001 的 `0x07[7]=1` 要求。
- **不能签完全兼容的边界**：源码第 177–188 行对 `0x11` 读取 **22 字节**，9+9+4 的最后一块为 `0x22–0x25`；SPA 手册只定义到 `0x24`。多读的第 22 字节不参与补偿，但未定义地址的 ACK/连续读取行为未被手册保证，因此“原生接受 ID、有效寄存器及公式匹配”不等于“已证明完全无缺口”。SPA 目前是**条件主选而非无条件定稿放行**；首板必须验证末块读成功、21 有效字节稳定、`0x08[3]=0`、冷/热启动识别及对照温压。若在 `0x25` 拒收，需修正固件长度或改用可供货的原生器件，不能靠改 BOM 描述掩盖。另按 SPA p.9 温压转换总时长限制，验证 BF 32 Hz/16 倍设置下的实际数据更新率。尚未构建或上板。
- **离线交叉计算**：以独立展开式对 BF 的 Horner 压力式作 10,000 组固定种子（452）随机参数对照，最大双精度绝对差 `7.28e-12`；对 `c31` 全 4096 种 12 位编码验证拼接及符号扩展一致，`c40` 人工逐位核对。只证明表达式/位域对照，不替代实际 C 浮点执行、固件构建、I²C ACK 或硬件测量。
- **现货及库身份**：2026-12-19 11:21–11:25 UTC+8，SPA LCSC 库存 60050、1+ US$0.7449；JLC 海外库存字段 60481、1–9 US$0.7376、Extended / Standard Only / X-ray。系统库 `libraryUuid=0819f05c4eef4c71ace90d822a990e87`、`deviceUuid=0d8d3f89244f41b2b0620a0f755dfdbf`，封装 `LGA-8_L2.5-W2.0-P0.65_SPA06-003`。逐脚及 PDF、电气范围和完整价格证据见 [03 §§2、9](03_Peripheral_Circuits_and_LCSC_Parts.md)。
- **兜底如实对比**：额外经 [BMP280 API](https://api.github.com/repos/betaflight/betaflight/contents/src/main/drivers/barometer/barometer_bmp280.c?ref=4.5.2) 核 `USE_BARO_BMP280`（第 43 行）、默认 `0x76`、`0xD0` ID `0x58`（第 46–50、159–165 行）及该文件独立补偿路径，传感器层第 287–293 行有检测。BMP280 C83291 本次 LCSC/JLC 库存均 0，展示 1+ US$13.1478 / $12.9905，Extended，JLC 含不再生产的不可购提示；不是现货兜底，也不是按 SPA 脚表可直接替装。未虚称 BMP388 库存已查。优先在投板前实测 SPA 末块读取；若要求免此不确定性，先核实有货的具体 Bosch 料号及其手册，再由项目确认改料。

### 固件放行记录要求

1. 固定 4.5.2 与匹配的配置仓库版本，记录实际 commit、构建工具链、目标选择、配置差异。逐项查 H743 封装端口掩码、六 UART、SPI3 混合 AF、EXTI4、ADC1 双通道、USB 感知、HSE 设置及各驱动条件编译。核对 ICM-42605 的具体宏是否经共享 ICM426xx 驱动启用，OSD 的 MAX7456 路径能否识别 AT7456E。
2. 按实际 H7 timer 表生成 `TIMER_PIN_MAPPING` 或对应机制，核对 PD12–15 与 PA8 的 AF/序号、Bitbang 节拍、双向支持、DMA 请求及选项。保留构建日志、预处理输出和可用的 CLI `resource`、`timer`、`dma`、`status`、`diff all` 结果，和 §4 双向比对。
3. 单独配置电机顺序、IMU 朝向、ADC 比例与偏移、接收机协议和串口功能。验证 BEEPER 高有效、状态灯低有效、PINIO1 物理默认高。若未请求关闭时逻辑为 0，则设置反相使 0 对应物理高，关闭命令对应物理低。先测复位至运行全过程再绑定控制模式，防飞行中误关。
4. 限流上电，先做单 USB、双电源插拔、DFU、复位和图传关断测试。再测 IMU 连续采样、SPA06-003 ID 0x11 识别、0x22–0x25 末块读取与温压补偿、16 MiB 读写、模拟 PAL/NTSC、数字 MSP、六组 UART 环回和反相 SBUS。最后执行 §3.4 拆桨并发压测。无编译、实测数据前不承诺 DShot 速率、控制频率或无丢帧。

**文档自检边界**　已按本地 DS12110 Rev 7 表 9 与 P1 网表核验脚号、结构和原网名。表 4 共 100 行，P1 22、新分配 41、NC 37。以上检查不替代全图 ERC、实际电源页核验或固件测试。
