# Windows 原生签核｜在目标工程独立运行并留证

> **v3 冻结记录（2026-12-12）**　KiCad 10.0.8 与 MATLAB R2023b 的 Windows 原生复验已通过。独立工程内含 B4 输入，复现该次运行请使用[对应命令及验收记录](../Verification/WindowsNative/2026-12-12-01/README.md)。下文保留最初指定 R2026b 的流程。工程暂停投板。

已对照用户交付的 `建板@a8b4c7a` 文件及 B4 输入。目标入口 `RevB5_dot_v2/release/Reproduce_RevB5.ps1` 的 SHA-256 为 `a4b6855905dde3a37f5d3337099b346484b5de2f28bd5537a1cd33bb30e513e0`。**以下是应执行的步骤，不是 Windows/MATLAB 已通过的记录。**

**准备：** Windows PowerShell 5.1 或 7，KiCad 10.0.8 的 `bin`（`kicad-cli.exe`、可导入 pcbnew 的 `python.exe`、`ngspice.dll`），MATLAB R2026b + RF Toolbox。在仓库根检查基线为 `a8b4c7a`，已合入补丁者检查它是祖先。附带的 `B4_cb654ad_复现输入快照.zip`（SHA-256 `ec4221a8e8bab02f3897d9a8979848ba0191c05973f9dbb309d22d5c0912ebcf`）解压到独立目录；`$b4` 指向**解压后的 B4-cb654ad 目录**，不是 ZIP、上级目录或 B5。不要覆盖冻结工程，不把 B4 里的旧 Gerber 当作 B5。

**运行：** 从 `建板` 根在 PowerShell 执行，先改示例路径。输出的父目录要已存在，`$out` 及同名日志**均不得已存在**，也不要放在 B4/B5 树内。出现错误停止并保留日志；重试用新目录。

```powershell
$ErrorActionPreference = 'Stop'
$bin = 'C:\Program Files\KiCad\10.0\bin'
$matlab = 'C:\Program Files\MATLAB\R2026b\bin\matlab.exe'
$b4 = 'D:\射频复现\B4-cb654ad'
$out = 'D:\射频复现\B5-原生签核-01'
$proj = (Resolve-Path -LiteralPath '.\RevB5_dot_v2\KiCad').ProviderPath
$py = Join-Path $bin 'python.exe'
$log = $out + '-console.txt'
if ((Test-Path -LiteralPath $out) -or (Test-Path -LiteralPath $log)) { throw '请选择新的输出名' }
Start-Transcript -Path $log
try {
  $kv = & (Join-Path $bin 'kicad-cli.exe') version
  if ($LASTEXITCODE -ne 0 -or "$kv".Trim() -ne '10.0.8') { throw "KiCad CLI 版本异常: $kv" }
  "KiCad CLI: $kv"
  & $py -B -c "import os,sys,ctypes; p=sys.argv[1]; h=os.add_dll_directory(p); import pcbnew; print(pcbnew.Version()); ctypes.CDLL(os.path.join(p,'ngspice.dll'))" $bin
  if ($LASTEXITCODE -ne 0) { throw '检查 pcbnew、ngspice.dll 或 DLL 依赖' }
  & $matlab -batch "disp(version); disp(ver('rf')); assert(strcmpi(version('-release'),'2026b')); assert(~isempty(ver('rf'))); assert(license('test','RF_Toolbox'));"
  if ($LASTEXITCODE -ne 0) { throw '检查 MATLAB 版本、RF Toolbox 或许可' }
  & '.\RevB5_dot_v2\release\Reproduce_RevB5.ps1' `
    -KiCadBin $bin -BaselineB4 $b4 -Project $proj -Output $out -MatlabExe $matlab -Workers 2
  $rc = $LASTEXITCODE
  "Reproduce_RevB5 exit=$rc"
  if ($rc -ne 0 -or (Test-Path -LiteralPath (Join-Path $out 'NO_RELEASE.txt'))) { throw '未通过原生流程' }
} finally { Stop-Transcript }
```

**判读：** 同一新输出目录的退出码必须为 0、无 `NO_RELEASE.txt`，并保存以下文件。中途抛异常即未完成，不能以没有该文件当作通过。

| 闸门 | 核对并留存 |
|---|---|
| KiCad | `ERC.json`、`DRC.json`（含未连及原理图一致性）；`source_parity.json`、`board_geometry.json`、`RF_structure.json`、`rf/rf_geometry.json`，须满足各自门槛。 |
| Windows ngspice | `sim/run_status.json`：当前脚本 20 类，18 个 `classification=RELEASE_GATE` 均应存在且 `code=0`；2 个域外诊断单列。留存 `sim/historical_b4.csv`（33 项）、`sim/historical_b3.csv`（21 项）、`sim/transient_audit.json`。 |
| MATLAB | `matlab_stage/matlab_numerical_check.json` 中 `numerical_gate=true`、`pass_count=9`、`pcb_sha256` 匹配基线；附 `matlab_stage/MainBoard_MATLAB/mainboard_9cases_6GHz.csv` 和该目录的扫频 CSV。 |
| 制造一致性 | `gerber_export_parity.json` 的 `pass=true`、`files` 全真和 CRC 通过；对 `staged/HMC634LC4_RevB5_Gerber.zip` 留当次 SHA-256。该脚本比较本次暂存包与独立重导，**不是与已有正式 ZIP 的逐项比对**，也不授权替换。若要核对正式件，应另对已有正式 ZIP 调用同一 `release/check_gerbers.py`（参数：`--cli --pcb --zip --table --out`），输出用新文件名；该工具的文字检查并非逐字比较 FAB_NOTES。 |

**交回：** 将上述输出、日志、工具版本、输入/输出哈希和日期归档至 `RevB5_dot_v2/Verification/WindowsNative/<日期-编号>/`，先审查路径/用户名等私密信息；大波形另存并记 SHA-256。合入新证据后重新审核清单范围。旧复核版仍禁止投板；Windows 验收不能替代 CAM、热试验、带片审批或校准件验收。
