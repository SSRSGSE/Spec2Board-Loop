# Rev1 30.5 标准版：替代料、36×36 mm 面积计划与 ECO

**结论状态：部分闭合，禁止直接冻结 PCB/BOM。** 用户已拍板：30.5×30.5 mm 安装孔距平台、板框固定按 36×36 mm；移除板载 F201；电机按 B1；主 Buck 继续异步 TPS54360B。本文只给出经现有输入/页面能支持的推荐与验证门槛。EasyEDA gateway 当前返回 `EDA_NOT_CONNECTED`，所以系统库 UUID / footprint source 的本轮复查和完整替代设备 UUID 没能完成；不能以旧回执伪称本轮验证或编造库 ID。未修改原理图和库。

## 执行摘要

|项目|Rev1 决定 / 结论|采购/布局状态|
|---|---|---|
|主控 U1|保留 STM32H743VIT6；可评估带卷盘后缀 `STM32H743VIT6TR`，LCSC C5271084，LQFP-100 (14×14 mm)|该具体替代只在 LCSC 页面有 1 件；JLC 显示 5 件 Extended。不是足够量的现货方案。库存差异与其余相似料须购前复查。系统库 device UUID 未取回。|
|主 LDO U203|优先 `TLV75733PDYDR`，C22399950，SOT-23-5 带 EP，同系列 3.3 V / 1 A|LCSC 15,560，5+ $0.2997；JLC Extended 15,640。新脚位：1 IN、2 GND、3 EN、4 NC、5 OUT、EP 接地；原 DRV 封装不能复用。仍须热验证。|
|双轨监控 U7|商业级 `TPS3805H33DCKR`，C353031，SC-70-5|LCSC 5,137，1+ $1.0917；JLC Extended 5,137。用途是 OSD 电源良好信号，不接 MCU NRST；工作温度转为 −40…+85°C（非车规 −40…+125°C）。|
|J1 SWD|删除旧直插，改 5 个 1.27 mm 间距裸探针 pad；顺序沿用 1 VREF、2 SWDIO、3 GND、4 SWCLK、5 NRST|零连接器物料费与立高；按同一包络预算省 9.72 mm²，约 10 mm²，不计未量测的夹具空间。探针力/间距需实物验证。|
|L201/L202|优先保留 10 µH 并用 Coilcraft XAL7030-103MEC C19191652；紧凑 7.5×7.5 mm|原厂表列 Isat 7.7 A，刚超过 7.2 A 目标；Irms 5.3 A (40°C rise)，LCSC 131、USD 5.683 起，JLC Extended 131。高价、饱和 margin 有限，仍需热态/电感降额复核；不是“无风险放行”。|
|J4|保持正规 JST `SM08B-SRSS-TB(LF)(SN)` C160407，但必须重画正确卧贴 SMD land pattern|本体库存不构成 footprint 放行。原网表 `CONN-TH_...` 封装已审出错误信号 pad/drill 属性；不可沿用。|
|36×36 占板|保留异步：网表包络估算 **85.25% → 83.81%**；另换 WSON 闪存 **83.22%**。若将 CE201 外置并释放板载大圆位，WSON 情景 **78.30%**。当前方案不能签核 ≤75%。|双面孔后净面积按指定口径 2,284.1 mm²。实际占板率仍需布局和逐面 DRC 确认；详见 §4 的口径、缺口和下一档整改。|

## 1. 供货快照与器件决策

库存时间：本次页面读取于 2026-12-25（UTC+8）。LCSC 页面价格是当前可见 USD 梯度起价，不代表单颗价/含税价；JLC overseas stock 与 LCSC inventory 是独立快照，不相加、不保证 PCBA 工厂可用。所有页面数据均需下单前刷新。

