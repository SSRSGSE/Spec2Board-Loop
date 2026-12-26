# 30.5 标准版 Rev1｜LM76003 双路同步 Buck 最终 ECO

**状态：已完成本地 TI 手册核算、EasyEDA 系统库只读核验和 J4 footprint source 抽验。**

- 板框：36×36 mm；安装孔中心距：30.5×30.5 mm。
- 方案：B1 电机/灯带/状态灯改脚；双路 60 V 同步降压 `LM76003RNPR`（LCSC `C470958`）替代原 `U201/U202` 异步 Buck。
- 手册依据：本地 `03_Datasheets/Evaluated_Candidates/LM76003_TI_60V_SyncBuck_UpgradeOption.pdf`，TI `SNVSAK0A` Rev A，页码按 PDF 页码。
- EasyEDA：桌面端 4.1.140，系统库只读，owner `libraryUuid=0819f05c4eef4c71ace90d822a990e87`。本 ECO 未修改原理图、工程库或系统库。

## 1. LM76003RNPR 精确脚位与封装

系统库实时命中：

|项目|值|
|---|---|
|器件|`LM76003RNPR`，supplierId/LCSC=`C470958`|
|libraryUuid|`0819f05c4eef4c71ace90d822a990e87`（系统库 owner；search 返回的 `libraryUuid` 字段为空是网关响应字段行为，不是另一个库）|
|deviceUuid|`74d3ce92d1a04810a813ebcc27eedd1b`|
|symbolUuid|`bb522891297e45c8bd1a0b57bca122b5`|
|footprintUuid|`92cb9fb07c014c0380ffe6efd8746ad1`|
|封装名|`WQFN-30_L6.0-W4.0-P0.50-BL-EP`|
|3D model|`89cefff5804c4545a307e095cee75711` / `WQFN-30_L6.0-W4.0-H0.8-P0.50-BL-EP`|

按 SNVSAK0A p.3–4，WQFN-30 顶视脚定义如下；未列出的 NC 也必须按手册处理，不可接信号：

|脚|名称|电气定义 / 原理图接法|
|---:|---|---|
|1–5|SW|五脚内部同一 SW 节点，接对应输出电感输入端；缩短、加宽、高 di/dt 铜箔。|
|6|BOOT|接 `CBOOT=470 nF` 至 SW；X5R/X7R，额定 ≥6.3 V，靠近 BOOT/SW。|
|7|NC|内部不连接；按 TI 接地铜以改善散热/可靠性，不接信号。|
|8|VCC|内部偏置 LDO 输出；接 `CVCC=1.0–2.2 µF/10 V`（推荐 2.2 µF）至 AGND，禁止外部负载。|
|9|BIAS|可选偏置 LDO 输入；本项目 5 V 路接自身 `VOUT_5V`，9 V 路接自身 `VOUT_9V`，各加 `CBIAS=1 µF` 至地。两路均 ≥3.3 V，不接地。|
|10|RT|电阻至 AGND 设频率；500 kHz 用 79.07 kΩ，推荐 79.0 kΩ/1% 或 79.1 kΩ/0.1%。不可短地。|
|11|SS/TRK|外部 CSS 至 AGND；内部 6.3 ms 时可悬空。本 ECO 采用 22 nF，目标约 11 ms，降低图传/大电容启动冲击。|
|12|FB|反馈分压中点；必须远离 SW/BOOT/VIN。|
|13–15|AGND|模拟地；反馈、EN、RT、SS/TRK 的安静地回 AGND，再单点接系统地。|
|16|PGOOD|开漏 Power Good；用 10–100 kΩ 上拉到合适逻辑电源，不能超过推荐 PGOOD 工作电压。|
|17|SYNC/MODE|不可悬空。接 AGND = Auto/DCM/PFM 轻载高效率；接逻辑高 = FPWM；接外部时钟 = 同步并强制 PWM。|
|18|EN|精密使能，不能悬空；高于约 1.204 V 开启，低于约 0.3 V 关闭。|
|19|NC|内部不连接；接地铜改善散热/可靠性。|
|20–22|PVIN|全部接 `VBAT_PROT`/输入电源；输入陶瓷电容必须紧贴 PVIN 与 PGND。|
|23|NC|内部不连接；接地铜。|
|24–26|PGND|功率地；接 CIN/COUT 地和 EP，走最短回流。|
|27–30|NC|内部不连接；接地铜改善散热/可靠性。|
|EP/DAP|EP|低阻接 AGND/系统地，必须焊接；至少 4×4 热过孔，优先按 TI p.43 的 10×10、≥12 mil 热过孔阵列能力评估。|

