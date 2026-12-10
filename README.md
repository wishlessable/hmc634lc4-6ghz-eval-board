# HMC634LC4 6 GHz 射频放大器评估板 · Rev B4

这是一块用于光载射频（RoF）发射端前期实验的四层评估板，尺寸为 42 × 40 mm。主板集成了 Samtec 2.92 mm 压接头、50 Ω 馈线、HMC634LC4 放大器焊盘和偏置保护电路。配套 THRU 直通板采用相同的射频过渡，可用于装芯片前测量两个接头和走线的总损耗。

**当前发布阶段为无芯片样板打样，首次装配时留空 U1。** 仓库提供设计检查报告与仿真结果。主板有源增益、实板保护动作和带片首次上电仍待实验验证。

## 从哪里开始

| 用途 | 文件 |
| --- | --- |
| 看电路、查位号或改板 | [原理图 PDF](HMC634LC4_6GHz_RevB4_Schematic.pdf) · [顶层装配图](HMC634LC4_6GHz_RevB4_Assembly_Top.pdf) · [KiCad 主工程](HMC634LC4_6GHz_RevA.kicad_pro) |
| 加工和备料 | [主板 Gerber](制造文件/HMC634LC4_RevB4_Gerber.zip) · [THRU Gerber](制造文件/THRU_RevB_Gerber.zip) · [主板 BOM](HMC634LC4_6GHz_RevB4_BOM.csv) · [SHA-256 清单](RevB4_Verification/交付文件_SHA256.txt) |
| 看直通板铜层和接头布局 | [THRU KiCad 工程](THRU_SingleEnd_W18/THRU_SingleEnd_W18.kicad_pro) |
| 验证供电和保护 | [验收与打样说明](RevB4_验收与打样说明.md) · [无芯片台架验收](RevB4_无芯片台架验收.md) · [带片首次上电限流卡](RevB4_带片首次上电限流卡.md) |

下载整个仓库后，用 KiCad 10 打开对应的 `.kicad_pro`。主板沿用 `RevA` 文件名以兼容工程引用，原理图和 PCB 图签均为 B4。下单前请读各 Gerber 包内的 `FAB_NOTES.txt`。主板 U1 散热焊盘和 J1/J2 压接区共有 29 个指定填孔盖铜位置。

## 如何看 6 GHz 结果

| 结构与参考面 | 6 GHz 仿真结果 |
| --- | --- |
| 主板单侧，从同轴配接面到 U1 焊盘，芯片端按理想 50 Ω 端接 | 标称 S11 为 −25.52 dB，S21 为 −0.504 dB。9 种接触位置与接头失配组合中，最差 S11 为 −20.039 dB。 |
| THRU，从一端同轴配接面到另一端 | 两端各有 9 种组合。81 种组合中有 70 种达到 S11 < −20 dB，最差为 −15.889 dB。 |

主板的 −0.504 dB 对应单侧无源馈线。最差模型点距 −20 dB 仅约 0.04 dB，打样后需用矢量网络分析仪测量压接重复性和实际回波损耗。[主板逐组数据](MainBoard_MATLAB/mainboard_9cases_6GHz.csv) · [THRU 逐组数据](THRU_SingleEnd_W18/MATLAB/THRU_SingleEnd_W18_cases_6GHz.csv)

![主板单侧与 THRU 的仿真扫频及接头工况对比](MainBoard_MATLAB/RevB4_FullCopper_Verification.png)

## 复算与上电

- **KiCad**　工程验收使用 KiCad 10.0.8 和标准元件库。重建命令会覆盖对应生成文件，建议在独立副本中执行。[ERC、DRC 和重建命令](RevB4_验收与打样说明.md)
- **射频**　在仓库根目录启动 MATLAB，安装 RF Toolbox，执行 `addpath('MainBoard_MATLAB'); verify_revb4_full_copper`。脚本按铜截面和接头等效模型扫频 5–8 GHz，输出 CSV、Touchstone 文件和图。
- **偏置**　Windows 下使用 KiCad 附带的 Python 和 ngspice DLL。[仿真入口](Bias_Simulation/run_revb4_bias_sim.py) · [故障与公差仿真数据](RevB4_Verification/release)
- **带片首启**　先用假负载验证偏置、过压关断和台架限流，再判断是否装 U1。带片调偏目标为 5.00 V、180 mA。板载电容可能在负载突变时提供额外电流，需实测芯片供电支路峰值。[带片首次上电限流卡](RevB4_带片首次上电限流卡.md)

## 开源许可

原创硬件设计和制造资料采用 **CERN-OHL-P-2.0**。原创脚本、说明文档及仿真结果采用 **MIT**。KiCad 标准库元素的许可和适用范围见[许可说明](LICENSE)。

## Rev B5 snapshot

See [Rev B5 design, verification and bare-board pilot files](RevB5/README.md). The existing root-level design and Rev B4 history are unchanged.
