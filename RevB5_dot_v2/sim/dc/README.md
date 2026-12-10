# Rev B5 | 直流、持续故障与 Iq 复算

**范围：电路模型与条件性覆盖；不是实测或发板授权。** 此目录使用上级 `model_b5.py` 的同一张全板网表。连续故障功耗不等同于开关瞬态或器件结温。台架所有实测栏为「待测」。工况和加严条件分别记载，不将满量程上界、实际模型端压与实测混为一谈。

## 运行

从完整 sim 目录运行（工作目录可含中文；建议先从整个工程根目录的一键入口运行）：

```powershell
& $KiCadPython (Join-Path $SimDir 'dc/verify_dc.py')
if ($LASTEXITCODE -ne 0) { throw 'DC verification failed' }
& $KiCadPython (Join-Path $SimDir 'dc/ovp_design_study.py')
if ($LASTEXITCODE -ne 0) { throw 'Comparative OVP simulation failed' }
& $KiCadPython (Join-Path $SimDir 'dc/power_envelope.py')
if ($LASTEXITCODE -ne 0) { throw 'DC power envelope failed' }
```

$KiCadPython 指实际 KiCad Python 可执行文件；$SimDir 指含 model_b5.py 的绝对目录。三项仅用 Python 标准库+ngspice；历史模型在 OS 临时目录隔离加载，在 Windows 使用项目的 DLL 查找器。此环境实跑 Linux 共享库，没有声称实跑了 Windows 内置 Python/DLL。

## 如何读表

- **steady.csv**：单板同电源端压定义；`noload` 继承历史数值夹具（100 kΩ，不是数学开路）。`I_non_U1` 等于 J3.1 总电源支路减 Vimon 夹具支路，排除假负载而非减掉新加的 R29。预夹断/调偏时为稳态预估 Iq，不可拿来当实板 Iq 的有保证下界。J3.3 负电源电流不算进 J3.1。基本工况仿真至 1.012 s，超过最后 0.0112s 故障动作整整一秒；JOINT_GUARD 同样积分至 1.012s。用最后 10% 的 TP1/TP3/检测/母线电压漂移判稳，另外保留 108–120ms 的漂移和最大漂移节点用于识别未稳的早期采样。原始值不作“归零”处理。
- **resistor_all.csv、resistor_max.csv**：每个已安装的 R1–R27、R29 都有端点、实装阻值、端电压、带符号电流、耗散和占额定比例。R28 不装，没有此支路。每个温度先扫外部 ±12V 漏极电源、+5/-10V 栅极故障、深负偏、运行、真开路（断开数值 Ron=0.1Ω、Roff=100MΩ），再扫低温低供电/分流公差、低齐纳箝位。JOINT_GUARD 是 0/70°C 各 5 组包含全部 28 只电阻同时变化的定向角点、每组七个外部状态；包括全低/全高、参考负载最大、R5 功耗最大和 R22 功耗最大方向。R10/R11 取 0.05%/10ppm/K，其余按表内具体系列；0/70 距 25°C 的绝对温差加入阻值公差。温漂不叠加第二次到 ngspice resistor 元件。功率额定取 P70；最终环境、端头热阻与装配未知，实板热测必需。
- **power_envelope.csv**：补充不把离散遍历当作 2^28 角点证明。按连续单外部故障、功能件正常建立各端电压包络，配合独立的 0–70°C 最低阻值。特别列明低压运行/高压禁止态限制 R3、EN_START 被 R15 限流且肖特基反向漏电须有余量、R26 的串联电容在 DC 开路。这些包络不涵盖其他部件同时失效、浪涌或电容 ESR 脉冲发热；R1、R3、R5、R21 各自的条件见每一行。上界刻意不扣 R27/R29 的比较器导通压降，R22 也不扣齐纳电压。
- **checks.csv**：包含 1 秒有载栅极异常、U3 供电有效时的余流、无电源夹位及 U6 关闭。VDD=0 或反接−12 V 时 U3 自然不工作，记 NOT_POWERED 而非虚称通过 >0.5 mA。27 Ω 时 TP1 小量漏电残压按实际浮点值记录，判定数值接近零（另列 <50 mV），并非数学恒零。高阻 100 kΩ 下另列 INFO：已充电的 C11–C14 缓慢放电，关闭 Q2 并不能保证断电 1s 时浮置等效负载已为 0V。对应记录不能掺入原 27Ω 的回归。检查泵 EN<0.4V 并四舍五入为 0.00V，不等同于实测频谱中不存在任意 2MHz 信号。
- **ovp.csv**：判定参考面是 VDD_BUS（Q1 后、U2B 分压输入）；不是远端电源表、TP1 或无源端口。0/25/70°C 逐点取分压比、参考、偏移、电流同向最坏，分别输出解析阈值、ngspice 整板输入过零与输出半幅。参考标称误差 + 温漂；延用原保守预算中的 ±1.5mV 线/载附加项，**既用于解析，也加在 SPICE 的 VREF 参数**，ZKA=1Ω 还会在整板中产生有限动态阻抗压差。不能把两者当成数据手册给出的统计独立误差。0.5mV 扫点加线性内插，采样/非线性转换的不确定度非零。
- **ovp_design_study.csv**：相同 11k/10k 单独紧化 R10、R11 和两者时的 24 组对照，0.25mV 扫点；仅历史器差角点有预期 FAIL，并不是生产 BOM 回归结果。跨步长得到的亚毫伏差异如实保留，不把小数位当作实物精度。
- **tp3_delta.csv**：仅把 R19/R20 改回 100/150k，其余保持本版，对同一 J3.3 命令比较；这是电阻加载差而不是两个版本整机差。

