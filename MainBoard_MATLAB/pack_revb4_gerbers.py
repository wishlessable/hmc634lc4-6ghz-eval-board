

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pcbnew as k

ROOT = Path(__file__).resolve().parents[1]
MFG_DIR = ROOT / "制造文件"
IMP_PNG = ROOT / "MainBoard_MATLAB" / "IMPEDANCE_AND_FAB_TABLE.png"


def find_kicad_cli() -> str:
    env_cli = os.environ.get("KICAD_CLI")
    if env_cli and Path(env_cli).exists():
        return env_cli
    on_path = shutil.which("kicad-cli")
    if on_path:
        return on_path
    py_bin = Path(sys.executable).resolve().parent
    for name in ("kicad-cli.exe", "kicad-cli"):
        cand = py_bin / name
        if cand.exists():
            return str(cand)
    for base in (Path(r"C:\KiCad"), Path(r"C:\Program Files\KiCad")):
        if base.exists():
            for hit in sorted(base.glob("**/bin/kicad-cli.exe"), reverse=True):
                return str(hit)
    raise FileNotFoundError("Could not locate kicad-cli. Set KICAD_CLI or run via KiCad's Python.")


def export_and_pack_main(pcb_path: Path, out_zip: Path, asm_pdf: Path):
    kicad_cli = find_kicad_cli()
    board = k.LoadBoard(str(pcb_path))
    # This design has one rectangular outline. Use routed centerlines for the finished size.
    edges = [x for x in board.GetDrawings() if x.GetLayer() == k.Edge_Cuts]
    if len(edges) != 1 or edges[0].GetShape() != k.SHAPE_T_RECT:
        raise ValueError('Expected one rectangular Edge.Cuts outline')
    edge_bb = k.BOX2I(edges[0].GetStart(), edges[0].GetEnd() - edges[0].GetStart())
    w_mm = k.ToMM(edge_bb.GetWidth())
    h_mm = k.ToMM(edge_bb.GetHeight())

    # Plot an assembly-only copy. Keep one designator per body and preserve manufacturing copper.
    with tempfile.TemporaryDirectory(prefix="hmc_b4_asm_") as scratch:
        for fp in board.GetFootprints():
            for item in list(fp.GraphicalItems()):
                if item.GetClass()=="PCB_TEXT" and item.GetText() in ("${REFERENCE}","%R"):
                    item.SetText("")
            ref=fp.Reference()
            ref.SetVisible(True)
            ref.SetLayer(k.F_Fab)
            ref.SetPosition(fp.GetPosition())
            name=fp.GetReference()
            if name.startswith(("D","Z")):
                # Keep the cathode mark visible in the body outline.
                dx,dy=(1.25,0) if abs(fp.GetOrientationDegrees())==90 else (0,-0.94)
                if name=="D12": dx,dy=0,1.10
                ref.SetPosition(fp.GetPosition()+k.VECTOR2I(k.FromMM(dx),k.FromMM(dy)))
            if name=="J3":
                ref.SetPosition(fp.GetPosition()+k.VECTOR2I(k.FromMM(-5.08),k.FromMM(-1.72)))
            ref.SetTextAngleDegrees(0)
            size=0.44 if fp.GetReference().startswith(("C","R","D","Z")) else 0.65
            ref.SetTextSize(k.VECTOR2I(k.FromMM(size),k.FromMM(size)))
            ref.SetTextThickness(k.FromMM(0.08))
        asm_board=Path(scratch)/"assembly.kicad_pcb"
        k.SaveBoard(str(asm_board),board)
        subprocess.run([kicad_cli,"pcb","export","pdf","--layers","F.Fab,Edge.Cuts",
                        "--exclude-value","--black-and-white","--scale","0",
                        "-o",str(asm_pdf),str(asm_board)],check=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix="hmc634_revb4_gbr_"))
    try:
        layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"
        subprocess.run([
            kicad_cli, "pcb", "export", "gerbers",
            "--layers", layers,
            "--board-plot-params",
            "--check-zones",
            "-o", str(tmp_dir),
            str(pcb_path),
        ], check=True)
        subprocess.run([
            kicad_cli, "pcb", "export", "drill",
            "--format", "excellon",
            "--drill-origin", "absolute",
            "--excellon-units", "mm",
            "--excellon-separate-th",
            "-o", str(tmp_dir) + os.sep,
            str(pcb_path),
        ], check=True)
        for f in list(tmp_dir.glob("*-drl_map.*")):
            f.unlink()

        # Verify every mandatory POFV via against PTH.drl
        pth_drl = list(tmp_dir.glob("*-PTH.drl"))[0]
        drl_txt = pth_drl.read_text(encoding="ascii")
        tools = {}
        cur_tool = None
        drl_holes = []
        for line in drl_txt.splitlines():
            m_t = re.match(r"^(T\d+)C([0-9.]+)", line.strip())
            if m_t:
                tools[m_t.group(1)] = float(m_t.group(2))
            elif re.match(r"^T\d+$", line.strip()):
                cur_tool = line.strip()
            else:
                m_xy = re.match(r"^X([+-]?[0-9.]+)Y([+-]?[0-9.]+)", line.strip())
                if m_xy and cur_tool in tools:
                    drl_holes.append((float(m_xy.group(1)), float(m_xy.group(2)), tools[cur_tool]))

        j1 = board.FindFootprintByReference("J1")
        x0 = k.ToMM(j1.GetPosition().x)
        y_rf = k.ToMM(j1.GetPosition().y)
        mandatory = []
        for t in board.GetTracks():
            if t.GetClass() != "PCB_VIA":
                continue
            vx = k.ToMM(t.GetPosition().x)
            vy = k.ToMM(t.GetPosition().y)
            drl = round(k.ToMM(t.GetDrillValue()), 3)
            lx = vx - x0
            in_j_window = (lx <= 6.48 or lx >= 35.52) and abs(vy - y_rf) <= 5.26
            in_u1_ep = abs(drl - 0.30) < 0.01
            if in_j_window or in_u1_ep:
                mandatory.append((round(vx, 3), round(-vy, 3), drl, "U1_EP" if in_u1_ep else "J1J2_LAUNCH"))

        mandatory.sort(key=lambda r: (r[0], r[1]))
        for mx, my, md, tag in mandatory:
            matches = [h for h in drl_holes if abs(h[0] - mx) < 0.002 and abs(h[1] - my) < 0.002 and abs(h[2] - md) < 0.002]
            assert len(matches) == 1, f"Mandatory POFV ({mx}, {my}, D={md}, {tag}) not matched uniquely! matches={matches}"

        n_u1 = sum(1 for r in mandatory if r[3] == "U1_EP")
        n_j = sum(1 for r in mandatory if r[3] == "J1J2_LAUNCH")
        assert n_u1 == 9 and n_j == 20, f"Unexpected POFV counts: U1_EP={n_u1}, J1J2={n_j}"
        print(f"Verified {len(mandatory)} mandatory POFV vias in {pth_drl.name} (U1_EP={n_u1}, J1J2_LAUNCH={n_j}), board={w_mm:.2f}x{h_mm:.2f} mm")

        notes = [
            f"HMC634LC4 6 GHz 驱动放大器评估板 Rev B4（W=0.180/flat=0.720 全退地铜 + 裸铜段 0.325 mm 50 Ω 补偿 + TLV1832 65ns高速OVP/RC吸收/故障期LM2776负压钳位联锁），{w_mm:.1f} × {h_mm:.1f} mm",
            "请在制前工程确认叠层、阻抗、板边压接铜皮及树脂塞孔工艺（并核对同包内 IMPEDANCE_AND_FAB_TABLE.png）。",
            "四层 JLC04161H-7628(Standard)，1.6 mm 档（标称 1.59 mm ±10%），外层 1 oz，内层 0.5 oz，绿色阻焊，沉金 ENIG (1u\")，单片直锣出货。",
            "单端接地共面波导（GCPW）：L1 参考 L2（7628 PP 0.2104 mm，Dk 4.4），盖绿油均匀主线（X=6.605~17.869 mm 及 24.131~35.395 mm）设计 W=0.306 mm，S=0.200 mm，控阻 50 Ω ±10% 并随板提供同叠层 TDR 报告。",
            "【严禁改图形】X=0~6.605 mm（及对称端）的 Samtec 压接焊盘、W=0.180/flat=0.720 渐变窄颈、W=0.325 裸铜段与顶层退地铜区锁定勿改；阻抗补偿仅限盖绿油均匀主线并请回传补偿后 W/S。",
            "【严禁削板边铜】J1/J2 信号触点与顶面接地压片刻意延伸至成品直铣边，请保留双面阻焊开窗、金面平整与原板边位置，去毛刺勿伤金面；压接区避开 V 割、邮票孔、拼板连接点、字符与板厂编号。",
            f"下列 {len(mandatory)} 个过孔（含 U1 底部 9 个 Ø0.30 mm 散热孔与 J1/J2 压接开窗区 20 个 Ø0.25 mm 缝合孔）必须做非导电树脂填孔、双面磨平并电镀盖铜（POFV）；其余 Ø0.25 mm 过孔全板一并填盖。J1/J2 螺钉孔（Ø2.0574 mm）、J3 电源端子孔（Ø1.30 mm）及四角 M2.5 安装孔（Ø2.70 mm）保持开通。",
            "以下 X_mm、Y_mm、Drill_mm 与压缩包内 PTH.drl 使用完全相同的绝对坐标与 Y 方向：",
            "X_mm       Y_mm       Drill_mm   Region",
        ]
        for mx, my, md, tag in mandatory:
            notes.append(f"{mx:8.3f}   {my:8.3f}   {md:6.3f}     {tag}")

        (tmp_dir / "FAB_NOTES.txt").write_text("\r\n".join(notes) + "\r\n", encoding="utf-8-sig")
        shutil.copy2(IMP_PNG, tmp_dir / "IMPEDANCE_AND_FAB_TABLE.png")

        files = sorted(tmp_dir.iterdir(), key=lambda p: p.name)
        MFG_DIR.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in files:
                zf.write(f, f.name)
        sha = hashlib.sha256(out_zip.read_bytes()).hexdigest()
        print(f"Packed {out_zip.name}: {len(files)} files ({out_zip.stat().st_size} bytes), SHA256={sha}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    export_and_pack_main(
        ROOT / "HMC634LC4_6GHz_RevA.kicad_pcb",
        MFG_DIR / "HMC634LC4_RevB4_Gerber.zip",
        ROOT / "HMC634LC4_6GHz_RevB4_Assembly_Top.pdf",
    )
    print("Note: Already-audited THRU_RevB_Gerber.zip / THRU_SingleEnd_W18_Gerber.zip kept untouched.")
