# Windows 原生复验与独立验收 · 2026-12-12

**Rev B5 v3 通过 R2023b 原生复验，暂停投板。** 运行编号为 `B5-R2023b-01`，从 2026-12-11 23:46:46 至 2026-12-12 00:19:57（UTC+8），用时 33 分 11 秒。`Reproduce_RevB5.ps1` 退出码为 0，运行目录未生成 `NO_RELEASE.txt`。

[独立验收单](B5-R2023b-01-验收/v3_原生复验验收单.md) · [原生复验结论](B5-R2023b-01/R2023b_复验结论.md) · [控制台记录](B5-R2023b-01-console.txt) · [结果核对](B5-R2023b-01-验收/evidence_review.json)

| 范围 | 结论 | 证据 |
|---|---|---|
| KiCad 与几何 | 主板 ERC、DRC、未连项、原理图与 PCB 差异均为零。两次网表与 BOM 检查一致。 | [ERC](B5-R2023b-01/ERC.json) · [DRC](B5-R2023b-01/DRC.json) · [网表](B5-R2023b-01/RevB5_Netlist.xml) · [BOM](B5-R2023b-01/source_parity.json) · [几何](B5-R2023b-01/board_geometry.json) · [RF 剖面](B5-R2023b-01/rf/rf_geometry.json) |
| ngspice | 规定、历史及补充记录 668/668。规格外诊断 24/25，保留欠压回升异常。 | [20 组状态](B5-R2023b-01/sim/run_status.json) · [工况清点](B5-R2023b-01/sim/transient_audit.json) · [B4 回归](B5-R2023b-01/sim/historical_b4.csv) · [B3 回归](B5-R2023b-01/sim/historical_b3.csv) · [异常波形](B5-R2023b-01/sim/diag_high_2.35V_20us.csv) |
| MATLAB | 主板 6 GHz 最差 S11 为 −20.03914 dB。标称数据和九工况包络分别记录。 | [数值判定](B5-R2023b-01/matlab_stage/matlab_numerical_check.json) · [九工况](B5-R2023b-01/matlab_stage/MainBoard_MATLAB/mainboard_9cases_6GHz.csv) · [扫频](B5-R2023b-01/matlab_stage/MainBoard_MATLAB/mainboard_5to8GHz_comparison.csv) · [SciPy 交叉核算](B5-R2023b-01-验收/rf_crosscheck.json) |
| 制造文件 | 本次暂存包及 v3 打样存档分别与独立重导文件比较，14/14 均一致。旧复核包的工艺说明保留历史暂停提示。 | [暂存包核对](B5-R2023b-01/gerber_export_parity.json) · [存档核对](B5-R2023b-01-验收/archived_gerber_recheck.json) · [三包比较](B5-R2023b-01-验收/three_packages.json) |
| 离线复验 | 74 项通过，按约定跳过 1 项需要 ADI 原厂 S 参数包的测试。 | [冻结前离线日志](B5-R2023b-01-验收/v3_offline.log) |

![主板九工况的 S11 扫频与 6 GHz 局部放大](B5-R2023b-01-验收/S11_review.png)

## 版本与证据范围

- 运行输入为原始设计提交 `f404bbb06fff0bcd059621773e2d57459aba7bd4`，对应本地设计 `75170e9`。验收记录中的 329 个文件和原始清单哈希指向冻结前的输入。B4 输入取自 `cb654ad`，原生入口 SHA-256 为 `a4b6855905dde3a37f5d3337099b346484b5de2f28bd5537a1cd33bb30e513e0`。
- [原始文件索引](original_artifacts.csv) 逐项记录 150 份原生记录的原始哈希、归档去向和公开副本哈希。54 份压缩原始波形、2 份导出 PDF 和当次暂存 Gerber ZIP 单独保留在本地原始运行目录。14 份 MATLAB 中间输入和脚本可从工程重建。打样目录继续使用设计提交中的锁定包。
- 日志已移除主机信息、启动命令和个人路径。原生日志中四个乱码案例标签按模型名称重录，数值沿用原文。网表的原理图路径已改为相对路径。独立验收单中的索引链接已指向当前归档。
- [本目录清单](SHA256SUMS) 以此目录为基准，覆盖公开记录和验收材料。工程根目录的 [离线复验](../../../../打开与复验.md) 同时校验这些文件。归档记录的旧计数、哈希和时间戳用于追溯历史运行。

## 在 Windows 上重跑 R2023b

使用 Windows、KiCad 10.0.8 标准库与自带的 Python、ngspice.dll、MATLAB R2023b 和 RF Toolbox 23.2。以下命令从工程根目录运行，要求 `kicad-cli.exe` 和 `matlab.exe` 已加入 PATH。输出写到系统临时目录下的新目录，原生脚本使用两个工作进程。手册中 R2026b 的指定环境另见[原签核步骤](../../../NextOptimization/Windows_原生签核运行手册.md)。

```powershell
$ErrorActionPreference = 'Stop'
$ki = Split-Path -Parent (Get-Command kicad-cli.exe -CommandType Application | Select-Object -First 1).Source
$mat = (Get-Command matlab.exe -CommandType Application | Select-Object -First 1).Source
$cliVersion = & (Join-Path $ki 'kicad-cli.exe') version
if ($LASTEXITCODE -ne 0 -or "$cliVersion".Trim() -ne '10.0.8') { throw '需要 KiCad 10.0.8' }
& $mat -wait -batch "disp(version); disp(ver('rf')); assert(strcmpi(version('-release'),'2023b')); assert(~isempty(ver('rf'))); assert(license('test','RF_Toolbox'));"
if ($LASTEXITCODE -ne 0) { throw '请核对 MATLAB R2023b 与 RF Toolbox' }
$out = Join-Path ([IO.Path]::GetTempPath()) ('B5-R2023b-' + [guid]::NewGuid().ToString('N'))
$params = @{
    KiCadBin = $ki
    MatlabExe = $mat
    BaselineB4 = (Resolve-Path -LiteralPath '.\复验参考\B4_cb654ad').ProviderPath
    Project = (Resolve-Path -LiteralPath '.\RevB5_dot_v2\KiCad').ProviderPath
    Output = $out
    Workers = 2
}
Start-Transcript -Path ($out + '-console.txt') -NoClobber
try {
    & '.\RevB5_dot_v2\release\Reproduce_RevB5.ps1' @params
    $rc = $LASTEXITCODE
    Write-Output "Reproduce_RevB5 exit=$rc"
    if ($rc -ne 0 -or (Test-Path -LiteralPath (Join-Path $out 'NO_RELEASE.txt'))) { throw '原生复验失败' }
    Write-Output $out
} finally {
    Stop-Transcript
}
```

重新运行后按上表核对各项产物。制造复导出的时间戳会随运行变化，应对照归一化后的图层、钻孔、作业文件与 CRC。投板、装片和上电分别等待后续工程决策。