**关键额定边界：** PVIN 工作 3.5–60 V，绝对最大 65 V；FB/RT/SS ≤5 V；SYNC ≤5.5 V；VCC ≤5.5 V；BIAS 工作输入上限为 `min(VIN+0.3 V, 24 V)`，绝对最大为 `min(VIN+0.3 V, 30 V)`（SNVSAK0A p.5）。

## 2. 双路 5 V / 9 V 参数核算

### 2.1 500 kHz 与最小导通/关断时间

TI 数据表 p.8 给出：`tON-MIN=65 ns typ / 95 ns max`，`tOFF-MIN=95 ns typ / 130 ns max`；频率超过边界时器件会自动 foldback，但设计不能依赖 foldback 作为正常工作点。

本 ECO 固定 **500 kHz**。手册频率公式为：

```text
RT(kΩ) = 38400 / (fSW(kHz) − 14.33)
RT(500 kHz) = 79.066 kΩ
```

手册 Table 1 同时直接列出 500 kHz = 79.07 kΩ；因此旧文档中把 LM76003 套用成 193.6 kΩ 的数值错误，必须删除。RT 取 79.0 kΩ（1%）或 79.1 kΩ（0.1%）。RT 悬空也为约 500 kHz，但 Rev1 不采用悬空，保留可测/可调电阻。

|工况|理论时间|与最坏 `tON-MIN=95 ns` / `tOFF-MIN=130 ns` 比较|
|---|---:|---|
|25.2 V → 5 V，500 kHz|`ton=396.8 ns`|比 95 ns 多 301.8 ns，安全裕量充分|
|11 V → 9 V，500 kHz|`toff=363.6 ns`|比 130 ns 多 233.6 ns，安全裕量充分|
|25.2 V → 9 V，500 kHz|`ton=714.3 ns`|比 95 ns 多 619.3 ns|
|25.2 V → 5 V，500 kHz|`toff=1603.2 ns`|比 130 ns 多 1473.2 ns|

不升到 600 kHz：600 kHz 虽在名义上可行，但会缩小高压 5 V 路的最小导通时间裕量，也会增加开关损耗和 EMI；30.5 小板优先保留 500 kHz。

### 2.2 FB 分压

TI 内部 FB 参考典型值 `VFB=1.006 V`，全温限值 `0.987–1.017 V`（SNVSAK0A p.6）。公式：

```text
VOUT = VFB × (1 + RFBT/RFBB)
```

按推荐 `RFBT=100.0 kΩ`、1% 或更好、≤100 kΩ：

|轨|理想 RFBB（以 VFB=1.006 V）|推荐采购值|典型输出（1.006 V）|备注|
|---|---:|---:|---:|---|
|5 V|25.188 kΩ|25.2 kΩ（优先；可用 25.5 kΩ E96 作为 AVL）|4.998 V（25.2 kΩ）；4.951 V（25.5 kΩ）|25.2 kΩ 时典型误差约 −0.04%；25.5 kΩ 仍约 −0.98%，处在 1% 目标边界，首选 25.2 kΩ。|
|9 V|12.584 kΩ|12.6 kΩ（优先；12.7 kΩ 可作 AVL）|8.990 V（12.6 kΩ）；8.927 V（12.7 kΩ）|12.6 kΩ 时典型误差约 −0.11%；首选 12.6 kΩ。|

`RFBT/RFBB` 使用 1% 或更好、≤100 ppm/°C。FB 分压、CFF 紧贴 FB/AGND，VOUT sense 从电感后端/负载安静点取样。不能沿用原异步 Buck 的反馈阻容或 COMP 网络。

### 2.3 CFF、CBOOT、VCC、BIAS、CSS

