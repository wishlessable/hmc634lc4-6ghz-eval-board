# HMC634LC4 6 GHz 射频评估板 · Rev B5 v3

**2026-12-12 冻结，暂停投板。** 主板、THRU 直通板及两块校准片均处于工程验证阶段。打样目录和旧版说明保留历史记录。当前状态以本页和本次验收单为准，U1 留空，带片上电待审批。

| 任务 | 入口 |
|---|---|
| 在 KiCad 10.0.8 中查看设计 | [主板工程](RevB5_dot_v2/KiCad/HMC634LC4_6GHz_RevB5.kicad_pro) · [原理图 PDF](RevB5_dot_v2/KiCad/HMC634LC4_6GHz_RevB5_Schematic.pdf) · [BOM](RevB5_dot_v2/KiCad/HMC634LC4_6GHz_RevB5_BOM.csv) |
| 准备环境或离线复验 | [打开与复验](打开与复验.md) · [工程文件清单](工程文件_SHA256SUMS.txt) |
| 查阅本次验收 | [验收单](RevB5_dot_v2/Verification/WindowsNative/2026-12-12-01/B5-R2023b-01-验收/v3_原生复验验收单.md) · [运行证据与复现方法](RevB5_dot_v2/Verification/WindowsNative/2026-12-12-01/README.md) |
| 核对待测项 | [校准片阻焊](RevB5_dot_v2/NextOptimization/Mask/README.md) · [无片台架](RevB5_dot_v2/bench/RevB5_无芯片台架验收.md) · [热替身](RevB5_dot_v2/NextOptimization/Mechanical/README.md) |

## 本次验收范围

Windows 原生复验通过。KiCad 10.0.8、ngspice.dll、MATLAB R2023b 和 RF Toolbox 23.2 完成了原生脚本的全部必过检查。原签核手册指定的 R2026b 环境仍待验证。

主板从同轴端口到 U1 焊盘的无源模型在 6 GHz 有 9/9 个工况满足 S11 < −20 dB，最差余量为 **0.039 dB**。按 10 MHz 步长向上扫频，首个越限采样点为 6.02 GHz。THRU 双端 81 个组合中有 70 个在 6 GHz 达标。实板匹配、装夹重复性和有源性能待测。

偏置仿真中，18 组必过检查全部通过。25 条规格外诊断里有一条在延长高电平保持的模型假设下回升约 3.304 V。无片台架须复核欠压恢复及高阻残压。

## 冻结版本

标签 `rev-b5-v3-frozen` 标记本次含证据的快照。原始设计来自 [f404bbb](https://github.com/wishlessable/hmc634lc4-6ghz-eval-board/commit/f404bbb06fff0bcd059621773e2d57459aba7bd4)。冻结提交只增加验收证据、更新说明与哈希清单。用完整目录复验，在仓库根目录执行以下命令。

```powershell
python -B .\复验.py
```