|功能 / 推荐|LCSC supplierId；封装；库存 / 价格快照|JLC 分类 / 库存|相容性及需满足的前提|
|---|---|---|---|
|U1 STM32H743VIT6TR|C5271084；LQFP-100 (14×14)；1 件，USD 8.3838 起|Extended，5 件|TR 为卷带交付后缀，LQFP-100、H743VI、2 MB Flash、480 MHz 与现 BOM 本体相同。页面现货远不足量产；不得以 C529058 = 0 推导该 TR 料有足够现货。LCSC/JLC 快照分开看。系统库里所有 VIT6 命中及 `libraryUuid/deviceUuid` 本轮未复核。|
|U203 TLV75733PDYDR|C22399950；SOT-23-5；15,560 件，USD 0.1536 起|Extended，15,640 件|同 TI TLV757P 系列，固定 3.3 V、额定 1 A、最大 VDO 475 mV（3.3 V 型，1 A 条件），陶瓷电容支持、EN/软启动/放电/限流热关断；比 4.5 V 最低输入留约 0.725 V (未扣输出误差)。需使用准确 DYD pinout footprint，不能把原 DRV 6-pin EP land pattern 直接套用。热阻原厂 JESD 值：DYD 92.5°C/W；DR​​V 100.2°C/W；PDBVR 231.1°C/W。该 LDO 在 5 V→3.3 V、622 mA 时线性损耗约 1.06 W（忽略 IQ），封装温升数量级约 98°C；仍须限载/加热设计，不得承诺其 1 A 连续板级输出。|
|替代评估 AP2114H-3.3TRG1|C150716；SOT-223；10,270 件，USD 0.1328 起|Extended，10,395 件|商页明确 1 A、SOT-223、6 V 输入；但本次没拿到能确认 4.5 V / 1 A 最大 dropout 及具体脚位的原厂对应表格，不列为即插即用推荐。必须先确认最大压差、陶瓷稳定条件、精确 pinout/热曲线。|
|U7 TPS3805H33DCKR|C353031；SC-70-5；5,137 件，USD 0.703 起|Extended，5,137 件|TI 原厂 TPS3805 双监控器功能：VDD / SENSE 任一低于门限时 RESET 拉低，5 µs timeout，3.05 V preset，push-pull；与 QDCKRQ1 同为 SC-70-5 pinout 候选。商业温度 −40…+85°C vs 车规 Q1 −40…+125°C；如需高温操作优先订原 Q1 件或由系统要求方书面批准降级。输出逻辑、上拉/下游 VIH 与电源域不变前提需核。|
|J1 推荐：test pads|不需要 supplierId / library UUID|不使用 SMT 分类|5 pads，建议中心距 1.27 mm，尺寸/探针 geometry 按夹具实测；顺序：VTref (sense-only)、SWDIO (PA13)、GND、SWCLK (PA14)、NRST。VREF 禁止调试器反向供电，绝不可接目标板供电脚。现有 J1 的 pin map 在网表中可确认。连接器备选 `PZ127-2-03-S` C3975186 是垂直 2×3 SMD，不是 1×5、也不是低矮卧贴；不能用“同 pitch”声称直接替代。|

**LDO 具体功耗提醒：** 01 文档主轨预算常规 251 mA、压力 512 mA、极限 622 mA。理想耗散 `(Vin−3.3)V × I`：Vin=5.0 V 时分别约 0.427 / 0.870 / 1.057 W；Vin=5.25 V 时 0.489 / 0.998 / 1.213 W。换 DYD 只改变封装/脚位和热阻小幅变化，不能解除系统限制。01 文件自身建议实际主轨连续起步 300 mA 并测结温；Rev1 不应把 1 A 标称写成板级 1 A 连续。

### 采购价、原件与边界

