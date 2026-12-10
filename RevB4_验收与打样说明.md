# HMC634LC4 6 GHz 主板 Rev B4 验收与打样说明

2026-12-10 · 本科毕业设计 · 当前阶段为无片样板验证。首次装配留空 U1。设计、仿真、制造文件已在独立的 RevB4 工程中更新，实物测量栏全部待填。

## 上手用这四份文件

| 用途 | 工程文件 |
|---|---|
| 看电路或改板 | [KiCad 工程](HMC634LC4_6GHz_RevA.kicad_pro) · [原理图 PDF](HMC634LC4_6GHz_RevB4_Schematic.pdf) · [PCB](HMC634LC4_6GHz_RevA.kicad_pcb) |
| 裸板加工 | [B4 主板 Gerber](制造文件/HMC634LC4_RevB4_Gerber.zip) · [配套 THRU](制造文件/THRU_RevB_Gerber.zip)。板厂要求和必填盖孔坐标在包内 FAB_NOTES.txt。 |
| 采购及装配 | [B4 BOM](HMC634LC4_6GHz_RevB4_BOM.csv) · [顶层装配图](HMC634LC4_6GHz_RevB4_Assembly_Top.pdf)。全板 41 个采购条目，78 个 BOM 位号含 U1。 |
| 实验 | [无芯片台架验收](RevB4_无芯片台架验收.md) · [带片首次上电限流卡](RevB4_带片首次上电限流卡.md) |

KiCad 工程、原理图和 PCB 的基础文件名保留 RevA，以兼容原工程引用；本目录内有效原理图和 PCB 图签均为 B4。Archive_History 目录中的基线文件供重建设计使用。

## 为什么改这条线

