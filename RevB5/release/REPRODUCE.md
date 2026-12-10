# Rev B5 验证复现

资格验证只读取 B4 和 Rev B5 源文件，输出到一个新目录。不会上传 GitHub、下单或修改任何旧版。B4 参照以 Git commit `cb654ad1ee4c6e78a47cb3de0443696651ebe9d0` 为准；`THRU_RevB_Gerber.zip` 是沿用的独立原件，文件名、内容和 SHA-256 都必须保持不变。

## Windows PowerShell + KiCad 10

从解压后的工程包目录调用，路径示例故意包含中文。将路径改为实际位置。需要 KiCad 10 的 Python、pcbnew、kicad-cli、ngspice.dll，以及本机可正常启动的 MATLAB + RF Toolbox。先运行 `matlab.exe -batch "disp(version)"` 验证 MATLAB 能正常启动。

```powershell
& '.\release\Reproduce_RevB5.ps1' `
  -KiCadBin 'C:\KiCad\10.0\bin' `
  -BaselineB4 'D:\工程\hmc634lc4-6ghz-eval-board' `
  -Project '.\KiCad' `
  -Output 'D:\复算输出\射频板_RevB5_第一次' `
  -MatlabExe 'C:\MATLAB\R2026b\bin\matlab.exe'
```

脚本遇到未通过的门槛返回非零，写出 `NO_RELEASE.txt`，不生成上传板厂用的制造包。运行前无需编辑脚本或移动源目录。建议从有 Py3.10+ 的 KiCad 10 启动；脚本把 Windows DLL 搜索路径放在 KiCad 的 `bin`，把 SPICE deck 直接传入 DLL，避免向 DLL 传入中文 deck 文件名。PowerShell/Windows 实际执行必须由有此环境的机器回放；在 Linux 路径上使用相同 Python 构建和后处理不等于 Windows 验收。

若已拿到完整 ZIP，先核对其中清单：

```powershell
& 'C:\KiCad\10.0\bin\python.exe' '.\release\manifest.py' '.' --verify
```

## 原生 MATLAB 和独立 FEM 的区别

`rf/extract_revb_profiles.py` 从实际载入的覆铜 PCB 提取母板/THRU 轮廓，记录 PCB SHA。既重现历史的 0.01 mm 采样比较，也对同一分段线性轮廓逐段检查端点和左右极限。其数值判据不使用预存 RF 结果。

`rf/stage_matlab.py` 在一次性的目录中读取相同新轮廓，以不改数值算法的 `verify_revb_full_copper.m` 启动原生 MATLAB。不会复用 B4 输出表伪装为 B5 的运行结果。单独的 `rf/replay_fem.py` 使用 NumPy/SciPy 重做网格与稀疏 FEM，再级联 5–8 GHz S 参数；同样读实际提取的母板轮廓。要运行该独立复核，需 Python 环境安装 NumPy、SciPy：

```text
python -B rf/replay_fem.py --profiles <资格输出/rf> --baseline <未动的B4> --out <独立FEM输出>
```

独立 FEM 既不是指定的 MATLAB 运行，也不是 VNA 数据。工程包的结论必须分别标示。

## 结果版本与制造数据

- DRC 同一检出需包括 0 规则违规、0 未连、0 原理图 parity；阶段文件不得拿上一个副本的报表代用。
- 板线中心定义 42.00 × 40.00 mm；KiCad gbrjob 可能使用含 Edge.Cuts 描绘笔宽的边界盒（42.05 × 40.05 mm），不应据此缩放 Gerber。
- `release/check_gerbers.py` 从同一 PCB 独立导出，再和 ZIP 成员逐个比对，忽略的仅是创建时标。11 个 Gerber + 2 个钻孔 + 1 个 job + notes + PNG 共 16 个文件。29 个必填盖孔坐标独立对照冻结表，不以视觉对齐代替钻孔核对。
- 首次只评估裸板和留空 U1 的假负载试验；无片台架与带片限流卡的实测数据不得从模型回填。
