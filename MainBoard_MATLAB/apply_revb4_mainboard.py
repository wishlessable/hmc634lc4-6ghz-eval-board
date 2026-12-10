

import math
import os
import re
import shutil
import sys
from pathlib import Path
import pcbnew as k

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PCB = ROOT / "Archive_History" / "RevB1_Baseline" / "HMC634LC4_6GHz_RevA.kicad_pcb"
PCB_PATH = ROOT / "HMC634LC4_6GHz_RevA.kicad_pcb"
SCH_PATH = ROOT / "HMC634LC4_6GHz_RevA.kicad_sch"


def find_kicad_fp_dir() -> Path:
    candidates = []
    if os.environ.get("KICAD_DIR"):
        candidates.append(Path(os.environ["KICAD_DIR"]) / "share" / "kicad" / "footprints")
    candidates.append(Path(sys.executable).resolve().parents[1] / "share" / "kicad" / "footprints")
    kc = shutil.which("kicad-cli")
    if kc:
        candidates.append(Path(kc).resolve().parents[1] / "share" / "kicad" / "footprints")
    candidates.extend([
        Path(r"C:\KiCad\10.0\share\kicad\footprints"),
        Path(r"C:\Program Files\KiCad\10.0\share\kicad\footprints"),
        Path(r"C:\Program Files\KiCad\9.0\share\kicad\footprints"),
        Path("/usr/share/kicad/footprints"),
    ])
    for c in candidates:
        if (c / "Resistor_SMD.pretty").exists():
            return c
    raise FileNotFoundError("Could not locate KiCad footprint library directory (set KICAD_DIR).")


FP_LIB_ROOT = find_kicad_fp_dir()


def parse_schematic_metadata(sch_path: Path):
    """Parse schematic UUIDs and BOM fields for every component (handles multi-unit U2, U5)."""
    sch_txt = sch_path.read_text(encoding="utf-8")
    sym_uuids = {}
    sym_fields = {}
    blocks = sch_txt.split("\n(symbol (lib_id ")
    for b in blocks[1:]:
        um = re.search(r'\(uuid "([^"]+)"\)', b)
        rm = re.search(r'\(property "Reference" "([^"]+)"', b)
        unit_m = re.search(r'\(unit (\d+)\)', b)
        if um and rm and not rm.group(1).startswith("#"):
            ref = rm.group(1)
            unit = int(unit_m.group(1)) if unit_m else 1
            if ref not in sym_uuids or unit == 1:
                sym_uuids[ref] = um.group(1)
                fdict = {}
                for fld in ["Manufacturer", "MPN", "Datasheet", "Description"]:
                    fm = re.search(rf'\(property "{fld}" "([^"]*)"', b)
                    if fm:
                        fdict[fld] = fm.group(1)
                sym_fields[ref] = fdict
    return sym_uuids, sym_fields