- **CFF：** TI p.29 对低 ESR 陶瓷输出给出的实测起始值为 `47 pF C0G`，并要求并联在 RFBT 两端。5 V / 9 V 两路均先放 47 pF C0G/NP0；若实际 COUT、ESR 或 Bode 测试显示相位裕量不足，再按 TI Eq.25–26 重新求值，不把 47 pF 当作不经测试的最终闭环保证。TI 的说明是低 ESR 全陶瓷可能降低相位裕量，高 ESR 电容则可能不需要 CFF。
- **CBOOT：** `470 nF`，X5R/X7R，额定 ≥6.3 V，BOOT–SW 之间；不接地。
- **CVCC：** 每颗 `1.0–2.2 µF/10 V`，推荐 2.2 µF，VCC–AGND，靠近脚 8。
- **BIAS：** 5 V 路 `BIAS=VOUT_5V`；9 V 路 `BIAS=VOUT_9V`。两者均在推荐 3.3–18 V 自偏置范围内，且远低于 BIAS 24 V 工作上限。每路 `CBIAS=1 µF` 至 AGND；若实测输出尖峰明显，可在 VOUT 与 BIAS 间预留 1–10 Ω 串联位。不要把 9 V 路 BIAS 接到可能超过 24 V 的输入，也不要无理由接地。
- **CSS：** 22 nF 对应 TI 11 ms 设计示例（`CSS=ISSC×tSS`，ISSC≈2 µA；p.29）。若图传容性负载/启动浪涌仍偏大，可试 33 nF（约 16.5 ms）或 39 nF（约 19.5 ms）；不能小于使启动时间低于内部 6.3 ms 的边界。首次样机建议 22 nF，示波器验证 EN、VOUT、IL 与 PGOOD。
- **SYNC/MODE：** 默认接 AGND，采用 Auto/DCM/PFM 以降低轻载损耗；若图传/射频对固定频率纹波更敏感，才将其接逻辑高启用 FPWM，并重新测轻载效率、热和 EMI。SYNC/MODE 绝不可悬空；不用外部时钟时不放原异步 COMP 相关网络。

### 2.4 EN / UVLO 与 PE15 控制

手册推荐 EN 分压公式：`VIN_UVLO_RISE = VENH × (RENT+RENB)/RENB`，其中 `VENH typ≈1.218 V`；`VENH` 电气表典型约 1.204 V，下降阈值典型约 0.99 V。

- 原 `62 kΩ / 10 kΩ` 若从 VBAT 直接分压，开启阈值约 `8.67 V`、关闭阈值约 `7.13 V`（采用 1.204/0.99 V），不是 5 V UVLO。它可作为 9 V Buck 的电池欠压起点，但必须在实际 VBAT 范围与 PE15 控制逻辑下实测。
- 若产品目标是约 5 V 电池开启，按 TI 例程取 `RENB=100 kΩ`、`RENT=315 kΩ`，则上升约 `5.00 V`、下降约 `4.11 V`；但这会改变原 62/10 的功耗与阈值，需产品确认后再选。
- `PE15 / VTX_9V_EN` 只通过现有 `Q202→Q201` 开漏级对 EN 节点实现拉低关断/释放开启：Q201 的漏极接 EN 分压中点，源极接 AGND；Q202 由 PE15 驱动并按当前 B1 极性使 Q201 在“关”时确实导通。EN 不可被推挽高电平硬驱，避免与 VIN 分压冲突；核对 Q201/Q202 的 VCE/VGS、漏电和失电状态。
- **删除 `D202/D203`**（原异步/异步控制二极管）以及 6 颗 `COMP` 阻容；LM76003 内部补偿，不保留原 COMP 网络占位。EN 逻辑修改后必须以电源限流台架验证 VIN 上升、VIN 下降、PE15 高/低、MCU 复位和 9 V 图传启动时序。

## 3. 电感性价比和饱和门槛复查

### 3.1 真实故障门槛

LM76003 的高侧峰值限流 `IHS_LIMIT=4.35 A min / 5.5 A typ / 6.8 A max`，低侧限流 `ILS_LIMIT=3.4 / 4.2 / 5.3 A`；数据表明确说明比较器/驱动延迟会使闭环实际峰值限流可能高于内部比较器测得值。TI p.27 还明确要求电感额定能力高于 HS current limit，并留硬饱和余量。

因此本设计的真实放行门槛不是“额定电流 3.5 A”，而是：