B3 的两个 22 kΩ 电阻在比较器复位时仍会从漏极电源给 Q3 栅极充电。门限偏高的 Q3 会在正常 5 V 下拒启，门限偏低的 Q3 则可能在误接 12 V 时提前放行。B4 使用引脚兼容的推挽比较器 **TLV1832DGKR**。当两路输出都有效、电源合规且栅极负偏已建立时，才给 Q3 正向驱动。[TI 器件与订货信息](https://www.ti.com/product/TLV1832/part-details/TLV1832DGKR) · [TI 数据手册 §6.4.4](https://www.ti.com/lit/ds/symlink/tlv1832.pdf)

| 电路 | B4 的动作 |
|---|---|
| U2B、R15（22 kΩ）、R16（100 kΩ）、C17（22 nF） | U2B 输出 OVP_DRV 通过 R15 给使能节点充电。上电复位时 U2B 输出高阻，R16 把节点拉向地。 |
| U2A、R27（2.2 kΩ）、D12（BAT54XV2T1G） | U2A 输出高阻时，R27 把 ARM_DRV 拉低，D12 抑制使能。即使 U2B 先恢复，负偏尚未就绪时也能拦住启动。D12 的 1 脚为阴极，接 U2A。 |
| U2B、D11（BAT54WS）、R21（1 kΩ） | 电源越过上限时，U2B 经 D11 直接泄放 Q3 栅极。R21 隔开 C17，使 Q2 迅速关断。D11 的阴极接 U2B。 |
| U6 故障负压钳位 | 沿用 B3 电路，在 J3.3 持续误接 +5 V 时把 TP3 的稳态拉回负电压。 |

## 电气验收结果

| 工况与条件 | B4 仿真结果 |
|---|---|
| 正常上电，27 Ω，25 °C。Q3 门限在 25 °C 按 250 µA 标定为 1.00 和 2.50 V | 4.85、5.00、5.15 V 输入下两角都启动。5.00 V 输入时 TP1 为 4.961 V；4.85 V 输入、高门限时 Q3 栅压约 3.687 V。 |
| 已有负偏，70 °C，输入从 0 升到 12 V，50 µs 边沿，100 kΩ 近空载和 27 Ω。两路 POR 同时 80 µs 或分别取 0/80、80/0 µs | 12 组中 TP1 最高约 0.414 mV。B3 独立复验的近空载反例为 9.247 V。图中 B3、B4 的低门限分别为 1.02 V、1.00 V。 |
| 运行中 5→7 V / 2 µs，70 °C；源阻抗 0.1 Ω + 0.1 µH 或 0.2 Ω + 0.5 µH，分别测 27 Ω 和近空载 | 原回归与补测门限角合看，最高约 5.175 V，低于 5.40 V 设计上限约 225 mV。以 TP1 全波形最大值判过压，另列故障后 30 µs 和 1 ms 的 Q2 栅源压；27 Ω 下看 1 ms 漏压是否低于 0.20 V。近空载的 TP1 会因输出电容而暂时保持高电压。 |
| 较慢输入上升 | 0→12 V / 2 ms 时 TP1 峰值 5.299 V；运行后按 1 V/ms 慢升的高温近空载工况为 5.302 V。慢升可以先经过正常供电窗口。 |
| J3.3 误接 +5 V，70 °C | 运行后误接、冷板先误接、冷板误接后再加漏压三种工况，1 s 时 TP3 均约 −0.373 V、TP1 约 0 V。冷板边沿仍有约 +18 µV 的模型毛刺，须分开记录边沿与稳态。 |
| 负偏不足、输入跌落及元件公差 | J3.3 仅 −1.35 V 的冷板，25/70 °C，分别在 D5/D11/D12 各附加 0/1/5 µA 反向漏电，6 组均保持关断；另查输入跌落 0.5 ms 后恢复到 5 V 或 12 V。附加 8 组供电与器件敏感性测试覆盖 0/70 °C、使能电阻 ±1%、C17 ±20% 的选定组合。 |
| 新增 R27 的代价 | 5 V 导通、去掉模型假负载电流后，模拟板耗在 0/70 °C 分别约 7.01/7.15 mA；12 V 输入故障时 R27 模拟耗散约 61 mW。实板需重测 Iq 和温升。 |

[冷接波形](RevB4_Verification/B3_B4_cold_start.png) · [33 项门限、POR、供电和误接结果](RevB4_Verification/release/bias_corners.csv) · [沿用原判据的 21 项瞬态](RevB4_Verification/release/legacy_regression/transient_summary.csv) · [漏电敏感性](RevB4_Verification/release/leakage.csv) · [附加供电与公差结果](RevB4_Verification/release/enable_margins.csv)

单独检查关断尾段时，4 组 27 Ω 快阶跃在 30 µs 处的 Q2 栅源压仍为约 −0.20 至 −0.24 V，尚未全部回到 ±0.20 V。波形持续至故障后 1 ms，并分别保留两个时刻的数值。约 0.2 ms 的输出放电时间常数（27 Ω 与数 µF 去耦）也会使 TP1 的下降滞后于 Q2 截止。

上述几组试验有工况重合。TLV1832 使用按数据手册构建的行为模型，130 ns 为本项目的传播延迟压力参数。Q3 只单独标定门限，D12 采用同类肖特基近似并另加漏电扰动，U6 使用平均模型。这些数据用于决定实物试验的边沿、负载和测点。全温极限、实际电源输出电容、纹波与热性能须实测。[Q3 数据手册](https://www.onsemi.com/pdf/datasheet/2n7002l-d.pdf) · [D12 数据手册](https://www.onsemi.com/download/data-sheet/pdf/bat54xv2t1-d.pdf)

## 加工核对与射频边界

42.00 × 40.00 mm，四层，沿用 Samtec 压接头、原板叠层和射频走线。KiCad 10.0.8 在项目规则下完成 ERC、DRC 和原理图一致性检查，均为零违规，零未连线。Gerber 包有 16 个文件，钻孔逐坐标核对了 U1 的 9 个和 J1/J2 的 20 个必填盖孔。[ERC](RevB4_Verification/erc.json) · [DRC](RevB4_Verification/drc.json) · [制造导出记录](RevB4_Verification/fabrication.log)

按实际铜截面重算，6 GHz 主板单侧至 U1 理想 50 Ω 端接的 9 组无源馈线均达到 S11 < −20 dB；最差 −20.039 dB，标称 S21 为 −0.504 dB。全 5–8 GHz 的最差 S11 为 −17.01 dB。配套 THRU 在 6 GHz 有 70/81 组达标，最差 −15.889 dB。实物需用 VNA 检查压接重复性，装片后再测有源增益。 [主板 6 GHz 逐组数据](MainBoard_MATLAB/mainboard_9cases_6GHz.csv) · [主板和 THRU 射频曲线](MainBoard_MATLAB/RevB4_FullCopper_Verification.png)

## 带片首启的放行点

ADI 建议的 200 mA 限流与 180 mA 典型静态工作点分别用于保护和调偏。B4 的慢调偏行为模型在关断前仍可达到约 293 mA。样板回板后，先无片测 TP1、TP3、Iq 与负载支路电流波形。台架能否保护实片，按同一供电路径、同一限流设置及实测不确定度判定。

## 在工程根目录复算

安装 KiCad 10（含 Python 和 ngspice）及 MATLAB。以下是本机 PowerShell 命令。重建指令会重写本目录内对应的 B4 生成文件；如果手工改过原理图或布线，请先保存该版本。

```powershell
$py = 'C:/KiCad/10.0/bin/python.exe'
$cli = 'C:/KiCad/10.0/bin/kicad-cli.exe'
& $py MainBoard_MATLAB/update_schematic_revb4.py
& $py MainBoard_MATLAB/apply_revb4_mainboard.py
& $cli sch erc --severity-all --exit-code-violations --format json -o RevB4_Verification/erc.json HMC634LC4_6GHz_RevA.kicad_sch
& $cli pcb drc --schematic-parity --severity-all --exit-code-violations --format json -o RevB4_Verification/drc.json HMC634LC4_6GHz_RevA.kicad_pcb
& $py MainBoard_MATLAB/generate_revb4_bom.py
& $cli sch export pdf -o HMC634LC4_6GHz_RevB4_Schematic.pdf HMC634LC4_6GHz_RevA.kicad_sch
& $py MainBoard_MATLAB/pack_revb4_gerbers.py
& $py Bias_Simulation/run_revb4_bias_sim.py
& $py Bias_Simulation/regress_revb4.py
& $py Bias_Simulation/check_revb4_leakage.py
& $py Bias_Simulation/check_revb4_enable_margins.py
& $py MainBoard_MATLAB/extract_revb_profiles.py
& 'C:/Matlab/bin/matlab.exe' -batch "addpath('MainBoard_MATLAB','RevB4_Verification'); plot_cold_start; verify_revb4_full_copper"
```