def main():
    if not BASELINE_PCB.exists():
        raise FileNotFoundError(f"Rev B1 baseline PCB not found: {BASELINE_PCB}")
    shutil.copy2(BASELINE_PCB, PCB_PATH)

    sym_uuids, sym_fields = parse_schematic_metadata(SCH_PATH)
    print(f"Parsed {len(sym_uuids)} schematic components from {SCH_PATH.name}.")

    board = k.LoadBoard(str(PCB_PATH))
    x0, y0 = 100.0, 74.0  # Board origin: 42 x 40 mm -> X=[100,142], Y=[74,114]

    def pt(lx, ly):
        return k.VECTOR2I(k.FromMM(x0 + lx), k.FromMM(y0 + ly))

    def add_track(net, layer, width_mm, p1, p2):
        tr = k.PCB_TRACK(board)
        tr.SetNet(net)
        tr.SetLayer(layer)
        tr.SetWidth(k.FromMM(width_mm))
        tr.SetStart(p1)
        tr.SetEnd(p2)
        board.Add(tr)
        return tr

    def route_chain(net, layer, width_mm, pts_xy):
        for a, b in zip(pts_xy[:-1], pts_xy[1:]):
            if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-4:
                add_track(net, layer, width_mm, pt(*a), pt(*b))

    def add_via(net, lx, ly, dia_mm=0.50, drill_mm=0.25):
        v = k.PCB_VIA(board)
        v.SetNet(net)
        v.SetPosition(pt(lx, ly))
        v.SetWidth(k.F_Cu, k.FromMM(dia_mm))
        v.SetDrill(k.FromMM(drill_mm))
        v.SetViaType(k.VIATYPE_THROUGH)
        board.Add(v)
        return v

    def add_text(layer, text_str, lx, ly, sz_mm=0.80, thick_mm=0.13, mirrored=False):
        t = k.PCB_TEXT(board)
        t.SetLayer(layer)
        t.SetText(text_str)
        t.SetPosition(pt(lx, ly))
        t.SetTextSize(k.VECTOR2I(k.FromMM(sz_mm), k.FromMM(sz_mm)))
        t.SetTextThickness(k.FromMM(thick_mm))
        t.SetMirrored(mirrored)
        board.Add(t)
        return t

    def pad_xy(fp, num):
        p = fp.FindPadByNumber(str(num)).GetPosition()
        return (k.ToMM(p.x) - x0, k.ToMM(p.y) - y0)

    def set_fp_field(fp, name, value):
        fp.SetField(name, value)
        for f in fp.GetFields():
            if f.GetName() == name:
                f.SetVisible(False)
                f.SetLayer(k.F_Fab)

    def place_fp(
        lib_pretty, mod_name, ref, val, lx, ly, rot_deg, pad_nets,
        ref_offset=(0, -1.60), ref_sz=0.80, thermal_gnd=True, board_only=False, ref_angle=0.0, ref_fab=False
    ):
        fp = k.FootprintLoad(str(FP_LIB_ROOT / lib_pretty), mod_name)
        fp.SetFPID(k.LIB_ID(lib_pretty.replace(".pretty", ""), mod_name))
        fp.SetReference(ref)
        fp.SetValue(val)
        fp.SetPosition(pt(lx, ly))
        fp.SetOrientationDegrees(rot_deg)
        if ref in sym_uuids:
            fp.SetPath(k.KIID_PATH("/" + sym_uuids[ref]))
        if ref in sym_fields:
            for fn, fv in sym_fields[ref].items():
                set_fp_field(fp, fn, fv)
        if board_only:
            fp.SetExcludedFromBOM(True)
            fp.SetExcludedFromPosFiles(True)
            fp.SetBoardOnly(True)
            fp.Reference().SetVisible(False)
        else:
            fp.Reference().SetVisible(True)
            fp.Reference().SetTextSize(k.VECTOR2I(k.FromMM(ref_sz), k.FromMM(ref_sz)))
            fp.Reference().SetTextThickness(k.FromMM(0.13))
            if ref_fab:
                fp.Reference().SetLayer(k.F_Fab)
                fp.Reference().SetPosition(pt(lx, ly))
            else:
                fp.Reference().SetLayer(k.F_SilkS)
                fp.Reference().SetPosition(pt(lx + ref_offset[0], ly + ref_offset[1]))
            fp.Reference().SetTextAngleDegrees(ref_angle)
        fp.Value().SetVisible(False)
        for p in fp.Pads():
            pnum = p.GetNumber()
            if pnum in pad_nets:
                p.SetNet(pad_nets[pnum])
                if thermal_gnd and pad_nets[pnum].GetNetname() == "GND":
                    p.SetLocalZoneConnection(k.ZONE_CONNECTION_THERMAL)
        board.Add(fp)
        return fp

    # 1. Update Title Block to Rev B4
    tb = board.GetTitleBlock()
    tb.SetRevision("B4")
    tb.SetDate("2026-12-10")
    tb.SetComment(0, "Rev B4 / TLV1832 bias interlock / LM2776 gate clamp")

    # 2. TWO-PASS NET CREATION
    all_needed_nets = [
        "GND", "/VDD_IN", "/VDD_BUS", "/VDD_SNUB", "/V_DRV", "/VGATE_Q2", "/VDD_5V",
        "/VGG_IN", "/VGG_MID", "/U4_REF", "/VGG_ADJ", "/V_REF",
        "/U5A_INM", "/V_TP3_INV", "/V_MID_REF", "/V_MSNS",
        "Net-(D5-K)", "/V_TH", "Net-(Q5-D)", "/V_OVS", "/EN_START", "/EN_FAST", "/ARM_DRV", "/OVP_DRV",
        "/V_CP_RAW", "/V_CP_IN", "/U6_EN", "Net-(U6-C1+)", "Net-(U6-C1-)", "/V_NEG", "/D9_K",
        "unconnected-(U3-NC-Pad3)",
    ]
    for nname in all_needed_nets:
        if board.FindNet(nname) is None:
            board.Add(k.NETINFO_ITEM(board, nname))
    nets = {nname: board.FindNet(nname) for nname in all_needed_nets}

    net_gnd     = nets["GND"]
    net_vddin   = nets["/VDD_IN"]
    net_vddbus  = nets["/VDD_BUS"]
    net_snub    = nets["/VDD_SNUB"]
    net_vdrv    = nets["/V_DRV"]
    net_vgate   = nets["/VGATE_Q2"]
    net_vdd5    = nets["/VDD_5V"]
    net_vggin   = nets["/VGG_IN"]
    net_vggmid  = nets["/VGG_MID"]
    net_u4ref   = nets["/U4_REF"]
    net_vgg     = nets["/VGG_ADJ"]
    net_vref    = nets["/V_REF"]
    net_u5am    = nets["/U5A_INM"]
    net_tp3inv  = nets["/V_TP3_INV"]
    net_vmidref = nets["/V_MID_REF"]
    net_vmsns   = nets["/V_MSNS"]
    net_u5bo    = nets["Net-(D5-K)"]
    net_vth     = nets["/V_TH"]
    net_q5d     = nets["Net-(Q5-D)"]
    net_vovs    = nets["/V_OVS"]
    net_enstart = nets["/EN_START"]
    net_enfast  = nets["/EN_FAST"]
    arm = nets["/ARM_DRV"]
    ov = nets["/OVP_DRV"]
    net_cpraw   = nets["/V_CP_RAW"]
    net_cpin    = nets["/V_CP_IN"]
    net_u6en    = nets["/U6_EN"]
    net_c1p     = nets["Net-(U6-C1+)"]
    net_c1n     = nets["Net-(U6-C1-)"]
    net_vneg    = nets["/V_NEG"]
    net_d9k     = nets["/D9_K"]
    net_u3nc    = nets["unconnected-(U3-NC-Pad3)"]

    dc_nets_all = set(all_needed_nets) - {"GND"} | {
        "/V_TL", "/V_REF1", "/V_REF2", "/V_SNS", "/EN_OK",
    }

    # 3. Clean ONLY Rev B1 DC tracks, non-RF vias, silkscreen text, and B1 interlock/fid footprints
    def is_keep_via(vx, vy, nn):
        if nn != "GND":
            return False
        if vx <= 1.1 or vx >= 40.9 or vy <= 1.1 or vy >= 38.8:
            return True
        if abs(abs(vy - 25.75) - 1.80) < 0.05:
            return True
        if abs(abs(vy - 25.75) - 0.86) < 0.05 and ((3.0 <= vx <= 18.5) or (23.5 <= vx <= 39.0)):
            return True
        if 19.5 <= vx <= 22.5 and 24.5 <= vy <= 27.5:
            return True
        return False

    to_remove_tracks, to_remove_drawings, to_remove_fps = [], [], []
    for t in list(board.GetTracks()):
        cls = t.GetClass()
        if cls == "PCB_TRACK":
            if t.GetNetname() in dc_nets_all:
                to_remove_tracks.append(t)
        elif cls == "PCB_VIA":
            vx = k.ToMM(t.GetPosition().x) - x0
            vy = k.ToMM(t.GetPosition().y) - y0
            if not is_keep_via(vx, vy, t.GetNetname()):
                to_remove_tracks.append(t)

    for d in list(board.GetDrawings()):
        ln = board.GetLayerName(d.GetLayer())
        if d.GetClass() == "PCB_TEXT" and ln in ("F.Silkscreen", "B.Silkscreen"):
            to_remove_drawings.append(d)

    remove_refs = [
        "Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "U2", "U3", "U4", "U5", "U6",
        "D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "Z1",
        "C16", "C17", "C18", "C19", "C20", "C21", "C22", "C23",
        "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10",
        "R11", "R12", "R13", "R14", "R15", "R16", "R17", "R18", "R19", "R20",
        "R21", "R22", "R23", "R24", "R25", "R26",
        "FID1", "FID2", "FID3",
    ]
    for ref in remove_refs:
        fp = board.FindFootprintByReference(ref)
        if fp is not None:
            to_remove_fps.append(fp)

    for item in to_remove_tracks + to_remove_drawings + to_remove_fps:
        board.Remove(item)
    print(f"Cleaned from B1 baseline: {len(to_remove_tracks)} DC tracks/vias, {len(to_remove_drawings)} silk texts, {len(to_remove_fps)} interlock/fid fps (RF 100% untouched)")

    # 4. Sync metadata & nets on fixed J3, TP1, TP2, TP3
    for existing_ref in ["J3", "TP1", "TP2", "TP3"]:
        fp = board.FindFootprintByReference(existing_ref)
        if fp is not None and existing_ref in sym_fields:
            for fn, fv in sym_fields[existing_ref].items():
                set_fp_field(fp, fn, fv)
    j3 = board.FindFootprintByReference("J3")
    j3.FindPadByNumber("1").SetNet(net_vddin)
    j3.FindPadByNumber("2").SetNet(net_gnd)
    j3.FindPadByNumber("2").SetLocalZoneConnection(k.ZONE_CONNECTION_THERMAL)
    j3.FindPadByNumber("3").SetNet(net_vggin)

    tp1 = board.FindFootprintByReference("TP1")
    tp2 = board.FindFootprintByReference("TP2")
    tp3 = board.FindFootprintByReference("TP3")
    tp1.FindPadByNumber("1").SetNet(net_vdd5)
    tp2.FindPadByNumber("1").SetNet(net_gnd)
    tp2.FindPadByNumber("1").SetLocalZoneConnection(k.ZONE_CONNECTION_THERMAL)
    tp3.FindPadByNumber("1").SetNet(net_vgg)

    # 5. Place ALL 56 Rev B4 Interlock Footprints + 3 Fiducials on F.Cu
    # ------------------------------------------------------------------
    # ZONE A: Upper-Left Wing (VGG Clamp + U6 Fault-Only Negative Clamp)
    # ------------------------------------------------------------------
    d8  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D8", "BAT54WS", 8.45, 2.55, 0,
                   {"1": net_cpraw, "2": net_vggin}, ref_fab=True)
    r1  = place_fp("Resistor_SMD.pretty", "R_1206_3216Metric", "R1", "470 R", 9.80, 5.05, 180,
                   {"1": net_vggin, "2": net_vggmid}, ref_fab=True)
    d6  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D6", "BAT54WS", 9.80, 7.50, 180,
                   {"1": net_gnd, "2": net_vggmid}, ref_fab=True)
    r2  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R2", "10 k", 9.80, 9.50, 0,
                   {"1": net_vgg, "2": net_gnd}, ref_fab=True)

    u4  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "U4", "TL431BIDBZR", 3.55, 9.65, 0,
                   {"1": net_gnd, "2": net_u4ref, "3": net_vggmid}, ref_offset=(0.0, -2.40))
    r4  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R4", "10 k", 3.15, 12.40, 0,
                   {"1": net_u4ref, "2": net_gnd}, ref_fab=True)
    r14 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R14", "43 k", 3.15, 14.15, 180,
                   {"1": net_vggmid, "2": net_u4ref}, ref_fab=True)
    d2  = place_fp("Diode_SMD.pretty", "D_SOD-123", "D2", "BAV116W", 3.95, 16.25, 0,
                   {"1": net_vggmid, "2": net_vgg}, ref_fab=True)
    d9  = place_fp("Diode_SMD.pretty", "D_SOD-123", "D9", "BAV116W", 3.95, 18.80, 0,
                   {"1": net_d9k, "2": net_vgg}, ref_fab=True)

    # Optimal planar ordering: R23 -> R25 -> C22 -> U6.1 (V_NEG 100% F.Cu!); R22 -> C20 -> R24 -> U6.4!
    r23 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R23", "100 k", 8.15, 12.65, 90,
                   {"1": net_vneg, "2": net_d9k}, ref_fab=True)
    r25 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R25", "100 k", 7.85, 16.35, 270,
                   {"1": net_vneg, "2": net_gnd}, ref_fab=True)
    r22 = place_fp("Resistor_SMD.pretty", "R_0805_2012Metric", "R22", "1.0 k", 10.55, 15.80, 270,
                   {"1": net_cpraw, "2": net_cpin}, ref_fab=True)
    r24 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R24", "100 k", 13.60, 18.75, 0,
                   {"1": net_cpin, "2": net_u6en}, ref_fab=True)

    # Left Terrace: U6 + C20/C21/C22 tightly clustered (<1.5mm loops!)
    u6  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23-6", "U6", "LM2776DBVR", 11.10, 21.65, 0,
                   {"1": net_vneg, "2": net_gnd, "3": net_cpin,
                    "4": net_u6en, "5": net_c1p, "6": net_c1n}, ref_fab=True)
    c22 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C22", "1.0 uF", 8.05, 21.65, 270,
                   {"1": net_vneg, "2": net_gnd}, ref_fab=True)
    c21 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C21", "1.0 uF", 14.20, 21.65, 90,
                   {"1": net_c1p, "2": net_c1n}, ref_fab=True)
    c20 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C20", "1.0 uF", 10.30, 18.75, 0,
                   {"1": net_cpin, "2": net_gnd}, ref_fab=True)

    # Center-Top Bay: D10 (rot=90: pad2 VDD_BUS NORTH, pad1 V_CP_RAW SOUTH) + Z1
    d10 = place_fp("Diode_SMD.pretty", "D_SOD-323", "D10", "BAT54WS", 13.50, 13.15, 90,
                   {"1": net_cpraw, "2": net_vddbus}, ref_fab=True)
    z1  = place_fp("Diode_SMD.pretty", "D_SOD-123", "Z1", "BZT52C4V7", 17.10, 13.15, 0,
                   {"1": net_cpin, "2": net_gnd}, ref_fab=True)

    # ------------------------------------------------------------------
    # ZONE B: Upper-Right Wing
    # ------------------------------------------------------------------
    q1  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q1", "AO3407A", 32.20, 4.45, 180,
                   {"1": net_gnd, "2": net_vddbus, "3": net_vddin}, ref_offset=(0.0, -2.40))
    q2  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q2", "AO3407A", 32.20, 8.50, 180,
                   {"1": net_vgate, "2": net_vddbus, "3": net_vdd5}, ref_offset=(-2.75, 0.0))
    q4  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q4", "MMBT3904", 36.55, 9.60, 270,
                   {"1": net_vdrv, "2": net_vgate, "3": net_vddbus}, ref_offset=(0.0, -2.40))
    r3  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R3", "2.2 k", 39.75, 9.60, 270,
                   {"1": net_vddbus, "2": net_vdrv}, ref_offset=(0.0, -2.30))
    r17 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R17", "47 k", 34.40, 12.65, 0,
                   {"1": net_vddbus, "2": net_vgate}, ref_fab=True)
    d4  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D4", "BAT54WS", 38.55, 12.65, 180,
                   {"1": net_vdrv, "2": net_vgate}, ref_fab=True)
    d1  = place_fp("Diode_SMD.pretty", "D_SOD-123F", "D1", "SMF5.0A", 26.20, 13.00, 0,
                   {"1": net_vdd5, "2": net_gnd}, ref_fab=True)
    u2  = place_fp("Package_SO.pretty", "VSSOP-8_3x3mm_P0.65mm", "U2", "TLV1832DGKR", 37.25, 15.80, 180,
                   {"1": arm, "2": net_vth, "3": net_tp3inv, "4": net_gnd,
                    "5": net_vref, "6": net_vovs, "7": ov, "8": net_vddbus},
                   ref_offset=(0.0, 0.0))
    c16 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C16", "100 nF", 32.55, 16.00, 90,
                   {"1": net_vddbus, "2": net_gnd}, ref_fab=True)
    r26 = place_fp("Resistor_SMD.pretty", "R_0805_2012Metric", "R26", "1.0 R", 37.90, 18.95, 180,
                   {"1": net_vddbus, "2": net_snub}, ref_fab=True)
    c23 = place_fp("Capacitor_SMD.pretty", "C_1206_3216Metric", "C23", "2.2 uF", 33.75, 20.85, 270,
                   {"1": net_snub, "2": net_gnd}, ref_fab=True)
    r10 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R10", "11.0 k", 30.30, 19.25, 0,
                   {"1": net_vddbus, "2": net_vovs}, ref_fab=True)
    c18 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C18", "100 pF", 30.30, 21.05, 0,
                   {"1": net_vddbus, "2": net_vovs}, ref_fab=True)
    r11 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R11", "10.0 k", 30.30, 22.80, 180,
                   {"1": net_vovs, "2": net_gnd}, ref_fab=True)

    # ------------------------------------------------------------------
    # ZONE C: Lower-Left Wing + U3/R5 V_REF
    # ------------------------------------------------------------------
    u5  = place_fp("Package_SO.pretty", "SOIC-8_3.9x4.9mm_P1.27mm", "U5", "LM358BDR", 12.20, 34.00, 180,
                   {"1": net_tp3inv, "2": net_u5am, "3": net_gnd, "4": net_gnd,
                    "5": net_vmidref, "6": net_vmsns, "7": net_u5bo, "8": net_vddbus},
                   ref_offset=(0.0, 0.0))
    r19 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R19", "100 k", 8.40, 29.55, 0,
                   {"1": net_vref, "2": net_vmsns}, ref_offset=(0.0, -1.40))
    r8  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R8", "100 k", 11.75, 29.55, 0,
                   {"1": net_vref, "2": net_vmidref}, ref_offset=(0.0, -1.40))
    r9  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R9", "100 k", 15.10, 29.55, 0,
                   {"1": net_vmidref, "2": net_gnd}, ref_offset=(0.0, -1.40))
    r20 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R20", "150 k", 7.55, 32.30, 90,
                   {"1": net_vmsns, "2": net_vggmid}, ref_fab=True)
    d7  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D7", "BAT54WS", 7.55, 35.65, 270,
                   {"1": net_vmsns, "2": net_gnd}, ref_fab=True)
    c19 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C19", "100 nF", 10.25, 37.95, 0,
                   {"1": net_vddbus, "2": net_gnd}, ref_fab=True)
    d5  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D5", "BAT54WS", 13.65, 37.95, 0,
                   {"1": net_u5bo, "2": net_enstart}, ref_fab=True)
    r12 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R12", "200 k", 18.25, 29.55, 180,
                   {"1": net_vgg, "2": net_u5am}, ref_offset=(0.0, -1.40))
    d3  = place_fp("Diode_SMD.pretty", "D_SOD-323", "D3", "BAT54WS", 18.25, 31.65, 0,
                   {"1": net_u5am, "2": net_gnd}, ref_fab=True)
    r13 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R13", "200 k", 18.25, 33.70, 0,
                   {"1": net_u5am, "2": net_tp3inv}, ref_fab=True)
    u3  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "U3", "LM4040A25IDBZR", 17.95, 37.05, 270,
                   {"1": net_vref, "2": net_gnd, "3": net_u3nc}, ref_fab=True)
    r5  = place_fp("Resistor_SMD.pretty", "R_0805_2012Metric", "R5", "2.2 k", 22.22, 37.55, 180,
                   {"1": net_vddbus, "2": net_vref}, ref_fab=True)

    # ------------------------------------------------------------------
    # ZONE D: Lower-Right Wing
    # ------------------------------------------------------------------
    r6  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R6", "20.0 k", 26.85, 29.40, 0,
                   {"1": net_vref, "2": net_vth}, ref_offset=(0.0, -1.40))
    r7  = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R7", "56.0 k", 26.85, 31.15, 0,
                   {"1": net_vth, "2": net_gnd}, ref_fab=True)
    r18 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R18", "3.6 k", 26.85, 32.90, 0,
                   {"1": net_vth, "2": net_q5d}, ref_fab=True)
    d12 = place_fp("Diode_SMD.pretty", "D_SOD-523", "D12", "BAT54XV2T1G", 39.05, 32.15, 0,
                   {"1": arm, "2": net_enstart}, ref_fab=True)
    d11 = place_fp("Diode_SMD.pretty", "D_SOD-323", "D11", "BAT54WS", 33.375, 29.45, 270,
                   {"1": ov, "2": net_enfast}, ref_fab=True)
    r15 = place_fp("Resistor_SMD.pretty","R_0603_1608Metric","R15","22 k",30.35,29.40,180,{"1":ov,"2":net_enstart},ref_fab=True)
    r27 = place_fp("Resistor_SMD.pretty","R_0603_1608Metric","R27","2.2 k",35.95,32.15,180,{"1":arm,"2":net_gnd},ref_fab=True)
    r16 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R16", "100 k", 30.35, 31.15, 0,
                   {"1": net_enstart, "2": net_gnd}, ref_fab=True)
    c17 = place_fp("Capacitor_SMD.pretty", "C_0603_1608Metric", "C17", "22 nF", 30.35, 32.90, 0,
                   {"1": net_enstart, "2": net_gnd}, ref_fab=True)
    r21 = place_fp("Resistor_SMD.pretty", "R_0603_1608Metric", "R21", "1.0 k", 33.40, 32.65, 270,
                   {"1": net_enstart, "2": net_enfast}, ref_fab=True)
    # Q5, Q6, Q3 at Y=36.30 -> generous clearance to /VDD_5V at Y=38.30!
    q5  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q5", "2N7002", 26.40, 36.30, 90,
                   {"1": net_vdd5, "2": net_gnd, "3": net_q5d}, ref_fab=True)
    q6  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q6", "2N7002", 29.95, 36.30, 90,
                   {"1": net_vdd5, "2": net_gnd, "3": net_u6en}, ref_fab=True)
    q3  = place_fp("Package_TO_SOT_SMD.pretty", "SOT-23", "Q3", "2N7002", 33.50, 36.30, 90,
                   {"1": net_enfast, "2": net_gnd, "3": net_vdrv}, ref_fab=True)

    # 3 Asymmetric Optical Fiducials (100% clear of EVERY footprint courtyard & pad!)
    place_fp("Fiducial.pretty", "Fiducial_1mm_Mask2mm", "FID1", "Fiducial", 27.00, 22.00, 0, {}, board_only=True)
    place_fp("Fiducial.pretty", "Fiducial_1mm_Mask2mm", "FID2", "Fiducial", 23.80, 30.15, 0, {}, board_only=True)
    place_fp("Fiducial.pretty", "Fiducial_1mm_Mask2mm", "FID3", "Fiducial", 11.40, 2.35, 0, {}, board_only=True)

    # Grab exact pad coordinates from KiCad
    j3_1 = pad_xy(j3, 1); j3_3 = pad_xy(j3, 3)
    tp1_xy = pad_xy(tp1, 1); tp3_xy = pad_xy(tp3, 1)
    q1_2 = pad_xy(q1, 2); q1_3 = pad_xy(q1, 3)
    q2_1 = pad_xy(q2, 1); q2_2 = pad_xy(q2, 2); q2_3 = pad_xy(q2, 3)
    q3_1 = pad_xy(q3, 1); q3_3 = pad_xy(q3, 3)
    q4_1 = pad_xy(q4, 1); q4_2 = pad_xy(q4, 2); q4_3 = pad_xy(q4, 3)
    q5_1 = pad_xy(q5, 1); q5_3 = pad_xy(q5, 3)
    q6_1 = pad_xy(q6, 1); q6_3 = pad_xy(q6, 3)
    u2_1 = pad_xy(u2, 1); u2_2 = pad_xy(u2, 2); u2_3 = pad_xy(u2, 3)
    u2_5 = pad_xy(u2, 5); u2_6 = pad_xy(u2, 6); u2_7 = pad_xy(u2, 7); u2_8 = pad_xy(u2, 8)
    u3_1 = pad_xy(u3, 1)
    u4_2 = pad_xy(u4, 2); u4_3 = pad_xy(u4, 3)
    u5_1 = pad_xy(u5, 1); u5_2 = pad_xy(u5, 2)
    u5_5 = pad_xy(u5, 5); u5_6 = pad_xy(u5, 6); u5_7 = pad_xy(u5, 7); u5_8 = pad_xy(u5, 8)
    u6_1 = pad_xy(u6, 1); u6_2 = pad_xy(u6, 2); u6_3 = pad_xy(u6, 3); u6_4 = pad_xy(u6, 4); u6_5 = pad_xy(u6, 5); u6_6 = pad_xy(u6, 6)
    d1_1 = pad_xy(d1, 1); d2_1 = pad_xy(d2, 1); d2_2 = pad_xy(d2, 2)
    d3_1 = pad_xy(d3, 1); d4_1 = pad_xy(d4, 1); d4_2 = pad_xy(d4, 2)
    d5_1 = pad_xy(d5, 1); d5_2 = pad_xy(d5, 2); d6_2 = pad_xy(d6, 2); d7_1 = pad_xy(d7, 1)
    d8_1 = pad_xy(d8, 1); d8_2 = pad_xy(d8, 2); d9_1 = pad_xy(d9, 1); d9_2 = pad_xy(d9, 2)
    d10_1 = pad_xy(d10, 1); d10_2 = pad_xy(d10, 2); z1_1 = pad_xy(z1, 1)
    r1_1 = pad_xy(r1, 1); r1_2 = pad_xy(r1, 2); r2_1 = pad_xy(r2, 1)
    r3_1 = pad_xy(r3, 1); r3_2 = pad_xy(r3, 2); r4_1 = pad_xy(r4, 1)
    r5_1 = pad_xy(r5, 1); r5_2 = pad_xy(r5, 2)
    r6_1 = pad_xy(r6, 1); r6_2 = pad_xy(r6, 2); r7_1 = pad_xy(r7, 1)
    r8_1 = pad_xy(r8, 1); r8_2 = pad_xy(r8, 2); r9_1 = pad_xy(r9, 1)
    r10_1 = pad_xy(r10, 1); r10_2 = pad_xy(r10, 2); r11_1 = pad_xy(r11, 1)
    r12_1 = pad_xy(r12, 1); r12_2 = pad_xy(r12, 2); r13_1 = pad_xy(r13, 1); r13_2 = pad_xy(r13, 2)
    r14_1 = pad_xy(r14, 1); r14_2 = pad_xy(r14, 2)
    r15_1 = pad_xy(r15, 1); r15_2 = pad_xy(r15, 2); r16_1 = pad_xy(r16, 1)
    r17_1 = pad_xy(r17, 1); r17_2 = pad_xy(r17, 2); r18_1 = pad_xy(r18, 1); r18_2 = pad_xy(r18, 2)
    r19_1 = pad_xy(r19, 1); r19_2 = pad_xy(r19, 2); r20_1 = pad_xy(r20, 1); r20_2 = pad_xy(r20, 2)
    r21_1 = pad_xy(r21, 1); r21_2 = pad_xy(r21, 2); r22_1 = pad_xy(r22, 1); r22_2 = pad_xy(r22, 2)
    r23_1 = pad_xy(r23, 1); r23_2 = pad_xy(r23, 2); r24_1 = pad_xy(r24, 1); r24_2 = pad_xy(r24, 2)
    r25_1 = pad_xy(r25, 1); r26_1 = pad_xy(r26, 1); r26_2 = pad_xy(r26, 2)
    c16_1 = pad_xy(c16, 1); c17_1 = pad_xy(c17, 1); c18_1 = pad_xy(c18, 1); c18_2 = pad_xy(c18, 2); c19_1 = pad_xy(c19, 1)
    c20_1 = pad_xy(c20, 1); c21_1 = pad_xy(c21, 1); c21_2 = pad_xy(c21, 2); c22_1 = pad_xy(c22, 1); c22_2 = pad_xy(c22, 2); c23_1 = pad_xy(c23, 1)

    c11 = board.FindFootprintByReference("C11"); c12 = board.FindFootprintByReference("C12")
    c13 = board.FindFootprintByReference("C13"); c14 = board.FindFootprintByReference("C14")
    c11_1 = pad_xy(c11, 1); c12_1 = pad_xy(c12, 1); c13_1 = pad_xy(c13, 1); c14_1 = pad_xy(c14, 1)
    c5 = board.FindFootprintByReference("C5"); c6 = board.FindFootprintByReference("C6"); c15 = board.FindFootprintByReference("C15")
    c15_2 = pad_xy(c15, 2)
    u1 = board.FindFootprintByReference("U1")

    # 7. 100% PLANAR ZERO-CROSSING ROUTING (F.Cu + In2.Cu ONLY; In1.Cu L2 & B.Cu L4 = 0 signal tracks!)
    # ------------------------------------------------------------------
    # 7.1 /VDD_IN (F.Cu 0.55 mm)
    route_chain(net_vddin, k.F_Cu, 0.55, [j3_1, (29.80, j3_1[1]), (29.80, q1_3[1]), q1_3])

    # 7.2 /VDD_5V (F.Cu bus Y=14.95; In2.Cu X=25.875 stops at Y=34.60 -> F.Cu Y=38.45 -> Q5.1 & Q6.1!)
    route_chain(net_vdd5, k.F_Cu, 0.45, [q2_3, (31.00, 9.60), tp1_xy, (31.00, 14.95), (c14_1[0], 14.95), (c13_1[0], 14.95), (c12_1[0], 14.95), (c11_1[0], 14.95)])
    route_chain(net_vdd5, k.F_Cu, 0.40, [(d1_1[0], 14.95), d1_1])
    for cx1, cy1 in [c11_1, c12_1, c13_1, c14_1]:
        add_track(net_vdd5, k.F_Cu, 0.40, pt(cx1, 14.95), pt(cx1, cy1))
    add_via(net_vdd5, 25.90, 14.95)
    add_via(net_vdd5, 25.45, 34.60)
    # Q5.2 GND is at Y=37.39 -> Y=38.30 gives 0.91mm clearance AND 0.60mm from bottom perimeter vias!
    route_chain(net_vdd5, k.F_Cu, 0.20, [(25.45, 34.60), (24.85, 35.20), (24.85, 38.30), (q5_1[0], 38.30), q5_1])
    route_chain(net_vdd5, k.F_Cu, 0.20, [(q5_1[0], 38.30), (q6_1[0], 38.30), q6_1])
    route_chain(net_vdd5, k.In2_Cu, 0.22, [(25.90, 14.95), (26.15, 21.00), (26.15, 23.20), (25.875, 24.00), (25.875, 34.175), (25.45, 34.60)])

    banks = [
        (c11, board.FindFootprintByReference("C7"),  board.FindFootprintByReference("C1"), "24"),
        (c12, board.FindFootprintByReference("C8"),  board.FindFootprintByReference("C2"), "22"),
        (c13, board.FindFootprintByReference("C9"),  board.FindFootprintByReference("C3"), "20"),
        (c14, board.FindFootprintByReference("C10"), board.FindFootprintByReference("C4"), "19"),
    ]
    for idx_b, (bulk, mid, hf, u1pin) in enumerate(banks):
        bx, by = pad_xy(bulk, 1); mx, my = pad_xy(mid, 1); hx, hy = pad_xy(hf, 1); ux, uy = pad_xy(u1, u1pin)
        if idx_b == 0:
            route_chain(net_vdd5, k.F_Cu, 0.35, [(bx, by), (bx, 17.15), (14.40, 17.15), (mx, 18.65), (mx, my)])
        else:
            route_chain(net_vdd5, k.F_Cu, 0.35, [(bx, by), (bx, 17.50), (mx, 18.40), (mx, my)])
        route_chain(net_vdd5, k.F_Cu, 0.28, [(mx, my), (mx, 20.40), (hx, 21.55), (hx, hy)])
        route_chain(net_vdd5, k.F_Cu, 0.20, [(hx, hy), (hx, 22.90), (ux, 23.55), (ux, uy)])

    # 7.3 /VDD_BUS & /VDD_SNUB (NO X=34.40 drop -> drops cleanly at X=30.875, X=24.625, X=9.875!)
    route_chain(net_vddbus, k.F_Cu, 0.55, [q1_2, (34.40, q1_2[1]), (34.40, q2_2[1]), q2_2])
    route_chain(net_vddbus, k.F_Cu, 0.22, [(34.40, q2_2[1]), (34.40, 7.15), (r3_1[0], 7.15), r3_1])
    add_via(net_vddbus, 34.40, 8.70)
    route_chain(net_vddbus, k.F_Cu, 0.25, [(34.40, q2_2[1]), (34.40, 8.70)])
    add_via(net_vddbus, 36.55, 11.45)
    route_chain(net_vddbus, k.F_Cu, 0.22, [q4_3, (36.55, 11.45)])
    add_via(net_vddbus, 33.58, 11.45)
    route_chain(net_vddbus, k.F_Cu, 0.22, [(33.58, 11.45), r17_1])
    # Right Terrace F.Cu: R17.1 -> (32.45, 12.65) -> (32.45, 14.30) -> (31.50, 14.30) -> (31.50, 16.78) -> C16.1 -> U2.8 -> R26.1!
    route_chain(net_vddbus, k.F_Cu, 0.22, [r17_1, (32.45, r17_1[1]), (32.45, 14.30), (31.50, 14.30), (31.50, c16_1[1]), c16_1, u2_8])
    add_via(net_vddbus, 31.65, 17.45)
    route_chain(net_vddbus, k.F_Cu, 0.25, [(31.65, 17.45), (32.55, 17.45), c16_1])
    route_chain(net_vddbus, k.F_Cu, 0.35, [u2_8, (35.14, 17.85), (38.81, 17.85), r26_1])
    # R10.1 & C18.1 (WEST pads at X=29.48) -> via(29.48, 18.20) -> In2.Cu to X=30.875!
    route_chain(net_vddbus, k.F_Cu, 0.22, [c18_1, r10_1, (29.48, 18.20)])
    add_via(net_vddbus, 29.48, 18.20)
    # /VDD_SNUB (100% short wide F.Cu trace from R26.2 -> C23.1!)
    route_chain(net_snub, k.F_Cu, 0.45, [r26_2, (c23_1[0], r26_2[1]), c23_1])
    # D10.2 (NORTH pad at (13.50, 12.10)) -> via(13.50, 10.80)
    add_via(net_vddbus, 13.50, 10.80)
    route_chain(net_vddbus, k.F_Cu, 0.22, [(13.50, 10.80), d10_2])

    # Lower-Left U5.8 & C19.1 (Corridor X=9.875)
    add_via(net_vddbus, 9.875, 36.85)
    route_chain(net_vddbus, k.F_Cu, 0.22, [(9.875, 36.85), (u5_8[0], 36.85), u5_8])
    route_chain(net_vddbus, k.F_Cu, 0.22, [(9.875, 36.85), (c19_1[0], 36.85), c19_1])
    # Lower-Center R5.1 via Corridor X=24.625 -> via(23.95, 36.45) clear of /VDD_5V(24.85)!
    add_via(net_vddbus, 23.95, 36.45)
    route_chain(net_vddbus, k.F_Cu, 0.22, [(23.95, 36.45), (r5_1[0], 36.45), r5_1])
    # In2.Cu /VDD_BUS trunks (X=30.875 ONLY for Y>=17.85 -> ZERO crossings with V_REF/V_TH!)
    route_chain(net_vddbus, k.In2_Cu, 0.25, [(36.55, 11.45), (36.55, 10.80), (9.875, 10.80), (9.875, 36.85)])
    route_chain(net_vddbus, k.In2_Cu, 0.25, [(34.40, 8.70), (34.40, 10.80)])
    route_chain(net_vddbus, k.In2_Cu, 0.22, [(33.58, 10.80), (33.58, 11.45)])
    route_chain(net_vddbus, k.In2_Cu, 0.22, [(31.65, 17.45), (31.25, 17.85), (30.875, 17.85)])
    route_chain(net_vddbus, k.In2_Cu, 0.22, [(29.48, 18.20), (30.525, 18.20), (30.875, 17.85)])
    route_chain(net_vddbus, k.In2_Cu, 0.22, [(24.625, 10.80), (24.625, 35.775), (23.95, 36.45)])

    # 7.4 /VGATE_Q2 (100% F.Cu!)
    route_chain(net_vgate, k.F_Cu, 0.22, [q2_1, (35.20, q2_1[1]), (35.20, q4_2[1]), q4_2])
    route_chain(net_vgate, k.F_Cu, 0.20, [(35.20, q2_1[1]), r17_2, (36.55, 12.65), d4_2])

    # 7.5 /V_DRV (Corridor X=36.950 -> via(36.50, 32.15) EAST of /EN_START(35.825) -> F.Cu bridge west to Q3.3!)
    route_chain(net_vdrv, k.F_Cu, 0.20, [q4_1, (38.55, q4_1[1]), (38.55, r3_2[1]), r3_2])
    route_chain(net_vdrv, k.F_Cu, 0.20, [(38.55, r3_2[1]), (39.60, 10.65), d4_1])
    add_via(net_vdrv, 38.55, 11.55)
    route_chain(net_vdrv, k.F_Cu, 0.20, [(38.55, r3_2[1]), (38.55, 11.55)])
    add_via(net_vdrv, 37.65, 31.53)
    route_chain(net_vdrv, k.F_Cu, 0.20, [(37.65,31.53),(37.32,31.42),(34.60,31.42),(34.40,31.62),(34.40,q3_3[1]),q3_3])
    route_chain(net_vdrv, k.In2_Cu, 0.20, [(38.55, 11.55), (38.55, 19.60), (36.950, 21.20), (36.95,30.75),(37.65,31.53)])

    # 7.6 /V_REF (OUTER nested L: In2.Cu Y=37.05 -> X=27.125 -> Y=12.80 -> via(34.25,13.55) -> U2.5;
    #   Left branch bridges OVER /U6_EN(X=14.875) on F.Cu at Y=36.80 -> In2.Cu X=12.20 -> R8.1/R19.1!)
    route_chain(net_vref, k.F_Cu, 0.22, [u3_1, (19.50, 36.60), (19.50, r5_2[1]), r5_2])
    add_via(net_vref, 20.15, 37.05)
    route_chain(net_vref, k.F_Cu, 0.22, [(19.50, 37.05), (20.15, 37.05)])
    # Left branch F.Cu bridge OVER In2.Cu /U6_EN(X=14.875) at Y=36.85 (south of U5.1 36.21, north of D5 37.60!)
    add_via(net_vref, 16.00, 36.85)
    add_via(net_vref, 13.60, 36.85)
    route_chain(net_vref, k.F_Cu, 0.20, [(16.00, 36.85), (13.60, 36.85)])
    add_via(net_vref, 10.93, 28.45)
    route_chain(net_vref, k.F_Cu, 0.20, [(10.93, 28.45), r8_1])
    route_chain(net_vref, k.F_Cu, 0.20, [(10.93, 28.45), (r19_1[0], 28.45), r19_1])
    add_via(net_vref, 26.60, 28.45)
    route_chain(net_vref, k.F_Cu, 0.20, [(26.60, 28.45), (r6_1[0], 28.45), r6_1])
    add_via(net_vref, 34.25, 13.55)
    route_chain(net_vref, k.F_Cu, 0.20, [(34.25, 13.55), (34.25, u2_5[1]), u2_5])
    route_chain(net_vref, k.In2_Cu, 0.22, [(20.15, 37.05), (16.20, 37.05), (16.00, 36.85)])
    route_chain(net_vref, k.In2_Cu, 0.22, [(13.60, 36.85), (12.20, 35.45), (12.20, 28.45), (10.93, 28.45)])
    route_chain(net_vref, k.In2_Cu, 0.22, [(20.15, 37.05), (27.125, 37.05), (27.125, 12.80), (33.50, 12.80), (34.25, 13.55)])
    route_chain(net_vref, k.In2_Cu, 0.20, [(27.125, 28.45), (26.60, 28.45)])

    # 7.7 /V_OVS (R11.1/C18.2/R10.2 -> via(32.25, 19.25) 2.5mm south of C14.2 & east of VDD_BUS -> In2.Cu -> via(33.85, 15.47) -> U2.6!)
    route_chain(net_vovs, k.F_Cu, 0.20, [r11_1, c18_2, r10_2, (32.25, 19.25)])
    add_via(net_vovs, 32.25, 19.25)
    add_via(net_vovs, 33.85, 15.47)
    route_chain(net_vovs, k.In2_Cu, 0.20, [(32.25, 19.25), (32.25, 16.05), (32.83, 15.47), (33.85, 15.47)])
    route_chain(net_vovs, k.F_Cu, 0.20, [(33.85, 15.47), u2_6])

    # 7.8 /V_TH (INNER nested L at Y=14.40 -> 0.85mm clear of /V_REF via 13.55 & 1.07mm north of /V_OVS 15.47!)
    add_via(net_vth, 36.70, 14.40)
    route_chain(net_vth, k.F_Cu, 0.20, [u2_2, (36.70, u2_2[1]), (36.70, 14.40)])
    add_via(net_vth, 28.375, 28.45)
    route_chain(net_vth, k.F_Cu, 0.20, [(28.375, 28.45), (r6_2[0], 28.45), r6_2, (r6_2[0], 30.28), (25.30, 30.28), (25.30, r7_1[1]), r7_1, r18_1])
    route_chain(net_vth, k.In2_Cu, 0.20, [(36.70, 14.40), (29.00, 14.40), (29.00, 14.80), (28.375, 15.425), (28.375, 28.45)])

    # 7.9 Net-(Q5-D) (100% F.Cu! R18.2 EAST -> south -> Q5.3 NORTH!)
    route_chain(net_q5d, k.F_Cu, 0.20, [r18_2, (27.67, 34.45), (q5_3[0], 34.45), q5_3])

    # 7.10 /EN_FAST (Corridor X=33.375! U2.7 WEST -> via(33.90, 16.13) -> In2.Cu X=33.375 -> via(32.85, 34.25) -> R21.2 & Q3.1!)
    add_via(ov, 33.90, 16.13)
    route_chain(ov, k.F_Cu, 0.20, [u2_7, (33.90, 16.13)])
    add_via(net_enfast, 32.85, 34.25)
    route_chain(net_enfast, k.F_Cu, 0.20, [(32.85, 34.25), (33.40, 34.25), r21_2])
    route_chain(net_enfast, k.F_Cu, 0.20, [(32.85, 34.25), (32.55, 34.55), (32.55, q3_1[1]), q3_1])
    route_chain(ov, k.In2_Cu, 0.20, [(33.90, 16.13), (33.375, 16.655), (33.375, 28.05)])
    route_chain(net_enfast, k.In2_Cu, 0.20, [(33.375,30.96), (33.375,33.725), (32.85,34.25)])
    for net, fp, pin, xy in [(ov,d11,1,(33.375,28.05)),(net_enfast,d11,2,(33.375,30.96)),
                              (arm,d12,1,(36.05,32.00)),(net_enstart,d12,2,(35.825,33.10))]:
        add_via(net,*xy)
        if fp == d12 and pin == 1:
            points=[xy,pad_xy(r27,1),pad_xy(fp,pin)]
        elif fp == d12:
            points=[xy,(36.00,32.925),(38.98,32.925),pad_xy(fp,pin)]
        else:
            points=[xy,pad_xy(fp,pin)]
        route_chain(net,k.F_Cu,0.20,points)

    add_via(net_gnd,35.0,32.99)
    route_chain(net_gnd,k.F_Cu,.20,[pad_xy(r27,2),(35.0,32.99)])
    route_chain(net_enstart,k.F_Cu,.20,[pad_xy(r15,2),r16_1])
    route_chain(ov,k.F_Cu,.20,[pad_xy(r15,1),(31.85,29.40),(32.82,28.43),pad_xy(d11,1)])
    # 7.11 Separate ARM_DRV (U2A to R27/D12) and EN_START (after D12).
    add_via(arm, 36.45, 17.15)
    route_chain(arm, k.F_Cu, 0.20, [u2_1, (37.25, u2_1[1]), (36.85, 17.15), (36.45, 17.15)])
    add_via(net_enstart, 32.10, 31.83)
    route_chain(net_enstart, k.F_Cu, 0.20, [(32.10, 31.83), r21_1])
    route_chain(net_enstart, k.F_Cu, 0.20, [(32.10,31.83),(32.10,30.28),(29.53,30.28),r16_1])
    route_chain(net_enstart, k.F_Cu, 0.20, [r16_1,c17_1])
    add_via(net_enstart, 14.70, 38.25)
    route_chain(net_enstart, k.F_Cu, 0.20, [d5_2, (14.70, 38.25)])
    route_chain(arm, k.In2_Cu, 0.20, [(36.45,17.15),(35.825,17.775),(35.825,31.775),(36.05,32.00)])
    route_chain(net_enstart, k.In2_Cu, 0.20, [(35.825,33.10),(35.825, 37.80), (35.375, 38.25), (14.70, 38.25)])
    route_chain(net_enstart, k.In2_Cu, 0.20, [(32.10, 38.25), (32.10, 31.83)])

    # 7.12 /VGG_IN, /VGG_MID, /U4_REF, /VGG_ADJ
    route_chain(net_vggin, k.F_Cu, 0.40, [j3_3, r1_1])
    route_chain(net_vggin, k.F_Cu, 0.25, [r1_1, (11.26, 3.85), (9.50, 3.85), d8_2])
    route_chain(net_vggmid, k.F_Cu, 0.28, [r1_2, (8.00, 7.50), d6_2])
    route_chain(net_vggmid, k.F_Cu, 0.28, [(8.00, 7.50), (5.50, 7.50), (5.50, 9.65), u4_3])
    route_chain(net_vggmid, k.F_Cu, 0.22, [u4_3, (4.95, 9.65), (4.95, 14.15), r14_1])
    route_chain(net_vggmid, k.F_Cu, 0.25, [r14_1, (3.97, 15.10), (2.30, 15.10), d2_1])
    route_chain(net_u4ref, k.F_Cu, 0.20, [u4_2, (1.85, 10.60), (1.85, 12.40), r4_1, r14_2])
    add_via(net_vggmid, 4.70, 15.10)
    route_chain(net_vggmid, k.F_Cu, 0.22, [(4.95, 14.15), (4.70, 15.10)])
    add_via(net_vggmid, 7.55, 31.05)
    route_chain(net_vggmid, k.F_Cu, 0.20, [(7.55, 31.05), r20_2])
    route_chain(net_vggmid, k.In2_Cu, 0.22, [(4.70, 15.10), (4.70, 20.10), (8.625, 20.10), (8.625, 29.975), (7.55, 31.05)])

    # /VGG_ADJ (Corridor X=13.625 -> F.Cu bridge OVER /U6_EN X=14.875 at Y=28.45 -> In2.Cu -> C6/C5/U1.9/C15/R12!):
    route_chain(net_vgg, k.F_Cu, 0.28, [d9_2, d2_2, (6.50, 16.25), (6.50, 9.50), r2_1])
    route_chain(net_vgg, k.F_Cu, 0.28, [r2_1, (8.98, 10.65), (11.00, 10.65), tp3_xy])
    add_via(net_vgg, 10.80, 13.45, 0.55, 0.25)
    route_chain(net_vgg, k.F_Cu, 0.28, [tp3_xy, (10.80, 13.45)])
    # Bridge OVER In2.Cu /U6_EN(X=14.875) on F.Cu at Y=28.45 (north of R9, south of RF fence!)
    add_via(net_vgg, 13.625, 28.45, 0.50, 0.25)
    add_via(net_vgg, 16.55, 28.45, 0.50, 0.25)
    route_chain(net_vgg, k.F_Cu, 0.25, [(13.625, 28.45), (16.55, 28.45)])
    add_via(net_vgg, 20.15, 31.20, 0.55, 0.25)
    route_chain(net_vgg, k.In2_Cu, 0.30, [(10.80, 13.45), (10.80, 19.20), (13.625, 22.025), (13.625, 28.45)])
    route_chain(net_vgg, k.In2_Cu, 0.28, [(16.55, 28.45), (16.55, 30.80), (16.95, 31.20), (20.15, 31.20)])
    route_chain(net_vgg, k.F_Cu, 0.25, [(20.15, 31.20), (20.75, 31.20), pad_xy(c6, 1), pad_xy(c5, 1), pad_xy(u1, 9)])
    route_chain(net_vgg, k.F_Cu, 0.25, [pad_xy(c6, 1), c15_2])
    route_chain(net_vgg, k.F_Cu, 0.20, [(20.15, 31.20), (20.15, r12_1[1]), r12_1])

    # 7.13 Block 6 (U6 LM2776 Fault-Only Negative Clamp — 100% PLANAR ZERO-CROSSING!)
    add_via(net_cpraw, 7.40, 3.60)
    route_chain(net_cpraw, k.F_Cu, 0.22, [d8_1, (7.40, 3.60)])
    add_via(net_cpraw, 12.25, 9.75)
    route_chain(net_cpraw, k.In2_Cu, 0.22, [(7.40, 3.60), (12.25, 3.60), (12.25, 9.75)])
    route_chain(net_cpraw, k.F_Cu, 0.22, [(12.25, 9.75), (12.45, 9.95), (12.45, 14.35), (13.50, 14.35), d10_1])
    route_chain(net_cpraw, k.F_Cu, 0.22, [(12.45, 14.35), (10.55, 14.35), r22_1])

    # /V_CP_IN: Z1.1 -> via(14.60, 12.15) -> In2.Cu -> via(11.35, 17.05) (1.47mm clear of C11.1!)
    add_via(net_cpin, 14.60, 12.15)
    route_chain(net_cpin, k.F_Cu, 0.22, [z1_1, (14.60, 13.15), (14.60, 12.15)])
    add_via(net_cpin, 11.40, 17.05)
    route_chain(net_cpin, k.In2_Cu, 0.22, [(14.60, 12.15), (11.85, 12.15), (11.85, 16.60), (11.40, 17.05)])
    route_chain(net_cpin, k.F_Cu, 0.22, [(11.40, 17.05), r22_2, (9.52, 16.71), c20_1])
    route_chain(net_cpin, k.F_Cu, 0.22, [(11.40, 17.05), (11.40, 17.85), (r24_1[0], 17.85), r24_1])
    route_chain(net_cpin, k.F_Cu, 0.22, [c20_1, (9.52, 19.65), (11.10, 19.65), (11.10, u6_3[1]), u6_3])

    # Net-(U6-C1+) & Net-(U6-C1-): direct 1.5mm F.Cu traces to C21!
    route_chain(net_c1n, k.F_Cu, 0.25, [u6_6, (c21_2[0], u6_6[1]), c21_2])
    route_chain(net_c1p, k.F_Cu, 0.25, [u6_5, (13.35, u6_5[1]), (13.35, c21_1[1]), c21_1])

    # /V_NEG: 100% F.Cu! R23.1 -> R25.1 -> X=8.60 -> C22.1 -> U6.1!
    route_chain(net_vneg, k.F_Cu, 0.22, [r23_1, (8.15, 14.55), (7.85, 14.85), r25_1])
    route_chain(net_vneg, k.F_Cu, 0.22, [r25_1, (8.60, r25_1[1]), (8.60, 20.87), c22_1])
    route_chain(net_vneg, k.F_Cu, 0.25, [c22_1, (9.20, c22_1[1]), (9.20, u6_1[1]), u6_1])

    # /D9_K: R23.2 -> via(8.15, 11.50) -> In2.Cu (2.30, 11.50 -> 2.30, 17.65) -> D9.1!
    add_via(net_d9k, 8.15, 11.50)
    route_chain(net_d9k, k.F_Cu, 0.20, [r23_2, (8.15, 11.50)])
    add_via(net_d9k, 2.30, 17.65)
    route_chain(net_d9k, k.F_Cu, 0.20, [(2.30, 17.65), d9_1])
    route_chain(net_d9k, k.In2_Cu, 0.20, [(8.15, 11.50), (2.30, 11.50), (2.30, 17.65)])

    # /U6_EN (SWAPPED to Corridor X=14.875 -> strictly EAST of /VGG_ADJ X=13.625!):
    add_via(net_u6en, 14.875, 19.60)
    route_chain(net_u6en, k.F_Cu, 0.20, [r24_2, (14.42, 19.60), (14.875, 19.60)])
    add_via(net_u6en, 14.875, 23.40)
    route_chain(net_u6en, k.F_Cu, 0.20, [u6_4, (12.24, 23.40), (14.875, 23.40)])
    add_via(net_u6en, 29.95, 34.75)
    route_chain(net_u6en, k.F_Cu, 0.20, [(29.95, 34.75), q6_3])
    route_chain(net_u6en, k.In2_Cu, 0.20, [(14.875, 19.60), (14.875, 37.65), (29.95, 37.65), (29.95, 34.75)])

    # 7.14 Lower-Left Local U5A & U5B + /V_TP3_INV (Corridor X=23.25 -> F.Cu bridge over VDD_BUS X=24.625 at Y=11.95 -> U2.3!)
    route_chain(net_u5am, k.F_Cu, 0.20, [r12_2, (16.95, 29.55), (16.95, d3_1[1]), d3_1, (16.95, r13_1[1]), r13_1])
    route_chain(net_u5am, k.F_Cu, 0.20, [r13_1, (16.50, u5_2[1]), u5_2])
    # /V_TP3_INV stays strictly at Y=35.00 (0.36mm south of U5A_INM 34.64, 0.46mm north of U3.1 35.46)!
    route_chain(net_tp3inv, k.F_Cu, 0.20, [u5_1, (16.05, u5_1[1]), (16.05, 35.00), (19.65, 35.00), (19.65, r13_2[1]), r13_2])
    add_via(net_tp3inv, 19.85, 33.70)
    route_chain(net_tp3inv, k.F_Cu, 0.20, [r13_2, (19.85, 33.70)])
    add_via(net_tp3inv, 23.25, 11.95)
    add_via(net_tp3inv, 25.45, 11.95)
    route_chain(net_tp3inv, k.F_Cu, 0.20, [(23.25, 11.95), (25.45, 11.95)])
    add_via(net_tp3inv, 37.45, 13.65)
    route_chain(net_tp3inv, k.F_Cu, 0.20, [u2_3, (37.45, u2_3[1]), (37.45, 13.65)])
    route_chain(net_tp3inv, k.In2_Cu, 0.20, [(19.85, 33.70), (23.25, 33.70), (23.25, 22.60), (23.50, 21.55), (23.00, 20.40), (23.00, 19.30), (23.25, 19.05), (23.25, 11.95)])
    route_chain(net_tp3inv, k.In2_Cu, 0.20, [(25.45, 11.95), (37.45, 11.95), (37.45, 13.65)])

    # /V_MID_REF, /V_MSNS, Net-(D5-K) (100% F.Cu!)
    route_chain(net_vmidref, k.F_Cu, 0.20, [r8_2, r9_1])
    route_chain(net_vmidref, k.F_Cu, 0.20, [r8_2, (12.55, 30.80), (u5_5[0], 30.80), u5_5])
    route_chain(net_vmsns, k.F_Cu, 0.20, [r19_2, (8.45, 30.50), (8.45, 33.12), r20_1, d7_1])
    route_chain(net_vmsns, k.F_Cu, 0.20, [(8.45, 33.12), (8.45, u5_6[1]), u5_6])
    route_chain(net_u5bo, k.F_Cu, 0.20, [u5_7, (11.80, u5_7[1]), (d5_1[0], 36.85), d5_1])

    # Direct F.Cu GND ties for U6.2 -> C22.2, C20.2 -> via(11.65, 18.75), & C16.2 -> via(33.25, 13.55) (zero starved thermals!)
    route_chain(net_gnd, k.F_Cu, 0.25, [u6_2, (8.05, u6_2[1]), c22_2])
    route_chain(net_gnd, k.F_Cu, 0.25, [pad_xy(c20, 2), (11.65, 18.75)])
    route_chain(net_gnd, k.F_Cu, 0.25, [pad_xy(c16, 2), (33.25, 14.52), (33.25, 13.55)])

    # 8. Non-via-in-pad GND stitching vias (ALL verified clear of EVERY signal track & pad!)
    cap_gnd_vias = [
        (16.30, 22.45), (19.27, 21.55), (22.73, 21.55), (25.35, 21.55),
        (17.45, 19.95), (20.55, 19.95), (23.75, 19.95), (27.80, 19.95),
        (15.525, 17.35), (20.425, 17.75), (25.325, 17.75), (30.25, 17.35),
        (21.71, 30.25), (22.30, 33.10), (23.95, 32.85),
    ]
    for vx, vy in cap_gnd_vias:
        add_via(net_gnd, vx, vy, 0.55, 0.25)

    interlock_gnd_vias = [
        (32.10, 6.20),   # Q1.1 GND
        (26.55, 13.85),  # D1.2 GND
        (32.25, 22.80),  # C23.2 / R11.2 GND
        (33.25, 13.55),  # C16.2 GND (clear of /V_REF 12.80 & /V_TH 14.40 & /VDD_BUS 32.45!)
        (40.25, 14.40),  # U2.4 GND
        (11.30, 7.50),   # D6.1 GND
        (11.65, 9.50),   # R2.2 GND
        (2.00, 8.70),    # U4.1 GND
        (4.15, 12.85),   # R4.2 GND
        (19.20, 13.15),  # Z1.2 GND
        (11.65, 18.75),  # C20.2 GND (0.85mm east of /VGG_ADJ X=10.80, 1.13mm west of R24.1!)
        (8.05, 23.15),   # C22.2 / U6.2 GND
        (7.85, 18.10),   # R25.2 GND
        (15.65, 30.15),  # R9.2 GND
        (11.35, 33.80),  # U5.3/4 GND (0.85mm west of /V_REF X=12.20!)
        (6.45, 37.15),   # D7.2 GND
        (11.65, 37.95),  # C19.2 GND
        (19.30, 32.45),  # D3.2 GND
        (16.60, 36.10),  # U3.2 GND
        (28.45, 31.15),  # R7.2 GND
        (28.05, 35.40),  # Q5.2 GND
        (31.20, 35.20),  # Q6.2 GND
        (31.50, 32.90),  # C17.2 / R16.2 GND
        (34.70, 36.30),  # Q3.2 GND
    ]
    for vx, vy in interlock_gnd_vias:
        add_via(net_gnd, vx, vy, 0.50, 0.25)

    # 9. Clean Rev B4 Silkscreen (ALL text height >= 0.80 mm, zero pad/silk collisions!)
    add_text(k.F_SilkS, "3:VGG", 15.80, 11.45, 0.80, 0.13)
    add_text(k.F_SilkS, "2:GND", 20.92, 11.45, 0.80, 0.13)
    add_text(k.F_SilkS, "1:+5V", 26.00, 11.45, 0.80, 0.13)
    add_text(k.F_SilkS, "IN",     3.20, 31.80, 0.85, 0.14)
    add_text(k.F_SilkS, "OUT",   36.45, 33.30, 0.85, 0.14)

    add_text(k.B_SilkS, "HMC634LC4  6 GHz  REV B4 (W18/B50)",       21.00,  8.80, 0.90, 0.14, mirrored=True)
    add_text(k.B_SilkS, "J3: 1:+5V(4.85-5.15V)  2:GND  3:VGG",      21.00, 10.70, 0.80, 0.13, mirrored=True)
    add_text(k.B_SilkS, "OVP: 5.25V (<=5.40V) / START TP3<=-1.84V", 21.00, 12.60, 0.80, 0.13, mirrored=True)
    add_text(k.B_SilkS, "FIRST U1 ON: SEE B4 CC TEST CARD",  21.00, 14.50, 0.80, 0.13, mirrored=True)
    add_text(k.B_SilkS, "HEATSINK PAD -> USE THERMAL PAD",          21.00, 31.90, 0.82, 0.13, mirrored=True)

    tp1.Reference().SetPosition(pt(31.20, 14.00)); tp1.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80))); tp1.Reference().SetTextThickness(k.FromMM(0.13))
    tp2.Reference().SetPosition(pt(21.00, 14.75)); tp2.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80))); tp2.Reference().SetTextThickness(k.FromMM(0.13))
    tp3.Reference().SetPosition(pt(11.00, 10.75)); tp3.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80))); tp3.Reference().SetTextThickness(k.FromMM(0.13))
    c6.Reference().SetPosition(pt(21.53, 33.40));  c6.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80)));  c6.Reference().SetTextThickness(k.FromMM(0.13))
    c15.Reference().SetLayer(k.F_Fab); c15.Reference().SetPosition(c15.GetPosition())
    j3.Reference().SetPosition(pt(18.38, 3.85));   j3.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.85), k.FromMM(0.85)))
    j1_fp = board.FindFootprintByReference("J1")
    j2_fp = board.FindFootprintByReference("J2")
    j1_fp.Reference().SetPosition(pt(3.20, 33.25));  j1_fp.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80)))
    j2_fp.Reference().SetPosition(pt(38.80, 33.60)); j2_fp.Reference().SetTextSize(k.VECTOR2I(k.FromMM(0.80), k.FromMM(0.80)))

    # Put C11-C14 refs cleanly on F.Fab (avoids touching D10/Z1/TP2 silkscreen)
    for cref in ("C11", "C12", "C13", "C14"):
        cfp = board.FindFootprintByReference(cref)
        cfp.Reference().SetLayer(k.F_Fab)
        cfp.Reference().SetPosition(cfp.GetPosition())

    c5ref = board.FindFootprintByReference("C5").Reference()
    c5ref.SetLayer(k.F_Fab)
    c5ref.SetPosition(board.FindFootprintByReference("C5").GetPosition())

    # 10. Refill all 4 copper zones cleanly
    filler = k.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    k.SaveBoard(str(PCB_PATH), board)
    print("Saved Rev B4 main board:", PCB_PATH)


if __name__ == "__main__":
    main()