1. 电感在最高工作温度、最大偏流和容差下，软饱和/降感点至少覆盖 `6.8 A + 开关限流延迟期间的电流增量`；
2. 不能用仅 6.55 A 的典型 Isat 直接宣称覆盖 6.8 A max；
3. 首样用限能电源、电流探头测 5 V/9 V 满载、输入高端、启动、过载和短路 hiccup，确认无周期积流；
4. 设计保守首选仍是 Coilcraft XAL7030-103MEC，或使用更大封装/更高实测余量的替代品。

### 3.2 候选比较

|器件|EasyEDA / LCSC|尺寸与系统库 UUID|电气资料|成本/结论|
|---|---|---|---|---|
|Coilcraft `XAL7030-103MEC`|C19191652|7.5×7.5 mm；deviceUuid `018cf9e79edc491eb246fc3bdcf6b3ed`；footprintUuid `574a0ca4f12c498182517f5cca3696e2`；`IND-SMD_L7.5-W7.5_XAL7030`|10 µH ±20%；Irms 5.3 A；Isat 7.7 A；DCR 60.4 mΩ|LCSC 页面当前显示 7.7 A Isat、5.3 A、60.4 mΩ，但价格约 USD 5.68，明显超出目标成本；仍是首版保守 baseline。|
|Coilank `AAPS0650M100A`|C54425757|7.7×6.6 mm；deviceUuid `854e6f53687f4239a184bc31e83405e0`；footprintUuid `265148c6765840bea063104e3c99061d`；`IND-SMD_L7.7-W6.6_AAPS0650M`|10 µH ±20%；温升电流 4.55 A；Isat 6.55 A；DCR 54.3 mΩ；AEC-Q200|LCSC 页面确认规格，但本次页面文本未给可靠价格/库存数，不能承诺 USD 0.3–1.2 或现货。按 6.55 A < LM76003 6.8 A max，只能列成本验证候选，**不直接替换 XAL 放行**。|
|Coilank `AAPS0730M6R8F`|C49261510|7.8×7.6 mm；deviceUuid 未在本轮精确 MPN search 返回；EasyEDA 可见同查询命中但不作为本 ECO UUID|6.8 µH；额定 6.8 A；Isat 11 A；DCR 42.5 mΩ；LCSC 页面确认规格|若成本/库存合适，电流余量优于 AAPS0650，但 6.8 µH 会增加纹波，必须重算/实测环路；不可直接作为 10 µH drop-in。|
|DMBJ `PNLS8040-100M`|C2849554|8×8 mm；deviceUuid `5fb50c9475384456bb8217b195581ac6`；footprintUuid `79b93ba75a77447681a9962597ec4dba`；`IND-SMD_L8.0-W8.0`|10 µH ±20%；4.3 A；Isat 4.3 A；DCR 40 mΩ|低 DCR 但远低于 6.8 A 峰值门槛，淘汰。|
|Bourns SRP7030/SRP7050|系统库精确 MPN 查询无命中|—|本轮未能从系统库和可读供应页面确认目标 MPN 的 UUID/价格|不能编造 UUID 或价格，暂不列 AVL。|

**成本结论：** 本轮 `easyeda-gateway_eda_library` + `webfetch` 没有证实一个同时满足“7×7/8×8、10 µH、Isat ≥6.5–7.5 A、USD 0.3–1.2、现货”的完整可采购替代。`AAPS0650M100A` 是最接近的 10 µH 尺寸候选，但 6.55 A 低于 LM76003 6.8 A max；不应为了单价直接放行。Rev1 首样建议继续 `XAL7030-103MEC`，并将 AAPS0650M100A 作为采购询价/热态偏流样品，不改电气基线；若供应确认并实测软饱和满足 6.8 A + 延迟裕量，再评估替换。

## 4. EasyEDA 系统库实时核验

`libraryUuid` 对所有下表统一为系统库 `0819f05c4eef4c71ace90d822a990e87`；网关 search 响应中的 `libraryUuid:null` 是当前系统库返回格式，不能写成未知库。