|C 号 / 状态|LCSC 本次阶梯价（USD/件）|JLC 海外库存|
|---|---:|---:|
|[C5271084](https://www.lcsc.com/product-detail/C5271084.html) H743 TR|1+ $12.0537；10+ $10.3223（当前 LCSC 仅一件）|[5](https://jlcpcb.com/partdetail/C5271084)|
|[C114409](https://www.lcsc.com/product-detail/C114409.html) H743 原 MPN 另一 C 号|1+ $11.4000（现货 0）；[国内立推](https://so.szlcsc.com/global.html?k=STM32H743VIT6) 另列 540+ ¥48.50、5,400 件、支付后 6–8 工作日、540/托盘，注明需确认批次；不算即发库存|[0](https://jlcpcb.com/partdetail/C114409)|
|C529058 原 H743 稳定封装保留、采购阻塞|04 记录商品页不可验证，小批不以旧件号换单即解决|[0](https://jlcpcb.com/partdetail/C529058)|
|C2868428 原 DRV，LCSC 0|不采用缺货报价|[0](https://jlcpcb.com/partdetail/C2868428)，较 04 的 2 件已变|
|[C22399950](https://www.lcsc.com/product-detail/C22399950.html) DYD|5+ $0.2997；50+ $0.2374|[15,640](https://jlcpcb.com/partdetail/C22399950)|
|[C485517](https://www.lcsc.com/product-detail/C485517.html) DBV，LCSC 41,285|5+ $0.2059；50+ $0.1585|未查；淘汰，无遮底 EP，RθJA 231.1 K/W|
|[C150716](https://www.lcsc.com/product-detail/C150716.html) AP2114H|5+ $0.2554；50+ $0.2031|[10,395](https://jlcpcb.com/partdetail/C150716) Extended；目录 450 mV @1 A 不视为原厂最坏值。SOT-223 外形/脚位不同，未批准|
|[C353031](https://www.lcsc.com/product-detail/C353031.html) U7 商业级|1+ $1.0917；10+ $0.9660|[5,137](https://jlcpcb.com/partdetail/C353031)|
|[C702160](https://www.lcsc.com/product-detail/C702160.html) U7 原 Q1，LCSC 23|1+ $1.6321；10+ $1.4376|[23](https://jlcpcb.com/partdetail/C702160)|
|[C3975186](https://www.lcsc.com/product-detail/C3975186.html) HCTL 2×3 SMD，LCSC 11,790|10+ $0.0796；塑高 1.5 mm + 配合针 4 mm，未插线已约 5.5 mm，远高于裸 pad|[11,794](https://jlcpcb.com/partdetail/C3975186) Extended；有货但不推荐。旧 C42163000 0 件为审计历史快照|
|[C160407](https://www.lcsc.com/product-detail/C160407.html) JST J4|5+ $0.3145；50+ $0.2491|[50,673](https://jlcpcb.com/partdetail/C160407)|

**系统库数据状态**：U1 C114409/C5271084、U203 C22399950/C150716、U7 C353031、J1 连接器备选 C3975186、L201/L202、U3 的 `libraryUuid` / `deviceUuid` 均待联网只读检索，表中 C 号来自供应商，不是该两项 UUID。J1 裸 pad 无需供应商 ID，也无对应采购设备 UUID。当前 U1 未证实任一号具可用量，先保留原 STM32H743VIT6 footprint，并向可追溯原厂授权渠道锁量、确认日期码及硅版本后再更新 AVL；首样不能把 1/5 件当小批供应。

## 2. 10 µH / 6.8 µH 电感对比与 TPS54360B 复算

### 采购级小尺寸比较

|料号|占位尺寸|L / Isat / Irms / DCR|LCSC / JLC 页面快照|评估|
|---|---:|---|---|---|
|Coilcraft XAL7030-103MEC C19191652|7.5×7.5 mm；3.0 mm 高（系列）|10 µH ±20%；Isat 7.7 A (25°C, −30% L 定义)；Irms 5.3 A (40°C rise)；DCR 60.4 mΩ typ / 69.5 mΩ max|LCSC 131 件，USD 5.683 起；JLC Extended 131|**首选保感值试板方案**：系统补偿与电流纹波先不主动改；Isat 高于 7.2 A 但仅 0.5 A margin，60°C以上仍要按原厂 temp-derating curve 查 Isat。铜损高于低 DCR 候选，完整热验证不可省。|
|Coilcraft XAL7030-682MEC C20417035|7.5×7.5 mm；3.0 mm 高（系列）|6.8 µH ±20%；Isat 8.7 A；Irms 6.8 A (40°C rise)；DCR 45 mΩ typ / 51.8 mΩ max|LCSC 0，1+ USD 1.5493（缺货报价）；JLC Extended 0|额定更高，但当前 LCSC 页面 OOS。不可列为可采购替料；并且降低 L 增加 ripple 与峰值，COMP 必须复核/测 Bode。|
|Coilank AAPS0730M6R8F C49261510|约 7.8×7.6 mm（页面 0730）|6.8 µH；额定 6.8 A；Isat 11 A；DCR 42.5 mΩ|LCSC 搜索页有料号与规格，独立详情页库存/价格、原厂温升/Isat 定义未读出|探索候选，暂不放 BOM。需拿原厂数据表、库存详情、完整 land pattern 后重新审。|
|XAL7030-103 10 µH|同上|LCSC 10 µH 尺寸档中可购买，原系统料 MWSA0605S-100MT 旧选件仅 4.24–4.5 A Isat / 60 mΩ 摘要值|C408467 曾见 JLC 2,923，但不再作为建议|相比原 Sunlord 同尺寸系列，线艺 10 µH 页给出更清晰的 7.7 A Isat；但此 Isat 测试是 30% 降感点，需核原设计的 7.2 A 目标定义是否匹配，并实测输出/温升。|

### Python 复算结果

按 01 原模型 CCM 伏秒平衡式复算，条件：Vin=25.2 V / 45.4 V，Vout=5/9 V，Iout=3 A，Rsw 热态假设 0.15 Ω，电感 DCR 先用 55 mΩ，Vf=0.55 V。对 6.8 µH 的保守有效 L corner 取标称 −20% = 5.44 µH；尚未额外计入热/偏流降感，真实最低 L 若更低则纹波更大。

|Vin→Vout @ 3 A|fs|Ton|ΔIpp @ 6.8 µH nom / 5.44 µH min|Ipk @ 6.8 µH nom / 5.44 µH min|结论|
|---|---:|---:|---:|---:|---|
|25.2→5 V|500 kHz|396.8 ns|1.301 / 1.626 A|3.651 / 3.813 A|符合此模型正常 3 A 峰值，较原 10 µH 0.885 A 纹波明显增大|
|25.2→9 V|500 kHz|714.3 ns|1.760 / 2.200 A|3.880 / 4.100 A|正常峰值低于 7.2 A，但输出电容纹波也上升|
|25.2→5 V|600 kHz|330.7 ns|1.084 / 1.355 A|3.542 / 3.678 A|135 ns ton 典型值余 195.7 ns|
|25.2→9 V|600 kHz|595.2 ns|1.467 / 1.833 A|3.733 / 3.917 A|135 ns 余 460.2 ns|
|45.4→5 V|500 kHz|220.3 ns|1.470 / 1.837 A|3.735 / 3.919 A|高压瞬态仍 >135 ns；需考虑 +45.4 V 只是瞬态假设|
|45.4→9 V|500 kHz|396.5 ns|2.247 / 2.809 A|4.124 / 4.405 A|正常峰值 <7.2 A|
|45.4→5 V|600 kHz|183.6 ns|1.225 / 1.531 A|3.612 / 3.765 A|ton 典型只剩 48.6 ns margin；不能升到 660 kHz 来压纹波|
|45.4→9 V|600 kHz|330.4 ns|1.873 / 2.341 A|3.936 / 4.170 A|ton margin 195 ns|

安全候选：**保留 500 kHz 和 10 µH，是较低风险默认**。若最终选定的封装必须用 6.8 µH，先以 500 kHz 试板；不因常规纹波好看就擅自升 600 kHz。目标故障 Isat ≥7.2 A 必须与 TI 限流最大值、降感定义、温度曲线交叉核实：600 kHz 处 45.4→5 ton 仅 183.6 ns、比 TI 给定 135 ns minimum-on-time 多 48.6 ns，名义有余但角落不宽；高频下 TI 也限制因 foldback 的最大频率。短路进入频率折返后需专门验证，不可将纹波峰值当故障限流值。

**RT / COMP 可执行初值（非已验证）：** TI datasheet RT 公式 `RT(kΩ)=101756×fSW(kHz)^−1.008`。500 kHz ⇒ 193.6 kΩ，当前 200 kΩ 是设计取值；600 kHz ⇒ 161.1 kΩ，可先评 160/162 kΩ（R201/R202）。用 01 §3.3 近似式，Ceff=40 µF、ESR=3 mΩ、GM=350 µS、I=3 A：600 kHz 5 V `Rc=10.01 kΩ, Cc=6.66 nF, Cp=53.0 pF`（试 10 kΩ/6.8 nF/51 pF），9 V `Rc=13.43 kΩ, Cc=8.94 nF, Cp=39.5 pF`（试 13.3 kΩ/9.1 nF/39 pF）；分别为 R215/C225/C226、R216/C227/C228。500 kHz 默认先保留 5 V 9.1 kΩ/7.5 nF/68 pF、9 V 12.1 kΩ/10 nF/51 pF；频率/电感/VOUT 电容改变后实测 Bode，PM≥45°、GM≥10 dB。

**最差角落与故障**：表中 Ton 为理想 `Vo/(Vin·f)`，高端假设 600 kHz×1.10=660 kHz 时，25.2 V→5/9 V 为 300.6/541.1 ns（距 135 ns 约 165.6/406.1 ns）；45.4→5/9 V 为 166.9/300.4 ns（31.9/165.4 ns）。135 ns 是 TI 12 V/25°C 的典型值，不是最坏保证。6.8 µH 的 5.44 µH、450 kHz、45.4 V→9 V 模型峰值 4.561 A，已越过 4.5 A 限流最小；540 kHz 时约 4.300 A，若偏流再使 L 降至 4.352 µH（敏感性，不是器件规格），峰值 4.626 A。故障按 `Ilim,max=6.8 A` 加 TI 60 ns 典型延迟，保守以 `ΔI≈Vin·60 ns/Leff`（忽略电阻压降）：45.4 V 下 10 µH 的 8.0 µH 角落约 7.141 A，6.8 µH 的 5.44 µH 角落约 7.301 A，4.352 µH 下约 7.426 A；25.2 V / 5.44 µH 则约 7.078 A。**6.8 µH 不应只套 ≥7.2 A**，必须以热态偏流 L、限流延迟与频率折返实测签核，典型 Isat 不等于设计保证。按 TI 式 9 在 45.4 V、短路 Vout=0.1 V、Rsw=0.15 Ω、Vf=.55 V，以 Ilim,min=4.5 A、热 DCR=55 mΩ、135 ns 计算折返名义上限约 1.19 MHz；这仅说明当前名义频率低于模型上限，不保证重复短路安全。初测用限能电源及电流探头，确认折返无周期积流。

## 3. J4 footprint 放行整改

- LCSC/JLC 商品页都证明 C160407 是正规 JST `SM08B-SRSS-TB(LF)(SN)`、1×8、1.0 mm pitch、卧贴 SMD/right-angle、每触点额定 1 A；页面库存：LCSC 49,045 件，USD 0.1762 起；JLC Extended 50,673 件。物料本身无需因 footprint 错误而换成不明兼容头。
- 旧 `H743_Full.net:7846` footprint 为 `CONN-TH_SM08B-SRSS-TB-LF-SN`。归档 source 显示其 8 个信号 pad 在 Top、孔宽 0；名称与层/钻孔信息不能证明厂家推荐焊盘是否正确。按 04 审计继续拦截旧 footprint，不可只改名放行。
- 同一历史系统库 `libraryUuid=0819f05c4eef4c71ace90d822a990e87`：C160407 `deviceUuid=647edb79ddb64643bfb12e32faa69ef8`、旧 footprint `b9de8a943b414060b8b36520a9a91904`；C20575035 `deviceUuid=6525bd8e4f024c1686b10b104ab78bca`、卧贴候选 footprint `7588b2f346e34ab1b888ebdf544e356d`。本次该候选 `get_source` 返回 `EDA_NOT_CONNECTED`，因此仍采用 C160407 + [JST 原厂推荐 land pattern](https://datasheet.lcsc.com/datasheet/pdf/e03a82bcc66e3c3589917313e54d45e2.pdf?productCode=C160407) 有条件重画，不以目录名称代替源文件实测。J4 1→8 当前为 ESC_SH_VBAT、ESC_CURR、GND、ESC_M1/2/3/4、UART6_RX；R42 DNP，板主供与高电流回流走 W33/W34，不经 JST 单针。
- ECO 执行办法：在绘图会话按 JST C160407 原厂推荐图重画/选用经 source 验证的 SMD footprint：8 个 1 mm pitch 信号端焊盘 + 两侧固定/辅助焊片、正确顶层焊盘尺寸和焊盘位置，不得有 signal through-drill；连接器外壳 courtyard/插拔净空要含 2.9 mm 外廓与板边。顶视检查 pin 1 与 J3 C160405 左端方向一致，按 JST 原图/1:1 纸样验证方向与线序。
- 通过标准：footprint 源读回；DRC 0 焊盘/孔误报、CAM paste/mask 核对、1:1 连接器实物/线束插合、两侧固定焊片与 pin 1 影像检查。完成前 J4 禁止 release Gerber。

## 4. 双面面积与瘦身账

### 4.1 面积基准及可信边界

36×36 mm 外板 1,296 mm²；以 4×Ø7 mm 胶圈禁布圆扣除：`1,296 − 4π(3.5²)=1,142.1 mm² / 面`，双面净面积 2,284.1 mm²。75% 双面净面积上限是 1,713.1 mm²（若具体元件单面 courtyard 占用超 75%，跨面布局也不能救该面）。禁布区按用户给定口径，不含机械外边距、接口/插头、壳体、装配工具、铜间隙。

Netlist 有 263 component blocks；190 行含 BOM、73 行 Add into BOM=no（含测试点/保留/DNP），46 个 W 焊盘。它**没有 XY 坐标、courtyard、DNP 完整装配状态、keepout、电气 clearance 或可布通路径**，故它只足以做元件清点，不足以算双面占板率。不得把“所有器件体积面积相加÷2,284”称实际拥挤度，也不得出一个伪精确 ≤75% 数。

### 4.2 几何/状态改变账（组件投影下界，不是 placement 率）

|改动|预计投影 / 适用面|说明|
|---|---:|---|
|移除 F201|约 15–20 mm² 顶层释放，以 6.1×2.6 封装本体估|VBAT_RAW→VBAT_PROT 串联裸 netlist link/铜路径重画。板载 fuse 被用户明确取消，不代表电池安全保护取消；线束源端采用高分断 DC fuse，需按可预见短路电流/I²t 协调。|
|移除 J1 1×5 直插 header|约 10–15 mm² 顶面 footprint 外包络候选；并释放 7.2 mm 立高|保留 5 个 1.27 mm 间距焊盘，减少实体 connector courtyard / 机械阴影，而非铜盘面积归零。SWD pin mapping 不变。|
|电感替为 XAL7030|每颗按 8.0×8.0 mm 包络，双路合计比旧包络 **增加 14.12 mm²**|7.5×7.5 mm 是替代件本体筛选尺寸，不是 courtyard。它解决故障饱和选型问题，不是相对原 7.3×6.8 mm 料的减面积项；相对两颗 10×10 本体才省 87.5 mm²。|
|W1–W46 按指定矩形|新裸铜约 130.1 mm²；旧 1.5/3.0 mm 圆 pad 正确算术约 123.7 mm²|这是**增加约 6.4 mm² 铜盘**，不是减少面积；优势是边缘方向/布线可管理，不是面积下降。原审计称 173.2 mm²，算术不符，应更正文档。把重复 GND 并为少数可用大 pad 需要先核用户焊线需求/分区/电流，不能直接把 46 个端子删掉。所有裸焊 pad top-copper + mask open + paste disabled，需拉力/回流铜路径规则。|
|非敏感 0603→0402|22 颗 R0603 候选，包络每颗 `2.2×1.3−1.65×0.95=1.2925` mm²，合计省 28.44 mm²|`R2 R8 R10 R11 R12 R14 R19 R20 R22 R23 R53 R56 R201 R202 R208 R210 R211 R212 R213 R217 R221 R224`；按原阻值/精度逐网审 working voltage、功耗、温漂与可供货（尤其监控阈值链 R22）；不批量改全部 40 个 R0603 / 23 个 C0603。保留 C7–C9、C11、C17、C19–C20、C27–C28、C39、C207–C208、C221–C228、C232–C234 的有效容量/补偿/高压余量。|
|Flash U3 SOIC-8→WSON-8|包络 49.30→35.75 mm²，省 13.55 mm²|`W25Q128JVPIQ` [C190862](https://www.lcsc.com/product-detail/C190862.html)，LCSC/JLC Extended 均 19,711；LCSC 1+ $3.1189，10+ $2.7489。Winbond Rev J §3.3/§10.3 比对 1–8 有源端相同；核对 EP、/WP、/HOLD、QE、JEDEC ID，验证 SPI 擦写与回读。|

### Python 全网表包络模型（算术可复算，不是实板 courtyard）

模型覆盖 263/263 个 `Convert to PCB=yes` 位号，DNP footprint 仍有铜/禁入，不因未贴而删面积。常规器件用 footprint 名中的 L、W 与引脚跨度 LS（LQFP 四边取 16 mm），两轴分别加 0.50 mm；0402 / 0603 / 0805 / 1206 采用 1.65×0.95 / 2.20×1.30 / 2.80×1.65 / 4.00×2.10 mm。显式包络 J1 6.6×2.6、J2 10×9、J3 8.6×5.5、J4 10.6×5.5、CE201 10.6×10.6、TP 1×1 mm；W 用实际名义铜面积作代理，未计手焊工具与走线，故不可用于声明实板上界。ECO 将 J1 替为 6.2×1.2 夹具投影，L201/202 用各 8×8，U203 新 DYD 3.5×3.3（较旧增 5.30 mm²）。

|方案|包络和 / mm²|双面平均|距 75% 容量线|
|---|---:|---:|---:|
|现网表全部 PCB 位|1,947.13|85.25%|超 234.03 mm²|
|取消 F201 / J1 裸盘 / W 改矩形 / 22 个 R 缩小 / 电感与 LDO 替换|1,914.31|83.81%|超 201.22 mm²|
|上一行 + WSON Flash|1,900.76|83.22%|超 187.67 mm²|
|上一行 + CE201 改外置线焊、不留 10 mm 元件包络（使用现有 W33 / W34，经浪涌/线长验证）|1,788.40|78.30%|超 75.31 mm²|
|上一行 + 减两个确认可共享的信号 GND 小焊盘|1,784.08|78.11%|超 70.99 mm²|

合并 GND 的候选原则：`W6/W10` 属邻近的 5 V 外设组，仅当可共线束且合计回流检验后保留其一；`W15/W18` 属 UART 地候选，仅在真实接口接线允许就近回流时合并。保留 W34/W46 电源回流、J3/J4 地接口和任一独立线束必需地。最坏不合并，模型仍保留 W1–W46。

### 4.3 现实密度与最优执行

即使接受上述瘦身，≤75% **目前未证明**。可执行的面积 release gate：

1. 以 `01` 的净面积基准，把准确装配态的 footprint courtyard 分别统计 top/bottom，输出每面 courtyard 面积、不可重叠项、越界/禁布交集、connector insertion keepout；目标每面都 ≤75% 净可用面积、真实关键路径全走通，再签核。
2. 先把 MCU (LQFP-100 本体 14×14、land span约16×16)、两颗 Buck + SMC freewheel + 两组 input/output cap、TVS、battery entrance、USB、J3/J4、mounting holes / J4 cable direction 摆在机械层；其余 MCU 去耦/C0G 贴近 pin；不以底层填件为名切割 plane 或改变回流。
3. 大户保留真实阻碍：LQFP-100 四边 pad span、两组至少 6×1206 高压 MLCC、两颗 SMC 外形约 8.1×6.2、两颗新 7.5×7.5 电感、J2 USB-C 壳体/插头、J3/J4 卧贴拔插与线缆出口、46 个焊线端子和电源回流铜、IMU quiet-zone、紧固件禁布。板框固定 36×36 时若 placement 任何单面仍>75%，优先把可移至 bottom 的非敏感 passives、低热逻辑/test access 分面；不要缩小大电容、隔离间距或螺孔 keepout。
4. 100% 正面采用元件 courtyard，底面放纯低功耗 MCU 去耦/信号阻容、允许 rework 的封装；禁止底面放连接器/大磁件/热件造成螺柱、ESC、电缆干涉。需 6 层 board stack、连续完整 GND 作为本次规划基线；这不消除双面组装限制。

**关于密度目标的明确回答：按当前异步方案与包络假设，不能达到 ≤75%。** 优先做不牺牲电气功能的 CE201 外置，固定 36×36 不变。仍缺约 71 mm² 时，优先请求批准同步 Buck 独立 ECO。举例按同一口径，LM76003 双路删两颗 SMC（130.72 mm²）和六个 COMP 件（17.16 mm²），两颗 IC 扣旧 SOIC 后增 16.75 mm²；保守另计 6×0603 新外围 17.16 mm²，不假设能删其它阻容，账面净省 113.97 mm²，CE201 外置、WSON、两地盘合并情景约 1,670.11 mm² / 73.12%（账面余 42.98 mm²）。LM76003RNPR C470958 仅按 01 §3.1 既有 60 V/3.5 A 备选审议，不是 TPS 原位替换；需重做 FB/BOOT/BIAS/布局/热/SI/价格和库存验证。若不批准同步，须通过坐标化排布证实异步方案比代理模型实际回收约 71 mm²，或由产品确认删除冗余接口占位；不要为达数字切割高频地、删高压 MLCC、缩连接器净空。

## 5. 给绘图会话 `FC-Schematic-Drawer` 的 ECO 工单

**范围：30.5 标准版 Rev1 原理图与 PCB footprint 更新；网表/原理图是唯一可编辑交付对象，库只读且本工单不得直接修改原理图库。板框强制 36×36 mm。请执行后导出新网表，不得仅改标签。**

1. **板框及装配**：设标准版 PCB outline 36.00×36.00 mm；安装孔中心距保持当前 30.5×30.5 mm 约束，四个 Ø7 mm mount keepout。PCB 规划 6 层。F201 用户决定 DNP/取消，按下面 net 重连。
2. **取消 F201**：删 F201 贴装位与 BOM line。把 `VBAT_RAW` 和 `VBAT_PROT` 合并为同一 net 名，确保 R42-1、W33-1 与 Buck/TVS/ADC 等原 VBAT_PROT 端点同网。不要把 protection fuse 画成替代件，也不要把 vbatt 接到 MCU VBAT pin 6。外部电池支路采用用户线束高分断 DC fuse；板图/装配说明写“外部保护未随 FC 装配”。
3. **电机方案 B1**：MCU `M1..M4` 从原 PD12/PD13/PD14/PD15 改接 PE9/PE11/PE13/PE14，TIM1_CH1..CH4。按项目确认表同步释放 PD12–PD15 为 NC。状态灯 LED0/LED1 从 PE13/PE14 移到 PE2/PE3。LED_STRIP 从 PA8 移到 PB0 (TIM3_CH3)，PA8 NC。同步刷新 02 引脚表和新导出网表；丝印 motor mapping 与 BF 4.5.4 config owner 确认。USB/UART/SPI/ADC/HSE 不得因改电机而变网。
4. **J1**：删 HC-PZ127-7.2L-1×5PZ (C42163000) 及 TH footprint；把 J1 改为 PCB-only test access（无 SMT BOM），5 个探针 pad 间距 1.27 mm，网名按 VTref / SWDIO(PA13) / GND / SWCLK(PA14) / NRST（沿用旧 J1 的 1→5 顺序）。丝印 1 脚/探针序号；VTref 是 sense only，禁止 target power-in。做可量产夹具尺寸/接触力验证。
5. **U203 缺料替换**：首选 AVL 将 TLV75733PDYDR (C22399950) 候选加入 BOM；不是把 symbol/device 共用后只改 supplierId：用该确切 SOT-23-5 device footprint/pinout。按 TI pinout source 核 IN/GND/EN/OUT 与 3.3 V 输出网络，删原 WSON-6 EP land pattern，重放 C221/C222 近端电容和 GND 铜。若 System library 尚未同步，绘图会话不得自造库 UUID；保留主 BOM 替料为审核状态，先手动确认系统库条目及 supplier ID 后再 freeze。设计负载限制先采用旧建议主轨连续≤300 mA，热验证后修订。
6. **U7 双轨 monitor**：建议 commercial `TPS3805H33DCKR`, C353031, SC-70-5；确认 pinout 与现 U7 同号脚一致，按产品环境 −40…+85°C 是否足够取得批准。其余 RESET/RESET pull/监控网维持原样；不可以把 output polarity 或 timeout 默认为同后缀逻辑无差。
7. **L201/L202**：推荐 BOM prototype baseline `XAL7030-103MEC` C19191652、10 µH ±20%、7.5×7.5 mm。替换封装需依 Coilcraft drawing/land pattern 更新，pad 形与 polarity 电气为无极性。调整回路仅限跟 footprint 匹配，不删 C201–C206/二极管；实测谐振、温升、偏流 L、峰值和 EMI。备选 6.8 µH C20417035 暂不下单（LCSC stock 0），若以后切换须重算 RT/COMP 并做环路测试。
8. **J4**：JST C160407 继续保留器件，但替换错误 `CONN-TH_SM08B...` footprint。用 manufacturer recommended top SMD land pattern，8 pads + 两侧 solder retention tabs，无 signal drills；导入后核脚 1 方位与 J3、1:1 footprint/插头、外壳/cable keepout。新 footprint source 不能引用到未经 source 检验的系统 UUID；不允许把现有 TH 命名 footprint直接“rename”。
9. **可选但建议**：将 W25Q128JVSIQ 改 `W25Q128JVPIQ` (C190862) WSON-8 EP 5×6 mm；逐 pin net continuity 和 exposed thermal pad 定义必须核对，购买料视库存刷新。只在 assembly/courtyard/rework 评估通过时执行，不与 SOIC footprint 叠贴。
10. **选择性缩被动件**：只将已审低功耗、非补偿、非高压的重复 signal decoupling/bias parts 调为 0402；`R207/R209` 高压 VBAT EN 串阻、`R214` 0805 泄放、所有 0.1% FB/current/USB-limit/threshold 分压、C0G C225–C228、HSE load caps、50 V/25 V MLCC 和输入/输出容值均保持封装与等级不变。
11. **46 个 W pads**：信号 38×1.2×1.8 mm，8×power 2.0×3.0 mm 仅作为候选矩形裸 pad；电流分组/可手焊/焊锡坝需与原 1.5/3 mm pad 对照后确认，不自动合并相同 GND 端子。Top copper + solder mask open + paste disabled + clearance class/keepout + net/function silkscreen；候选矩形总铜面积为 130.1 mm²（比旧圆 pad 算术 123.7 mm² 大 5.2%），故不能以面积优化名义删端子。
12. **完成验收**：原理图 ERC/DRC；导出 BOM/netlist；B1 四电机与 LED/strip 单脚核验；U203/U7 exact pinout、3.3 V rails、HSE/SWD/USB/UART no-regression；J4 1:1；W-pad paste/mask Gerber；四孔机械/CAD clash；逐面 courtyard 统计、36×36 6-layer DRC。把 stock snapshot timestamp 与板级 LDO/load limits 同步写回设计文档。

## Sources and methodology

1. 本地输入：`01_Design_Docs/04_Pre_PCB_BOM_and_Footprint_Audit.md`、`01_Power_Budget_and_BOM.md`、`02_Schematic_Outputs/Latest/H743_Full.net`。netlist 是 Protel text export，本轮 Python 仅只读解析 designator/footprint/nets 和设备清单，没有坐标数据。
2. 供应库存/价格：LCSC public component page HTML Product JSON-LD inventoryLevel/price ladder；JLCPCB product pages componentLibraryType/overseasStockCount。LCSC 与 JLC 独立库存。页面 access date 2026-12-25。代表性查询：C5271084、C22399950、C353031、C160407、C190862、C19191652；C20417035。
3. 原厂文档：本地 `03_Datasheets/Active_BOM/TLV757P_TI_1A_LDO.pdf`、`TPS3805H33_TI_VoltageMonitor.pdf`、`TPS54360B_TI_60V_Buck.pdf`、`W25Q128JV_Winbond_RevJ.pdf`、`STM32H743VIT6_DS12110_Rev7.pdf`；Coilcraft 官方 XAL7030 datasheet/product table read via public manufacturer page. 其中 inductor Isat definition = 30% inductance drop at 25°C; Irms table value depends on its specified rise and layout.
4. Netlist-only math rerun with bundled Python 3.12.13. Inductor equation as project `01` §3.2: `D=(Vo+I·RL+Vf)/(Vin−I·Rsw+Vf)`; `ΔIpp=(Vo+I·RL+Vf)(1−D)/(Lfs)`; `Ipk=I+ΔI/2`. `Lmin=0.8 Lnom` for tolerance. No switching edge, core loss, parasitic overshoot, actual thermal feedback, frequency-foldback/start-up, and external DCR temperature delta are included.
5. EasyEDA MCP: `easyeda-gateway_eda_library` was attempted read-only, but bridge returned EDA_NOT_CONNECTED. Therefore this report gives confirmed supplierId from commercial catalog, and reuses historical J4 library evidence only as a warning; no current `libraryUuid/deviceUuid` other than exact already archived history cited. A complete replacement-system-library UUID inventory remains outstanding. No schematic, project library, or source was changed.
