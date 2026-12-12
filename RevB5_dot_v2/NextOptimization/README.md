# Rev B5 下一步优化｜a8b4c7a 交接

**补丁可应用至所提供的源码基线；不是投板放行。** 来源为用户提供的 Git 归档快照，ZIP 提交标记 `a8b4c7a539e28f1a2b9b3392d31586011274242d`，ZIP SHA-256 `2d12d00381aa75ee485f36d2867d330b2579c98723a3cd49e743aec5be24c845`。旧工程 172 项、打样目录 11 项和五项锁定对象均核对；原 KiCad（含 BOM）、两份正式 Gerber、复核 Gerber与全部打样目录文件未修改。未联系板厂、未下单、未推送。

| 项目 | 状态 | 结果与剩余门槛 |
|---|---|---|
| P0-1 匹配校准片 | 部分完成・数字通过／制造待确认 | [KiCad/CAM 工程及复算](../Coupons/)。两片 ERC、DRC、原理图一致性、未连均为零；逐边比较最大约 0.086 µm（门槛 1 µm）；两组归档均通过重导和逐孔核对。25 µm 级局部阻焊开窗、背面开窗裁片、J1/J2 压接边和同批可追溯性须由厂方确认。验证线不参与提取，参考面结果待实测。两份 CAM 均为 **ENGINEERING HOLD**；[下单决策](校准片下单决策.md)建议保持独立铣边，不自行混拼。 |
| P0-2 清单 | 完成 | [范围与迁移](../release/清单范围与迁移.md)。排除规则不扩大；脚本 11 项回归通过，两份清单及新 manifest 复验。 |
| P0-3 原生签核 | v3 更新 · R2023b 复验通过 | [Windows 运行与验收](../Verification/WindowsNative/2026-12-12-01/README.md)。[原手册](Windows_原生签核运行手册.md)指定的 R2026b 平台仍待验证。暂停投板。 |
| P1-4 导热底座、P1-5 热替身 | 部分完成・工程图/台架方案 | [机械与热](Mechanical/)含 DXF、PDF、STEP、热替身图及空白记录表。复核基线定位、PTH 与热脚本，16 个模型工况复算一致。用同批一块 U1 留空 B5，不增 PCB 版型；加工公差、TIM 压缩、受力、散热和首启仍待验证。高温满偏置不放行。 |
| P1-6 原厂稳定性 | 阻塞 | [ADI HMC634LC4.zip](https://www.analog.com/media/en/simulation-models/s-parameters/HMC634LC4.zip) 未下载。此前仅查文件头，HTTP 503，大小未核实。没有以裸片/无源夹具代替的稳定性数字；可由你提供原厂包，或待可核实大小并明确许可后再取。 |
| P1-7 B4 缺件 | 完成（指定去嵌） | [恢复说明](B4_缺件恢复.md)。两个 B4 S2P 加到仓库根对应路径，原 23 项通过、零跳过；去嵌报告与留档逐字节相同。B2 脚本和模型有历史归档，未声称原生历史仿真通过。 |
| P2 Rev C | 研究完成 | [独立研究](../../RevC_study/)，4 项回归通过。散热、材料、限幅及保护精简均为研究，没有替换 Rev B5。 |

## 验证入口

在仓库根运行，归档复跑环境为 Linux；Windows 可用 Git Bash 执行后两条子 shell 命令。

```sh
python -B RevB5_dot_v2/NextOptimization/check_target_locks.py .
python -B RevB5_dot_v2/NextVerification/verify.py
python -B RevB5_dot_v2/release/manifest.py RevB5_dot_v2 --verify
(cd RevB5_dot_v2 && sha256sum -c SHA256SUMS)
(cd RevB5_dot_v2_打样目录 && sha256sum -c SHA256SUMS)
```

几何脚本及新旧 ZIP 可从 [校准片复算入口](../Coupons/操作入口.md)重放；去嵌和热数据都是模型，不把任何数字填入实测栏。VNA 及热样品验证前，按既有台架卡独立验收。

## 外部参考

- [ADI HMC634LC4 数据手册](https://www.analog.com/media/en/technical-documentation/data-sheets/hmc634lc4.pdf)，[B4 原仓库快照](https://github.com/wishlessable/hmc634lc4-6ghz-eval-board/tree/cb654ad1ee4c6e78a47cb3de0443696651ebe9d0)。
- [板厂工艺能力](https://www.jlc.com/portal/vtechnology.html)不是具体图元或批次的书面承诺。[下单备忘](校准片下单决策.md)保留需确认的问题。
- TIM、基材和限幅候选的原厂来源分别见 [机械](Mechanical/) 与 [Rev C](../../RevC_study/)。