|位号/器件|supplierId|deviceUuid|symbolUuid|footprintUuid / 封装|
|---|---|---|---|---|
|U201/U202 `LM76003RNPR`|C470958|`74d3ce92d1a04810a813ebcc27eedd1b`|`bb522891297e45c8bd1a0b57bca122b5`|`92cb9fb07c014c0380ffe6efd8746ad1` / `WQFN-30_L6.0-W4.0-P0.50-BL-EP`|
|U203 `TLV75733PDYDR`|C22399950|`4f5e4a16350f485093d4adcaf60fe764`|`377af1429d2b405aa5cbdb24a8c4dd4d`|`5944c5825583485fba0a173ec973f360` / `SOT-23-5_L2.9-W1.6-P0.95-LS2.8-BL-EP`|
|U7 `TPS3805H33DCKR`|C353031|`8bd91ec65c2e45f6ac261bf07590b578`|`f006f111f1474bc0a87be66694d46b15`|`b239955e251743669494532c3d7fe384` / `SC-70-5_L2.0-W1.3-P0.65-LS2.1-BL`|
|U3 `W25Q128JVPIQ_C190862`|C190862|`945a46b7fc7441258e4a79a95a9e825d`|`e71b25af0d3b45e9ac5840647b0c15dd`|`9059586b8e0c4e2ba21b2ac2c1eb066b` / `WSON-8_L6.0-W5.0-P1.27-BL-EP`|
|L201/L202 `XAL7030-103MEC`|C19191652|`018cf9e79edc491eb246fc3bdcf6b3ed`|`0a1c57213eb7459f9b5ebfd92cdcb5ee`|`574a0ca4f12c498182517f5cca3696e2` / `IND-SMD_L7.5-W7.5_XAL7030`|
|J4 器件 `SM08B-SRSS-TB(LF)(SN)`|C160407|`647edb79ddb64643bfb12e32faa69ef8`|`9a1dadabbd1143f5889514b03b7f089e`|当前绑定 `b9de8a943b414060b8b36520a9a91904`，名称 `CONN-TH_SM08B-SRSS-TB-LF-SN`，**错误，不得沿用**|
|J4 正确 SMD footprint 候选 `SM08B-SRSS-TB`|C20575035（同 JST SH 1×8、1.0 mm 卧贴系列）|`6525bd8e4f024c1686b10b104ab78bca`|`5fad02b67dc545e1bb6f92c0616a868a`|`7588b2f346e34ab1b888ebdf544e356d` / `CONN-SMD_8P-P1.00_SM08B-SRSS-TB`|

### J4 source 抽验结论

对 `libraryUuid=0819f05c4eef4c71ace90d822a990e87`、`uuid=7588b2f346e34ab1b888ebdf544e356d` 调用只读 `get_source`：

- source 为 `FOOTPRINT`，顶层 PAD 共 10 个：8 个信号焊盘 `num=1…8`，加两侧固定焊盘 `num=9/10`；
- 所有 PAD `layerId=1`（Top），信号 pad 约 0.6×1.55 mm，固定焊片约 1.2×1.8 mm；
- `hole=null`，无通孔钻盘；
- 名称为 `CONN-SMD_8P-P1.00_SM08B-SRSS-TB`，不是 `CONN-TH`；
- C160407 原绑定 footprint source 的 `ATTR Name` 是 `CONN-TH_SM08B-SRSS-TB-LF-SN`，并且 8 个信号 pad 的 `hole` 对象存在，明确不能作为 Rev1 J4。

ECO 做法：保留 J4 物料 C160407，改用经 source 抽验的顶层 `7588b2f...` footprint 或由绘图会话按 JST 原厂 land pattern 生成等效 footprint；不要仅把旧 TH footprint 改名。完成后核 pin 1 方位、两侧固定焊片、插头外壳/cable keepout、paste/mask 和 1:1 实物插合。

## 5. 给 `FC-Schematic-Drawer` 的终版 ECO 工单