## 器件及模型边界

1. R19/R20 为 20/30k（12k Thevenin）；保留 D7=BAT54WS。在 +5V 栅错接、−10V、断线和 VDD=0 时另看 TP3 与 V_MSNS；Vd7sense 记录的是**外部肖特基 D7 的阳极→阴极电流**。它不等于 U7 裸片输入保护管电流，行为模型不含该输入 ESD 管。若把 V_MSNS 限于绝对额定附近，按 0–70°C 最低 R19/R20，将合规 J3.3 负偏 <10V、参考 <2.6V 在同一方向相加，保守直流源能力约 (10.3/29565+2.9/19710)=0.496mA；这是串联电阻提供的上限估算，并不保证未知电容瞬态、回灌电源或器件可靠性。TI 的 −0.3V 是绝对极限，不是工作点；手册的输入共模工作区在供电有效时仅超出轨 0.2V，且额定最小供电 2.7V。冷/断电实物需测 V_MSNS、回灌及相应电源/箝位电流。POR 期间不能用共模或输出传输特性作保证。
2. 分别固定 R1（470Ω，高功率 1206，0.75W）、R22（1k，高功率 0805，0.5W）而不改阻值。R27、R29 均 2.2k、±1%、±100ppm/K、0.25W。四者均按实装特定 MPN 而不是按 1206/0805/0603 尺寸猜功率。旧 250mW R1/125mW R22 会在 −10V 与 +12V低齐纳条件下超过 40%，故不可改回普通料。Z1 低容差 4.4V @5mA；JOINT_GUARD 另试温度系数 −3.5..+0.2mV/K，属于行为模型边界。R10/11 同为 YAGEO RT0603 的 0.05%/10ppm 档，100mW。
3. U2/U7 所用 X 模型是同族行为近似；非厂商硅片模型。模型每路预设 75µA 静态电流，更接近正常高输出时典型值；TI 单/双路在低输出静态耗流不同，回报的 Iq 不处理实片批次、温漂、RF 驱动或自热；不应拿典型模型替代保护额度或测量不确定度。
4. 2.2k、+12V 满端压时正常额定裕量按最低阻值计算，不扣非保证的输出压降。TI 推挽输出压降在数据手册特定 4mA 工况给出，RO=100Ω 是敏感性线性近似，不是任意压流曲线保证。

器件原始资料：
- [TI TLV1831/1832 数据手册 §§5.1、5.5、6.4](https://www.ti.com/lit/ds/symlink/tlv1831.pdf)
- [Diodes Inc. BZT52C4V7：5mA 规格/温漂](https://www.diodes.com/_files/datasheets/ds18004.pdf)；[BAT54WS](https://www.diodes.com/assets/Datasheets/ds30097.pdf)
- [Panasonic ERJUP3F2201V：0.25W、±1%、±100ppm](https://industrial.panasonic.com/ww/products/pt/anti-sulfurated-chip-resistors/models/ERJUP3F2201V)
- [Vishay CRCW high-power e3 系列](https://www.vishay.com/docs/20043/crcwhpe3.pdf)；[YAGEO RT 系列与 W/B 订货代码](https://www.yageogroup.com/content/datasheet/asset/file/pyu-rt_1-to-0-01_rohs_l)