1. **机械基准：** PCB outline 固定 36.00×36.00 mm；安装孔中心距固定 30.5×30.5 mm；四个 Ø7 mm keepout；六层板规划不变。
2. **F201：** 删除板载 F201 贴装位和 BOM line；`VBAT_RAW` 与 `VBAT_PROT` 合并为同一 net，重接 R42-1、W33-1、Buck/TVS/ADC 等原 VBAT_PROT 端点；图纸注明外部电池支路采用用户线束高分断 DC fuse，保护器件不随 FC 装配。
3. **B1 电机：** M1/M2/M3/M4 改为 PE9/PE11/PE13/PE14 = TIM1_CH1..CH4；释放 PD12–PD15 为真 NC。LED0/LED1 改 PE2/PE3，低有效；LED_STRIP 改 PB0 = TIM3_CH3，PA8 真 NC。USB/UART/SPI/ADC/HSE 不改。
4. **J1：** 删除 HC-PZ127-7.2L-1×5PZ 及 TH footprint；改为 PCB-only 五个 1.27 mm 探针 pad，顺序 `VTref / SWDIO(PA13) / GND / SWCLK(PA14) / NRST`；VTref 仅 sense，禁止调试器反向供电。
5. **U203：** 替换为 `TLV75733PDYDR` C22399950，使用 exact `SOT-23-5_L2.9-W1.6-P0.95-LS2.8-BL-EP`，核 IN/GND/EN/OUT/NC 和 EP 接地；重放 C221/C222；主轨连续起步限制仍按 ≤300 mA，完成热测后再修订。
6. **U7：** 替换为 `TPS3805H33DCKR` C353031，SC-70-5 exact BL footprint；核两路监控、RESET 极性、5 µs timeout 和商业温度 −40…+85 °C 是否获批准。
7. **U3：** 替换为 `W25Q128JVPIQ_C190862` WSON-8 exact device/footprint；逐 pin 核 SPI、/WP、/HOLD、QE、JEDEC ID 与 EP/焊盘，不把 SOIC-8 land pattern 叠用。
8. **J4：** 器件继续 C160407；删除错误 `CONN-TH_SM08B...` footprint，换 `CONN-SMD_8P-P1.00_SM08B-SRSS-TB`（8 signal pads + 两侧 retention pads、无 signal drills），核 1 脚方向和插拔净空。
9. **U201/U202：** 两颗替换为 `LM76003RNPR` C470958 exact WQFN-30。每路按本 ECO 的 30 脚定义、500 kHz/79.07 kΩ RT、FB 分压、CFF/CBOOT/CVCC/CBIAS/CSS、EN/PGOOD、AGND/PGND/EP 施工；每路 10 µH 电感先用 XAL7030-103MEC baseline；删 D202/D203 和全部六颗原 COMP 阻容，不能把原异步补偿网络接到 LM76003。
10. **电感成本候选：** AAPS0650M100A 只作为询价/热态样品候选，因 Isat 6.55 A < LM76003 6.8 A max 不得直接替代；任何 6.8 µH 候选必须重新算纹波、峰值、COUT、EMI 和环路。
11. **被动件缩小：** 仅 22 颗已审非敏感 0603 改 0402：`R2 R8 R10 R11 R12 R14 R19 R20 R22 R23 R53 R56 R201 R202 R208 R210 R211 R212 R213 R217 R221 R224`。保留所有 FB/current/USB-limit/threshold 分压、COMP/CFF、C0G、HSE load、50 V/25 V MLCC、输入输出大电容封装与电压等级。
12. **验收：** ERC/DRC；B1 逐脚网表；LM76003 exact pinout；EN 高低与 UVLO；5 V/9 V 满载、启动、负载阶跃、短路 hiccup、ILIM/电感热态降感；U203/U7/U3 continuity；J4 source/1:1 插合；W-pad CAM；四孔机械冲突；逐面 courtyard；36×36 mm 六层 DRC。未完成上述测量不得签投板。

## 6. 证据与限制

- TI 参数均来自本地 `LM76003_TI_60V_SyncBuck_UpgradeOption.pdf`（SNVSAK0A Rev A）；关键页：p.3–4 脚位，p.5–8 额定/电气/时序，p.15–20 EN/BIAS/SS/RT/CFF，p.24–30 应用和公式，p.42–46 布局/热。
- WebFetch：LCSC `C19191652` 页面确认 XAL7030-103MEC 7.5×7.5 mm、10 µH、5.3 A、Isat 7.7 A、DCR 60.4 mΩ；`C54425757` 页面确认 AAPS0650M100A 7.7×6.6 mm、10 µH、4.55 A、Isat 6.55 A、DCR 54.3 mΩ；`C2849554` 页面确认 PNLS8040 8×8 mm 但 Isat 4.3 A；`C160407` 页面确认 JST SM08B-SRSS-TB(LF)(SN) 是 SMD、1×8、1.0 mm pitch、right-angle 并带 auxiliary solder pin。
- 本轮没有得到 AAPS0650M100A 的可核价格/库存数字，因此没有把它写成已满足 USD 0.3–1.2 的现货替代。
- EasyEDA system library 只读查询成功；没有执行任何 schematic/library write。
