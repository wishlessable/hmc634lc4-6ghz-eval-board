

import argparse
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = ROOT / "Archive_History" / "RevA_Baseline" / "HMC634LC4_6GHz_RevA.kicad_sch"
SCH_PATH = ROOT / "HMC634LC4_6GHz_RevA.kicad_sch"
ROOT_UUID = "1bd55426-14b4-4fbf-b304-b8cee94f4870"


def find_kicad_sym_dir() -> Path:
    candidates = []
    if os.environ.get("KICAD_DIR"):
        candidates.append(Path(os.environ["KICAD_DIR"]) / "share" / "kicad" / "symbols")
    candidates.append(Path(sys.executable).resolve().parents[1] / "share" / "kicad" / "symbols")
    kc = shutil.which("kicad-cli")
    if kc:
        candidates.append(Path(kc).resolve().parents[1] / "share" / "kicad" / "symbols")
    candidates.extend([
        Path(r"C:\KiCad\10.0\share\kicad\symbols"),
        Path(r"C:\Program Files\KiCad\10.0\share\kicad\symbols"),
        Path(r"C:\Program Files\KiCad\9.0\share\kicad\symbols"),
        Path("/usr/share/kicad/symbols"),
    ])
    for c in candidates:
        if (c / "Device.kicad_sym").exists():
            return c
    raise FileNotFoundError("Could not locate KiCad symbol library directory (set KICAD_DIR).")


SYM_DIR = find_kicad_sym_dir()


def uid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"hmc634.revb4.{seed}"))


def extract_sexp_symbol(lib_path: Path, sym_name: str) -> str:
    txt = lib_path.read_text(encoding="utf-8")
    pat = f'\t(symbol "{sym_name}"'
    s = txt.find(pat)
    if s < 0:
        raise ValueError(f"Symbol {sym_name} not found in {lib_path}")
    depth = 0
    for i in range(s, len(txt)):
        if txt[i] == "(":
            depth += 1
        elif txt[i] == ")":
            depth -= 1
            if depth == 0:
                return txt[s : i + 1]
    raise ValueError(f"Unclosed symbol {sym_name}")


def flatten_symbol(lib_name: str, sym_name: str) -> str:
    lib_path = SYM_DIR / f"{lib_name}.kicad_sym"
    raw = extract_sexp_symbol(lib_path, sym_name)
    m = re.search(r'\(extends "([^"]+)"\)', raw)
    if not m:
        return raw.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_name}:{sym_name}"', 1)

    parent_name = m.group(1)
    parent_raw = extract_sexp_symbol(lib_path, parent_name)
    sub_blocks = []
    idx = 0
    while True:
        p = parent_raw.find(f'(symbol "{parent_name}_', idx)
        if p < 0:
            break
        d = 0
        for j in range(p, len(parent_raw)):
            if parent_raw[j] == "(":
                d += 1
            elif parent_raw[j] == ")":
                d -= 1
                if d == 0:
                    sub = parent_raw[p : j + 1].replace(f'"{parent_name}_', f'"{sym_name}_')
                    sub_blocks.append(sub)
                    idx = j + 1
                    break

    flags = []
    for flag_tag in [
        "(pin_numbers",
        "(pin_names",
        "(exclude_from_sim",
        "(in_bom",
        "(on_board",
        "(in_pos_files",
        "(duplicate_pin_numbers_are_jumpers",
    ]:
        p = parent_raw.find(flag_tag)
        if p >= 0 and flag_tag not in raw:
            d = 0
            for j in range(p, len(parent_raw)):
                if parent_raw[j] == "(":
                    d += 1
                elif parent_raw[j] == ")":
                    d -= 1
                    if d == 0:
                        flags.append(parent_raw[p : j + 1])
                        break

    child_props = set(re.findall(r'\(property "([^"]+)"', raw))
    inherited_props = []
    p_idx = 0
    while True:
        pp = parent_raw.find('(property "', p_idx)
        if pp < 0:
            break
        d = 0
        for j in range(pp, len(parent_raw)):
            if parent_raw[j] == "(":
                d += 1
            elif parent_raw[j] == ")":
                d -= 1
                if d == 0:
                    pblk = parent_raw[pp : j + 1]
                    pname = re.match(r'\(property "([^"]+)"', pblk).group(1)
                    if pname not in child_props:
                        inherited_props.append(pblk)
                    p_idx = j + 1
                    break

    flat = re.sub(r'\s*\(extends "[^"]+"\)', "", raw)
    flat = flat.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_name}:{sym_name}"', 1)
    if flags:
        ins = flat.find("\n")
        flat = flat[: ins + 1] + "\n".join("\t\t" + fl for fl in flags) + "\n" + flat[ins + 1 :]
    emb = flat.rfind("(embedded_fonts")
    if emb < 0:
        emb = flat.rfind(")")
    extra_parts = ["\t\t" + pr for pr in inherited_props] + ["\t\t" + sb for sb in sub_blocks]
    flat = flat[:emb] + "\n".join(extra_parts) + "\n\t" + flat[emb:]
    return flat


def make_gnd(ref_num: int, x: float, y: float) -> str:
    return f'''(symbol (lib_id "power:GND") (at {x} {y} 0) (unit 1)
(exclude_from_sim no) (in_bom no) (on_board no) (dnp no)
(uuid "{uid(f'gnd_{ref_num}')}")
(property "Reference" "#PWR{ref_num:02d}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Value" "GND" (at {x} {y+3.5} 0) (effects (font (size 1.15 1.15))))
(property "Footprint" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(pin "1" (uuid "{uid(f'gnd_{ref_num}_p1')}"))
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "#PWR{ref_num:02d}") (unit 1))))
)'''


def make_pwr_flag(ref_num: int, x: float, y: float) -> str:
    return f'''(symbol (lib_id "power:PWR_FLAG") (at {x} {y} 0) (unit 1)
(exclude_from_sim no) (in_bom no) (on_board no) (dnp no)
(uuid "{uid(f'flg_{ref_num}')}")
(property "Reference" "#FLG{ref_num:02d}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Value" "PWR_FLAG" (at {x} {y-4.0} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Footprint" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(pin "1" (uuid "{uid(f'flg_{ref_num}_p1')}"))
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "#FLG{ref_num:02d}") (unit 1))))
)'''


def make_wire(name: str, x1: float, y1: float, x2: float, y2: float) -> str:
    return f'(wire (pts (xy {x1} {y1}) (xy {x2} {y2})) (stroke (width 0) (type default)) (uuid "{uid(name)}"))'


def make_junc(name: str, x: float, y: float) -> str:
    return f'(junction (at {x} {y}) (diameter 0) (color 0 0 0 0) (uuid "{uid(name)}"))'


def make_label(name: str, text: str, x: float, y: float, rot: int = 0, justify: str = "left bottom") -> str:
    return f'(label "{text}" (at {x} {y} {rot}) (effects (font (size 1.15 1.15)) (justify {justify})) (uuid "{uid(name)}"))'


def make_text(name: str, text: str, x: float, y: float, sz: float = 1.20, bold: bool = False) -> str:
    b = " (bold yes)" if bold else ""
    return f'(text "{text}" (at {x} {y} 0) (effects (font (size {sz} {sz}){b}) (justify left)) (uuid "{uid(name)}"))'


def make_part(
    lib_id: str,
    ref: str,
    val: str,
    x: float,
    y: float,
    rot: int,
    fp: str,
    ds: str,
    desc: str,
    mfr: str,
    mpn: str,
    pins: list[str],
    ref_xy: tuple[float, float],
    val_xy: tuple[float, float],
    unit: int = 1,
    justify: str = "",
    uid_key: str | None = None,
) -> str:
    uk = uid_key or ref
    jstr = f" (justify {justify})" if justify else ""
    txt_ang = (360 - rot) % 180
    pin_lines = "\n".join(f'(pin "{p}" (uuid "{uid(f"{uk}_p{p}")}"))' for p in pins)
    return f'''(symbol (lib_id "{lib_id}") (at {x} {y} {rot}) (unit {unit})
(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)
(uuid "{uid(uk)}")
(property "Reference" "{ref}" (at {ref_xy[0]} {ref_xy[1]} {txt_ang}) (effects (font (size 1.15 1.15)){jstr}))
(property "Value" "{val}" (at {val_xy[0]} {val_xy[1]} {txt_ang}) (effects (font (size 1.15 1.15)){jstr}))
(property "Footprint" "{fp}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "{ds}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "{desc}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Manufacturer" "{mfr}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "MPN" "{mpn}" (at {x} {y} 0) (hide yes) (effects (font (size 1.27 1.27))))
{pin_lines}
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "{ref}") (unit {unit}))))
)'''


def make_res(
    ref: str,
    val: str,
    x: float,
    y: float,
    rot: int,
    pkg: str,
    mpn: str,
    desc: str,
    ref_xy: tuple[float, float],
    val_xy: tuple[float, float],
    justify: str = "left",
) -> str:
    fp_map = {
        "1206": "Resistor_SMD:R_1206_3216Metric",
        "0805": "Resistor_SMD:R_0805_2012Metric",
        "0603": "Resistor_SMD:R_0603_1608Metric",
    }
    ds = (
        "https://www.yageo.com/upload/media/product/productsearch/datasheet/rchip/PYu-RT_1-to-0.01_RoHS_L_14.pdf"
        if mpn.startswith("RT")
        else "https://www.yageo.com/upload/media/product/productsearch/datasheet/rchip/PYu-RC_Group_51_RoHS_L_12.pdf"
    )
    return make_part(
        "Device:R", ref, val, x, y, rot, fp_map[pkg], ds, desc, "Yageo", mpn, ["1", "2"],
        ref_xy, val_xy, justify=justify,
    )


def build(baseline_path: Path):
    if not baseline_path.exists():
        raise FileNotFoundError(f"Baseline schematic not found: {baseline_path}")
    sch = baseline_path.read_text(encoding="utf-8")

    # 1. Expand sheet to A3 (420 x 297 mm) and update title block to Rev B4
    sch = sch.replace('(paper "A4")', '(paper "A3")')
    sch = sch.replace('(rev "A") (date "2026-12-06")', '(rev "B4") (date "2026-12-10")')
    sch = sch.replace(
        '(comment 1 "Schematic review  /  ADI 115857 reference")',
        '(comment 1 "Rev B4 / TLV1832 bias interlock / LM2776 gate clamp")',
    )

    # 2. Embed all required standard KiCad symbols cleanly into (lib_symbols ...)
    new_lib_syms = "\n".join([
        flatten_symbol("Transistor_FET", "AO3401A"),
        flatten_symbol("Transistor_FET", "2N7002"),
        extract_sexp_symbol(ROOT / "RevA.kicad_sym", "TLV1832").replace('(symbol "TLV1832"', '(symbol "RevA:TLV1832"', 1),
        flatten_symbol("Amplifier_Operational", "LM358"),
        flatten_symbol("Reference_Voltage", "LM4040DBZ-2.5"),
        flatten_symbol("Reference_Voltage", "TL431DBZ"),
        flatten_symbol("Regulator_SwitchedCapacitor", "LM2776"),
        flatten_symbol("Transistor_BJT", "MMBT3904"),
        flatten_symbol("Diode", "SMF5V0A"),
        flatten_symbol("Device", "D"),
        flatten_symbol("Device", "D_Schottky"),
        flatten_symbol("Device", "D_Zener"),
        flatten_symbol("Device", "R"),
    ])
    anchor_lib = '\n)\n(text "RF amplifier and bias input"'
    assert anchor_lib in sch, "lib_symbols anchor not found"
    sch = sch.replace(anchor_lib, "\n" + new_lib_syms + anchor_lib, 1)

    # 3. Convert C11..C15 from tantalum to non-polarized 2.2 uF 25V X7R 1206 MLCC
    for cref in ["C11", "C12", "C13", "C14", "C15"]:
        m = re.search(rf'\(symbol \(lib_id "Device:C_Polarized"\).*?\(property "Reference" "{cref}".*?\n\)', sch, re.S)
        assert m, f"{cref} not found"
        blk = m.group(0)
        new_blk = (
            blk.replace('(lib_id "Device:C_Polarized")', '(lib_id "Device:C")')
            .replace('"Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A"', '"Capacitor_SMD:C_1206_3216Metric"')
            .replace('"https://search.kemet.com/download/specsheet/T491A225K016AT"',
                     '"https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM31CR71E225KA88-01.pdf"')
            .replace('"KEMET"', '"Murata"')
            .replace('"T491A225K016AT"', '"GRM31CR71E225KA88L"')
            .replace('(property "Description" ""', '(property "Description" "2.2 uF 25V X7R 1206 MLCC (non-polarized)"')
        )
        sch = sch[: m.start()] + new_blk + sch[m.end() :]

    sch = sch.replace(
        '"C15 positive terminal goes to GND."',
        '"C11-C15: 2.2 uF 25V X7R 1206 MLCC; TP1 peak design target 5.40 V. Bench validation with U1 unpopulated."',
    )

    # 4. Replace Bench supply & test pads section, preserving J3, TP1, TP2, TP3 UUIDs!
    start_marker = '(text "Bench supply and test pads"'
    end_marker = '(text "Bias bypass networks"'
    i0 = sch.find(start_marker)
    i1 = sch.find(end_marker)
    assert 0 <= i0 < i1, "Bench supply markers not found"
    old_sec = sch[i0:i1]

    def get_orig_uuid(ref):
        m = re.search(rf'\(uuid "([^"]+)"\)\s*\(property "Reference" "{ref}"', old_sec)
        assert m, f"UUID for {ref} not found"
        return m.group(1)

    def get_orig_pins(ref):
        m = re.search(rf'\(property "Reference" "{ref}".*?\(instances', old_sec, re.S)
        return re.findall(r'\(pin "(\d+)" \(uuid "([^"]+)"\)\)', m.group(0))

    j3_uuid, j3_pins = get_orig_uuid("J3"), get_orig_pins("J3")
    tp1_uuid, tp1_pins = get_orig_uuid("TP1"), get_orig_pins("TP1")
    tp2_uuid, tp2_pins = get_orig_uuid("TP2"), get_orig_pins("TP2")
    tp3_uuid, tp3_pins = get_orig_uuid("TP3"), get_orig_pins("TP3")

    # Datasheets
    ao3407_ds  = "https://www.aosmd.com/pdfs/datasheet/AO3407A.pdf"
    n2n7002_ds = "https://www.onsemi.com/pdf/datasheet/nds7002a-d.pdf"
    tlv1832_ds = "https://www.ti.com/lit/ds/symlink/tlv1832.pdf"
    lm358b_ds  = "https://www.ti.com/lit/ds/symlink/lm358b.pdf"
    lm4040_ds  = "https://www.ti.com/lit/ds/symlink/lm4040-n.pdf"
    tl431b_ds  = "https://www.ti.com/lit/ds/symlink/tl431.pdf"
    lm2776_ds  = "https://www.ti.com/lit/ds/symlink/lm2776.pdf"
    bjt_ds     = "https://www.onsemi.com/pdf/datasheet/mmbt3904lt1-d.pdf"
    smf_ds     = "https://www.littelfuse.com/assetdocs/tvs-diodes-smf-datasheet?assetguid=7eb8a5b6-bdd0-4561-8f19-0c3cc6f9b2af"
    bav116_ds  = "https://www.diodes.com/assets/Datasheets/ds30233.pdf"
    bat54_ds   = "https://www.diodes.com/assets/Datasheets/ds30097.pdf"
    bzt4v7_ds  = "https://www.diodes.com/assets/Datasheets/ds18004.pdf"
    c100n_ds   = "https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM188R71H104KA93-01.pdf"
    c22n_ds    = "https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM188R71H223KA01-01.pdf"
    c1u_ds     = "https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM188R71E105KA12-01.pdf"
    c2u2_ds    = "https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM31CR71E225KA88-01.pdf"
    c100p_ds   = "https://search.murata.co.jp/Ceramy/image/img/A01X/G101/ENG/GRM1885C1H101JA01-01.pdf"

    items = [
        # Main Section Header (ends well left of X=148 Rev A note!)
        make_text("hdr_b3", "Rev B4 High-Speed OVP, TP3 Interlock & Fault-Only Clamp", 23.0, 165.0, 1.50, True),

        # ======================================================================
        # BLOCK 1 (Top-Left, X=23..170, Y=170..208): J3, Q1, Q2, Q4, D4, R3, R17, D1, TP1..TP3
        # ======================================================================
        make_text("sub_b1", "1) Reverse-polarity & fast switch (Q1/Q2/Q4, R3=2.2k)", 23.0, 170.0, 1.10, True),

        # J3 at (31.75, 193.04): Pin 1=(41.91,190.50), Pin 2=(41.91,193.04), Pin 3=(41.91,195.58)
        f'''(symbol (lib_id "RevA:Bench_Power_3") (at 31.75 193.04 0) (unit 1)
(exclude_from_sim yes) (in_bom yes) (on_board yes) (dnp no)
(uuid "{j3_uuid}")
(property "Reference" "J3" (at 31.75 183.44 0) (effects (font (size 1.27 1.27))))
(property "Value" "Bench DC In" (at 31.75 185.64 0) (effects (font (size 1.27 1.27))))
(property "Footprint" "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal" (at 31.75 193.04 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "https://www.phoenixcontact.com/en-us/products/printed-circuit-board-terminal-mkds-15-3-508-1715734" (at 31.75 193.04 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "3-pin 5.08mm screw terminal block for +5V, GND, VGG" (at 31.75 193.04 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Manufacturer" "Phoenix Contact" (at 31.75 193.04 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "MPN" "1715734" (at 31.75 193.04 0) (hide yes) (effects (font (size 1.27 1.27))))
''' + "\n".join(f'(pin "{p}" (uuid "{u}"))' for p, u in j3_pins) + f'''
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "J3") (unit 1))))
)''',

        # VDD_IN: J3.1 -> Q1.3(D)
        make_wire("w_vddin1", 41.91, 190.50, 48.26, 190.50),
        make_wire("w_vddin2", 48.26, 190.50, 48.26, 187.96),
        make_wire("w_vddin3", 48.26, 187.96, 53.34, 187.96),
        make_label("l_vddin", "VDD_IN", 43.18, 190.50),

        # Q1 (AO3407A, rot=90) at (58.42, 190.50): 3(D)=(53.34,187.96), 2(S)=(63.50,187.96), 1(G)=(58.42,195.58)
        make_part(
            "Transistor_FET:AO3401A", "Q1", "AO3407A", 58.42, 190.50, 90,
            "Package_TO_SOT_SMD:SOT-23", ao3407_ds,
            "P-MOSFET -30V -4.3A Vgs=+/-20V Rds<78mohm reverse-polarity blocker",
            "Alpha & Omega", "AO3407A", ["1", "2", "3"],
            (58.42, 181.61), (58.42, 183.80),
        ),
        # J3.2 GND -> Q1.1(G) -> D1.2(A) -> GND + PWR_FLAG
        make_wire("w_gnd0", 41.91, 193.04, 50.80, 193.04),
        make_wire("w_gnd1", 50.80, 193.04, 50.80, 195.58),
        make_wire("w_gnd2", 50.80, 195.58, 58.42, 195.58),
        make_junc("j_gnd_q1", 58.42, 195.58),
        make_wire("w_gnd3", 58.42, 195.58, 129.54, 195.58),
        make_junc("j_gnd_d1", 129.54, 195.58),
        make_wire("w_gnd4", 129.54, 195.58, 134.62, 195.58),
        make_gnd(4, 134.62, 195.58),
        make_pwr_flag(2, 134.62, 195.58),

        # VDD_BUS bus: Q1.2(S)=(63.50,187.96) -> Q2.2(S)=(109.22,187.96), taps for R3, R17
        make_wire("w_vbus1", 63.50, 187.96, 71.12, 187.96),
        make_junc("j_vb_flg", 71.12, 187.96),
        make_pwr_flag(4, 71.12, 187.96),
        make_label("l_vbus1", "VDD_BUS", 64.77, 187.96),
        make_wire("w_vbus2", 71.12, 187.96, 76.20, 187.96),
        make_junc("j_vb_r3", 76.20, 187.96),
        make_wire("w_vbus3", 76.20, 187.96, 101.60, 187.96),
        make_junc("j_vb_r17", 101.60, 187.96),
        make_wire("w_vbus5", 101.60, 187.96, 109.22, 187.96),

        # R3 (2.2k 0603, horiz) VDD_BUS -> V_DRV: (81.28, 177.80, rot=90) -> p1=(77.47,177.80), p2=(85.09,177.80)
        make_wire("w_r3_up", 76.20, 187.96, 76.20, 177.80),
        make_wire("w_r3_in", 76.20, 177.80, 77.47, 177.80),
        make_res(
            "R3", "2.2 k", 81.28, 177.80, 90, "0603", "RC0603FR-072K2L",
            "2.2 kohm 0.1W 1% 0603 fast Q4 base pull-up (11mW @ 5V, <150ns Q2 off)",
            (81.28, 173.60), (81.28, 175.40), justify="",
        ),
        make_wire("w_vdrv1", 85.09, 177.80, 86.36, 177.80),
        make_junc("j_vdrv_d4", 86.36, 177.80),
        make_label("l_vdrv", "V_DRV", 86.36, 172.72),
        make_wire("w_vdrv_lbl", 86.36, 177.80, 86.36, 172.72),

        # Q4 (MMBT3904, rot=0) at (91.44, 177.80): B=(86.36,177.80), C=(93.98,172.72), E=(93.98,182.88)
        make_part(
            "Transistor_BJT:MMBT3904", "Q4", "MMBT3904", 91.44, 177.80, 0,
            "Package_TO_SOT_SMD:SOT-23", bjt_ds,
            "NPN emitter-follower active turn-off booster for Q2 gate (<150ns turn-off)",
            "onsemi", "MMBT3904LT1G", ["1", "2", "3"],
            (95.50, 173.60), (95.50, 175.60), justify="left",
        ),
        make_wire("w_q4c", 93.98, 172.72, 93.98, 170.18),
        make_label("l_vbus_q4c", "VDD_BUS", 93.98, 170.18),
        # D4 (BAT54WS, rot=0) at (90.17, 182.88): 1(K)=(86.36,182.88) V_DRV, 2(A)=(93.98,182.88) VGATE_Q2
        make_wire("w_d4_k", 86.36, 177.80, 86.36, 182.88),
        make_part(
            "Device:D_Schottky", "D4", "BAT54WS", 90.17, 182.88, 0,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) fast Q2 gate pull-down bypass around Q4",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (90.17, 185.00), (90.17, 186.80), justify="",
        ),
        make_junc("j_vgate_q4e", 93.98, 182.88),
        # R17 (47k 0603, horiz) at (105.41, 180.34, rot=90) -> p1=(101.60,180.34) VDD_BUS, p2=(109.22,180.34) VGATE_Q2
        make_wire("w_r17_vb", 101.60, 187.96, 101.60, 180.34),
        make_res(
            "R17", "47 k", 105.41, 180.34, 90, "0603", "RC0603FR-0747KL",
            "47 kohm 0.1W 1% 0603 Q2 static gate-source bleed resistor (default OFF)",
            (108.50, 176.20), (108.50, 178.00), justify="left",
        ),
        # VGATE_Q2 chain: Q4.E(93.98,182.88) -> (114.30,182.88) -> (114.30,180.34) Q2.1(G) & R17.2(109.22,180.34)
        make_wire("w_vg1", 93.98, 182.88, 114.30, 182.88),
        make_wire("w_vg2", 114.30, 182.88, 114.30, 180.34),
        make_junc("j_vg_q2", 114.30, 180.34),
        make_wire("w_vg3", 109.22, 180.34, 114.30, 180.34),
        make_wire("w_vg4", 114.30, 180.34, 118.11, 180.34),
        make_label("l_vgate", "VGATE_Q2", 118.11, 180.34),

        # Q2 (AO3407A, rot=270) at (114.30, 185.42): 2(S)=(109.22,187.96), 3(D)=(119.38,187.96), 1(G)=(114.30,180.34)
        make_part(
            "Transistor_FET:AO3401A", "Q2", "AO3407A", 114.30, 185.42, 270,
            "Package_TO_SOT_SMD:SOT-23", ao3407_ds,
            "P-MOSFET -30V -4.3A Vgs=+/-20V Rds<78mohm high-side OVP/interlock switch",
            "Alpha & Omega", "AO3407A", ["1", "2", "3"],
            (114.30, 190.50), (114.30, 192.60),
        ),
        # VDD_5V: Q2.3(D)=(119.38,187.96) -> D1.1(K)=(129.54,187.96) -> label + PWR_FLAG
        make_wire("w_vdd5_1", 119.38, 187.96, 129.54, 187.96),
        make_junc("j_vdd5_d1", 129.54, 187.96),
        make_wire("w_vdd5_2", 129.54, 187.96, 139.70, 187.96),
        make_label("l_vdd5", "VDD_5V", 130.81, 187.96),
        make_pwr_flag(1, 139.70, 187.96),

        # D1 (SMF5.0A, ESD transient only) at (129.54, 191.77, rot=270): 1(K)=(129.54,187.96), 2(A)=(129.54,195.58)
        make_part(
            "Diode:SMF5V0A", "D1", "SMF5.0A", 129.54, 191.77, 270,
            "Diode_SMD:D_SOD-123F", smf_ds,
            "5.0V 200W ESD/transient TVS only (Vbr>=6.4V; active OVP is U2B at 5.250V)",
            "Littelfuse", "SMF5.0A", ["1", "2"],
            (132.50, 190.50), (132.50, 192.60), justify="left",
        ),

        # Test Points TP1, TP2, TP3 at X=147.32, 154.94, 162.56, Y=190.50
        f'''(symbol (lib_id "Connector:TestPoint") (at 147.32 190.50 0) (unit 1)
(exclude_from_sim no) (in_bom no) (on_board yes) (dnp no)
(uuid "{tp1_uuid}")
(property "Reference" "TP1" (at 147.32 184.50 0) (effects (font (size 1.15 1.15))))
(property "Value" "VDD_5V" (at 147.32 182.00 0) (hide yes) (effects (font (size 1.15 1.15))))
(property "Footprint" "TestPoint:TestPoint_Pad_D1.5mm" (at 147.32 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "" (at 147.32 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "Test pad for protected VDD_5V rail (OVP acceptance point, <=5.40V)" (at 147.32 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(pin "{tp1_pins[0][0]}" (uuid "{tp1_pins[0][1]}"))
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "TP1") (unit 1))))
)''',
        make_wire("w_tp1", 147.32, 190.50, 147.32, 195.58),
        make_label("l_tp1", "VDD_5V", 147.32, 195.58),

        f'''(symbol (lib_id "Connector:TestPoint") (at 154.94 190.50 0) (unit 1)
(exclude_from_sim no) (in_bom no) (on_board yes) (dnp no)
(uuid "{tp2_uuid}")
(property "Reference" "TP2" (at 154.94 184.50 0) (effects (font (size 1.15 1.15))))
(property "Value" "GND" (at 154.94 182.00 0) (hide yes) (effects (font (size 1.15 1.15))))
(property "Footprint" "TestPoint:TestPoint_Pad_D1.5mm" (at 154.94 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "" (at 154.94 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "Test pad for GND reference" (at 154.94 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(pin "{tp2_pins[0][0]}" (uuid "{tp2_pins[0][1]}"))
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "TP2") (unit 1))))
)''',
        make_wire("w_tp2", 154.94, 190.50, 154.94, 195.58),
        make_gnd(5, 154.94, 195.58),

        f'''(symbol (lib_id "Connector:TestPoint") (at 162.56 190.50 0) (unit 1)
(exclude_from_sim no) (in_bom no) (on_board yes) (dnp no)
(uuid "{tp3_uuid}")
(property "Reference" "TP3" (at 162.56 184.50 0) (effects (font (size 1.15 1.15))))
(property "Value" "VGG_ADJ" (at 162.56 182.00 0) (hide yes) (effects (font (size 1.15 1.15))))
(property "Footprint" "TestPoint:TestPoint_Pad_D1.5mm" (at 162.56 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Datasheet" "" (at 162.56 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(property "Description" "Test pad for U1.9 gate voltage VGG_ADJ (directly sensed by U5A/U2A, clamped <0V in fault)" (at 162.56 190.50 0) (hide yes) (effects (font (size 1.27 1.27))))
(pin "{tp3_pins[0][0]}" (uuid "{tp3_pins[0][1]}"))
(instances (project "HMC634LC4_6GHz_RevA" (path "/{ROOT_UUID}" (reference "TP3") (unit 1))))
)''',
        make_wire("w_tp3", 162.56, 190.50, 162.56, 195.58),
        make_label("l_tp3", "VGG_ADJ", 162.56, 195.58),

        # ======================================================================
        # BLOCK 2 (Mid-Left, X=23..148, Y=208..247): Precision VGG Clamp (R1, U4, R4, R14, D6, D2, R2)
        # ======================================================================
        make_text("sub_b2", "2) VGG precision -3.10V clamp (U4=TL431B), +0.35V clamp (D6) & ultra-low-leakage blocker (D2=BAV116W)", 23.0, 209.0, 1.10, True),
        make_wire("w_vggin1", 41.91, 195.58, 45.72, 195.58),
        make_wire("w_vggin2", 45.72, 195.58, 45.72, 220.98),
        make_wire("w_vggin3", 45.72, 220.98, 50.80, 220.98),
        make_label("l_vggin", "VGG_IN", 46.99, 220.98),

        # R1 (470R 1206 0.25W) at (54.61, 220.98, rot=90): p1=(50.80,220.98), p2=(58.42,220.98)
        make_res(
            "R1", "470 R", 54.61, 220.98, 90, "1206", "RC1206FR-07470RL",
            "470 ohm 0.25W 1% 1206 VGG current-limit resistor (101mW @ -10V, 47mW @ +5V)",
            (54.61, 216.60), (54.61, 218.60), justify="",
        ),
        make_wire("w_vmid1", 58.42, 220.98, 68.58, 220.98),
        make_junc("j_vmid_u4", 68.58, 220.98),
        make_wire("w_vmid2", 68.58, 220.98, 83.82, 220.98),
        make_junc("j_vmid_r14", 83.82, 220.98),
        make_wire("w_vmid3", 83.82, 220.98, 96.52, 220.98),
        make_junc("j_vmid_d6", 96.52, 220.98),
        make_wire("w_vmid4", 96.52, 220.98, 107.95, 220.98),
        make_label("l_vmid", "VGG_MID", 97.79, 220.98),

        # U4 (TL431BIDBZR, rot=270) at (68.58, 229.87): 3(A)=(68.58,227.33), 2(REF)=(71.12,229.87), 1(K)=(68.58,232.41)
        make_wire("w_u4_a", 68.58, 220.98, 68.58, 227.33),
        make_part(
            "Reference_Voltage:TL431DBZ", "U4", "TL431BIDBZR", 68.58, 229.87, 270,
            "Package_TO_SOT_SMD:SOT-23", tl431b_ds,
            "2.495V +/-0.5% precision shunt clamp (Zka<0.5R, clamps VGG_MID at -3.10V)",
            "Texas Instruments", "TL431BIDBZR", ["1", "2", "3"],
            (60.00, 228.50), (60.00, 230.70), justify="right",
        ),
        # R14 (43k 0603, vert) at (83.82, 226.06, rot=0): p1=(83.82,222.25), p2=(83.82,229.87)
        make_wire("w_r14_t", 83.82, 220.98, 83.82, 222.25),
        make_res(
            "R14", "43 k", 83.82, 226.06, 0, "0603", "RC0603FR-0743KL",
            "43 kohm 0.1W 1% 0603 U4 negative clamp divider (REF to VGG_MID)",
            (86.36, 224.80), (86.36, 226.80), justify="left",
        ),
        make_junc("j_u4ref", 83.82, 229.87),
        make_wire("w_u4ref", 71.12, 229.87, 83.82, 229.87),
        make_label("l_u4ref", "U4_REF", 73.66, 229.87),
        # R4 (10k 0603, vert) at (83.82, 236.22, rot=0): p1=(83.82,232.41), p2=(83.82,240.03)
        make_wire("w_r4_t", 83.82, 229.87, 83.82, 232.41),
        make_res(
            "R4", "10 k", 83.82, 236.22, 0, "0603", "RC0603FR-0710KL",
            "10 kohm 0.1W 1% 0603 U4 negative clamp divider (REF to GND, -3.10V clamp)",
            (86.36, 235.00), (86.36, 237.00), justify="left",
        ),

        # D6 (BAT54WS, rot=90) positive clamp on VGG_MID: 2(A)=(96.52,226.06) VGG_MID, 1(K)=(96.52,233.68) GND
        make_wire("w_d6_a", 96.52, 220.98, 96.52, 226.06),
        make_part(
            "Device:D_Schottky", "D6", "BAT54WS", 96.52, 229.87, 90,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) clamps VGG_MID <= +0.36V during +5V fault",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (99.20, 228.50), (99.20, 230.70), justify="left",
        ),

        # D2 (BAV116W-7-F, Device:D, rot=0) at (111.76, 220.98): 1(K)=(107.95,220.98) VGG_MID, 2(A)=(115.57,220.98) VGG_ADJ
        make_part(
            "Device:D", "D2", "BAV116W", 111.76, 220.98, 0,
            "Diode_SMD:D_SOD-123", bav116_ds,
            "130V 215mA ultra-low-leakage diode (<=5nA@25C, <=80nA@125C, SOD-123) positive blocker",
            "Diodes Incorporated", "BAV116W-7-F", ["1", "2"],
            (111.76, 216.60), (111.76, 218.60), justify="",
        ),
        make_wire("w_vadj1", 115.57, 220.98, 124.46, 220.98),
        make_junc("j_vadj_r2", 124.46, 220.98),
        make_wire("w_vadj2", 124.46, 220.98, 137.16, 220.98),
        make_label("l_vadj", "VGG_ADJ", 127.00, 220.98),
        make_pwr_flag(3, 137.16, 220.98),

        # R2 (10k 0603, vert) at (124.46, 229.87, rot=0): p1=(124.46,226.06), p2=(124.46,233.68)
        make_wire("w_r2_t", 124.46, 220.98, 124.46, 226.06),
        make_res(
            "R2", "10 k", 124.46, 229.87, 0, "0603", "RC0603FR-0710KL",
            "10 kohm 0.1W 1% 0603 TP3/VGG_ADJ bleed & C15 hold-up resistor (tau~19ms)",
            (127.00, 228.50), (127.00, 230.70), justify="left",
        ),
        # Block 2 common GND bar at Y=240.03
        make_wire("w_u4_k", 68.58, 232.41, 68.58, 240.03),
        make_wire("w_d6_k", 96.52, 233.68, 96.52, 240.03),
        make_wire("w_r2_g", 124.46, 233.68, 124.46, 240.03),
        make_wire("w_b2g1", 68.58, 240.03, 83.82, 240.03),
        make_junc("j_b2g_r4", 83.82, 240.03),
        make_wire("w_b2g2", 83.82, 240.03, 96.52, 240.03),
        make_junc("j_b2g_d6", 96.52, 240.03),
        make_wire("w_b2g3", 96.52, 240.03, 124.46, 240.03),
        make_wire("w_b2g_dn", 96.52, 240.03, 96.52, 242.57),
        make_gnd(11, 96.52, 242.57),

        # ======================================================================
        # BLOCK 3 (Center-Top, X=174..279, Y=170..204): U3 Ref, U2C/U5C Power & R26/C23 VDD_BUS Snubber
        # ======================================================================
        make_text("sub_b3", "3) 2.500V ref (U3), IC power & VDD_BUS RC snubber (R26/C23)", 174.0, 170.0, 1.10, True),
        make_wire("w_b3_vb1", 177.80, 177.80, 182.88, 177.80),
        make_junc("j_b3_r5", 182.88, 177.80),
        make_label("l_vbus2", "VDD_BUS", 177.80, 177.80),
        make_wire("w_b3_vb2", 182.88, 177.80, 203.20, 177.80),
        make_junc("j_b3_c16", 203.20, 177.80),
        make_wire("w_b3_vb3", 203.20, 177.80, 215.90, 177.80),
        make_junc("j_b3_u2c", 215.90, 177.80),
        make_wire("w_b3_vb4", 215.90, 177.80, 231.14, 177.80),
        make_junc("j_b3_c19", 231.14, 177.80),
        make_wire("w_b3_vb5", 231.14, 177.80, 243.84, 177.80),
        make_junc("j_b3_u5c", 243.84, 177.80),
        make_wire("w_b3_vb6", 243.84, 177.80, 261.62, 177.80),

        # R5 (2.2k 0805 0.125W) at (182.88, 184.15, rot=0): p1=(182.88,180.34), p2=(182.88,187.96)
        make_wire("w_r5_t", 182.88, 177.80, 182.88, 180.34),
        make_res(
            "R5", "2.2 k", 182.88, 184.15, 0, "0805", "RC0805FR-072K2L",
            "2.2 kohm 0.125W 1% 0805 LM4040 bias (41mW @ +12V fault, 3x derated)",
            (185.42, 183.00), (185.42, 185.00), justify="left",
        ),
        make_wire("w_vref_j", 182.88, 187.96, 182.88, 190.50),
        make_junc("j_vref", 182.88, 190.50),
        make_wire("w_vref_out", 182.88, 190.50, 190.50, 190.50),
        make_label("l_vref0", "V_REF", 190.50, 190.50),
        # U3 (LM4040DBZ-2.5, rot=90) at (182.88, 194.31): 1(K)=(182.88,190.50), 2(A)=(182.88,198.12), 3(NC) hidden
        make_part(
            "Reference_Voltage:LM4040DBZ-2.5", "U3", "LM4040A25IDBZR", 182.88, 194.31, 90,
            "Package_TO_SOT_SMD:SOT-23", lm4040_ds,
            "2.500V +/-0.1% 100ppm/C precision shunt voltage reference (SOT-23-3 DBZ)",
            "Texas Instruments", "LM4040A25IDBZR", ["1", "2", "3"],
            (186.50, 193.50), (186.50, 195.80), justify="left",
        ),
        make_wire("w_u3_g", 182.88, 198.12, 182.88, 200.66),
        make_gnd(12, 182.88, 200.66),

        # C16 (100nF 0603) + U2 Unit 3 (TLV1832DGKR Power)
        make_wire("w_c16_t", 203.20, 177.80, 203.20, 181.61),
        make_part(
            "Device:C", "C16", "100 nF", 203.20, 185.42, 0,
            "Capacitor_SMD:C_0603_1608Metric", c100n_ds,
            "100 nF 50V X7R 0603 MLCC U2 (TLV1832) decoupling",
            "Murata", "GRM188R71H104KA93D", ["1", "2"],
            (205.74, 184.20), (205.74, 186.20), justify="left",
        ),
        # U2C at (218.44, 185.42): 8(V+)=(215.90,177.80), 4(V-)=(215.90,193.04)
        make_part(
            "RevA:TLV1832", "U2", "TLV1832DGKR", 218.44, 185.42, 0,
            "Package_SO:VSSOP-8_3x3mm_P0.65mm", tlv1832_ds,
            "Dual 40V push-pull comparator, high impedance during POR (DGK-8)",
            "Texas Instruments", "TLV1832DGKR", ["4", "8"],
            (218.44, 173.80), (218.44, 175.60), unit=3, justify="", uid_key="U2_u3",
        ),
        # C19 (100nF 0603) + U5 Unit 3 (LM358 Power)
        make_wire("w_c19_t", 231.14, 177.80, 231.14, 181.61),
        make_part(
            "Device:C", "C19", "100 nF", 231.14, 185.42, 0,
            "Capacitor_SMD:C_0603_1608Metric", c100n_ds,
            "100 nF 50V X7R 0603 MLCC U5 (LM358B) decoupling",
            "Murata", "GRM188R71H104KA93D", ["1", "2"],
            (233.68, 184.20), (233.68, 186.20), justify="left",
        ),
        # U5C at (246.38, 185.42): 8(V+)=(243.84,177.80), 4(V-)=(243.84,193.04)
        make_part(
            "Amplifier_Operational:LM358", "U5", "LM358BDR", 246.38, 185.42, 0,
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", lm358b_ds,
            "Dual single-supply op-amp 3-36V (U5A TP3 inverter, U5B fast VGG_MID detector)",
            "Texas Instruments", "LM358BDR", ["4", "8"],
            (248.92, 184.20), (248.92, 186.20), unit=3, justify="left", uid_key="U5_u3",
        ),
        # R26 (1.0 R 0805) + C23 (2.2 uF 1206 25V X7R) overdamped VDD_BUS RC Snubber at X=261.62
        make_res(
            "R26", "1.0 R", 261.62, 181.61, 0, "0805", "RC0805FR-071RL",
            "1.0 ohm 0.125W 1% 0805 VDD_BUS RC snubber resistor (damps 0.1-2uH wire snap-off)",
            (264.16, 180.50), (264.16, 182.50), justify="left",
        ),
        make_wire("w_snub_mid", 261.62, 185.42, 261.62, 187.96),
        make_label("l_snub", "VDD_SNUB", 261.62, 186.69),
        make_part(
            "Device:C", "C23", "2.2 uF", 261.62, 191.77, 0,
            "Capacitor_SMD:C_1206_3216Metric", c2u2_ds,
            "2.2 uF 25V X7R 1206 MLCC VDD_BUS RC snubber capacitor (same MPN as C11-C15)",
            "Murata", "GRM31CR71E225KA88L", ["1", "2"],
            (264.16, 190.60), (264.16, 192.60), justify="left",
        ),

        # Shared IC power + snubber GND bar at Y=195.58
        make_wire("w_c16_g", 203.20, 189.23, 203.20, 195.58),
        make_wire("w_u2c_g", 215.90, 193.04, 215.90, 195.58),
        make_wire("w_c19_g", 231.14, 189.23, 231.14, 195.58),
        make_wire("w_u5c_g", 243.84, 193.04, 243.84, 195.58),
        make_wire("w_icg1", 203.20, 195.58, 215.90, 195.58),
        make_junc("j_icg1", 215.90, 195.58),
        make_wire("w_icg2", 215.90, 195.58, 231.14, 195.58),
        make_junc("j_icg2", 231.14, 195.58),
        make_wire("w_icg3", 231.14, 195.58, 243.84, 195.58),
        make_junc("j_icg3", 243.84, 195.58),
        make_wire("w_icg4", 243.84, 195.58, 261.62, 195.58),
        make_wire("w_icg_dn", 215.90, 195.58, 215.90, 200.66),
        make_gnd(13, 215.90, 200.66),

        # ======================================================================
        # BLOCK 4 (Center-Mid, X=150..278, Y=206..247): U5A (TP3 Inverter) & U5B (Fast VGG_MID Detector)
        # ======================================================================
        make_text("sub_b4", "4) U5A: TP3 unity inverter (V_TP3_INV = -TP3) & U5B: Fast VGG_MID disconnect (<15us)", 150.0, 207.0, 1.10, True),

        # U5A (Unit 1) at (193.04, 220.98): 3(+)=(185.42,218.44), 2(-)=(185.42,223.52), 1(OUT)=(200.66,220.98)
        make_part(
            "Amplifier_Operational:LM358", "U5", "LM358BDR", 193.04, 220.98, 0,
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", lm358b_ds,
            "Dual single-supply op-amp 3-36V (U5A TP3 inverter, U5B fast VGG_MID detector)",
            "Texas Instruments", "LM358BDR", ["1", "2", "3"],
            (193.04, 213.00), (193.04, 215.00), unit=1, uid_key="U5_u1",
        ),
        # U5A.3(+) -> GND directly
        make_wire("w_u5a_p1", 185.42, 218.44, 177.80, 218.44),
        make_wire("w_u5a_p2", 177.80, 218.44, 177.80, 215.90),
        make_gnd(14, 177.80, 215.90),

        # R12 (200k 0.1% 0603, horiz) at (163.83, 223.52, rot=90): p1=(160.02,223.52) VGG_ADJ, p2=(167.64,223.52) U5A_INM
        make_wire("w_r12_in", 154.94, 223.52, 160.02, 223.52),
        make_label("l_vadj_r12", "VGG_ADJ", 154.94, 223.52),
        make_res(
            "R12", "200 k", 163.83, 223.52, 90, "0603", "RT0603BRD07200KL",
            "200 kohm 0.1% 25ppm 0603 TP3 inverter input resistor",
            (163.83, 219.20), (163.83, 221.20), justify="",
        ),
        make_wire("w_u5am1", 167.64, 223.52, 175.26, 223.52),
        make_junc("j_u5am_d3", 175.26, 223.52),
        make_wire("w_u5am2", 175.26, 223.52, 180.34, 223.52),
        make_junc("j_u5am_r13", 180.34, 223.52),
        make_wire("w_u5am3", 180.34, 223.52, 185.42, 223.52),
        make_label("l_u5am", "U5A_INM", 175.26, 223.52),

        # D3 (BAT54WS, rot=270) at (175.26, 229.87): 1(K)=(175.26,226.06) U5A_INM, 2(A)=(175.26,233.68) GND
        make_wire("w_d3_t", 175.26, 223.52, 175.26, 226.06),
        make_part(
            "Device:D_Schottky", "D3", "BAT54WS", 175.26, 229.87, 270,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) clamps U5A.IN- >= -0.15V when VDD=0V",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (172.00, 228.70), (172.00, 230.90), justify="right",
        ),
        make_wire("w_d3_g", 175.26, 233.68, 175.26, 236.22),
        make_gnd(15, 175.26, 236.22),

        # R13 (200k 0.1% 0603, horiz) feedback at (193.04, 233.68, rot=90): p1=(189.23,233.68), p2=(196.85,233.68)
        make_wire("w_r13_l1", 180.34, 223.52, 180.34, 233.68),
        make_wire("w_r13_l2", 180.34, 233.68, 189.23, 233.68),
        make_res(
            "R13", "200 k", 193.04, 233.68, 90, "0603", "RT0603BRD07200KL",
            "200 kohm 0.1% 25ppm 0603 TP3 inverter feedback resistor (G = -1.000)",
            (193.04, 236.20), (193.04, 238.20), justify="",
        ),
        make_wire("w_r13_r1", 196.85, 233.68, 203.20, 233.68),
        make_wire("w_r13_r2", 203.20, 233.68, 203.20, 220.98),
        make_junc("j_tp3inv", 203.20, 220.98),
        make_wire("w_u5a_o1", 200.66, 220.98, 203.20, 220.98),
        make_wire("w_u5a_o2", 203.20, 220.98, 208.28, 220.98),
        make_label("l_tp3inv", "V_TP3_INV", 208.28, 220.98),

        # U5B (Unit 2, Fast VGG_MID disconnect detector) at (259.08, 226.06):
        # 5(+)=(251.46,223.52), 6(-)=(251.46,228.60), 7(OUT)=(266.70,226.06)
        make_part(
            "Amplifier_Operational:LM358", "U5", "LM358BDR", 259.08, 226.06, 0,
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", lm358b_ds,
            "Dual single-supply op-amp 3-36V (U5A TP3 inverter, U5B fast VGG_MID detector)",
            "Texas Instruments", "LM358BDR", ["5", "6", "7"],
            (259.08, 218.00), (259.08, 220.00), unit=2, uid_key="U5_u2",
        ),
        # R8 (100k) & R9 (100k) -> V_MID_REF = 1.250V -> U5B.5(+)
        make_wire("w_r8_t", 223.52, 210.82, 223.52, 213.36),
        make_label("l_vref_r8", "V_REF", 223.52, 210.82),
        make_res(
            "R8", "100 k", 223.52, 217.17, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 U5B reference divider top (V_MID_REF=1.250V)",
            (220.98, 216.00), (220.98, 218.00), justify="right",
        ),
        make_wire("w_r8_m", 223.52, 220.98, 223.52, 223.52),
        make_junc("j_vmidref", 223.52, 223.52),
        make_wire("w_vmidref", 223.52, 223.52, 251.46, 223.52),
        make_label("l_vmidref", "V_MID_REF", 231.14, 223.52),
        make_wire("w_r9_t", 223.52, 223.52, 223.52, 226.06),
        make_res(
            "R9", "100 k", 223.52, 229.87, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 U5B reference divider bottom",
            (220.98, 228.70), (220.98, 230.70), justify="right",
        ),
        make_wire("w_r9_g", 223.52, 233.68, 223.52, 238.76),
        make_gnd(16, 223.52, 238.76),

        # R19 (100k to V_REF), R20 (150k to VGG_MID), D7 (BAT54WS clamp) -> V_MSNS -> U5B.6(-)
        make_wire("w_r19_t", 236.22, 210.82, 236.22, 213.36),
        make_label("l_vref_r19", "V_REF", 236.22, 210.82),
        make_res(
            "R19", "100 k", 236.22, 217.17, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 VGG_MID fast-disconnect pull-up to V_REF",
            (238.76, 216.00), (238.76, 218.00), justify="left",
        ),
        make_wire("w_r19_b", 236.22, 220.98, 236.22, 228.60),
        make_junc("j_vmsns1", 236.22, 228.60),
        make_wire("w_vmsns1", 236.22, 228.60, 246.38, 228.60),
        make_junc("j_vmsns_d7", 246.38, 228.60),
        make_wire("w_vmsns2", 246.38, 228.60, 251.46, 228.60),
        make_label("l_vmsns", "V_MSNS", 237.49, 228.60),
        make_wire("w_r20_t", 236.22, 228.60, 236.22, 231.14),
        make_res(
            "R20", "150 k", 236.22, 234.95, 0, "0603", "RC0603FR-07150KL",
            "150 kohm 0.1W 1% 0603 VGG_MID sense leg (trips at VGG_MID > -0.625V)",
            (238.76, 233.70), (238.76, 235.70), justify="left",
        ),
        make_wire("w_r20_b", 236.22, 238.76, 236.22, 241.30),
        make_label("l_vmid_r20", "VGG_MID", 236.22, 241.30),

        # D7 (BAT54WS, rot=270) at (246.38, 234.95): 1(K)=(246.38,231.14) V_MSNS, 2(A)=(246.38,238.76) GND
        make_wire("w_d7_t", 246.38, 228.60, 246.38, 231.14),
        make_part(
            "Device:D_Schottky", "D7", "BAT54WS", 246.38, 234.95, 270,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) clamps U5B.IN- >= -0.15V when VDD=0V",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (249.20, 233.70), (249.20, 235.90), justify="left",
        ),
        make_wire("w_d7_g", 246.38, 238.76, 246.38, 241.30),
        make_gnd(17, 246.38, 241.30),

        # D5 (BAT54WS, rot=0) at (271.78, 226.06): 1(K)=(267.97,226.06) U5B_OUT, 2(A)=(275.59,226.06) EN_START
        make_wire("w_u5b_o", 266.70, 226.06, 267.97, 226.06),
        make_part(
            "Device:D_Schottky", "D5", "BAT54WS", 271.78, 226.06, 0,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) wired-OR steering diode from U5B to EN_START",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (271.78, 221.70), (271.78, 223.60), justify="",
        ),
        make_wire("w_d5_en", 275.59, 226.06, 279.40, 226.06),
        make_label("l_enstart_d5", "EN_START", 279.40, 226.06),

        # ======================================================================
        # BLOCK 5 (Right, X=286..408, Y=170..248 — STRICTLY ABOVE A3 TITLE BLOCK Y>=255!):
        #   U2A (TLV1832 TP3 Start/Run + Q5), U2B (TLV1832 65ns OVP -> EN_FAST),
        #   EN_START (R15/R16/C17) -> R21(1k) -> EN_FAST -> Q3(2N7002)
        # ======================================================================
        make_text("sub_b5", "5) U2A/B (TLV1832 65ns): TP3 Start/Run + 5.25V OVP; R21 split -> Q3(2N7002)", 286.0, 170.0, 1.10, True),

        # U2A (Unit 1) at (337.82, 187.96): 3(+)=(330.20,185.42) V_TP3_INV, 2(-)=(330.20,190.50) V_TH, 1(OUT)=(345.44,187.96) EN_START
        make_part(
            "RevA:TLV1832", "U2", "TLV1832DGKR", 337.82, 187.96, 0,
            "Package_SO:VSSOP-8_3x3mm_P0.65mm", tlv1832_ds,
            "Dual 40V push-pull comparator, high impedance during POR (DGK-8)",
            "Texas Instruments", "TLV1832DGKR", ["1", "2", "3"],
            (337.82, 179.80), (337.82, 181.80), unit=1, uid_key="U2_u1",
        ),
        make_wire("w_u2a_p", 322.58, 185.42, 330.20, 185.42),
        make_label("l_tp3inv_u2a", "V_TP3_INV", 322.58, 185.42, justify="right bottom"),

        # Dynamic V_TH network: R6 (20.0k 0.1%), R7 (56.0k 0.1%), R18 (3.6k 1%) + Q5 (2N7002 driven by VDD_5V!)
        make_wire("w_r6_t", 297.18, 176.53, 297.18, 179.07),
        make_label("l_vref_r6", "V_REF", 297.18, 176.53),
        make_res(
            "R6", "20.0 k", 297.18, 182.88, 0, "0603", "RT0603BRD0720KL",
            "20.0 kohm 0.1% 25ppm 0603 TP3 threshold top divider",
            (294.64, 181.60), (294.64, 183.60), justify="right",
        ),
        make_wire("w_vth1", 297.18, 186.69, 297.18, 190.50),
        make_junc("j_vth_r7", 297.18, 190.50),
        make_wire("w_vth2", 297.18, 190.50, 314.96, 190.50),
        make_junc("j_vth_r18", 314.96, 190.50),
        make_wire("w_vth3", 314.96, 190.50, 330.20, 190.50),
        make_label("l_vth", "V_TH", 320.04, 190.50),

        make_wire("w_r7_t", 297.18, 190.50, 297.18, 193.04),
        make_res(
            "R7", "56.0 k", 297.18, 196.85, 0, "0603", "RT0603BRD0756KL",
            "56.0 kohm 0.1% 25ppm 0603 startup pinch-off leg (V_TH_ARM=1.842V)",
            (294.64, 195.60), (294.64, 197.60), justify="right",
        ),
        make_wire("w_r7_g", 297.18, 200.66, 297.18, 208.28),
        make_gnd(18, 297.18, 208.28),

        make_wire("w_r18_t", 314.96, 190.50, 314.96, 191.77),
        make_res(
            "R18", "3.6 k", 314.96, 195.58, 0, "0603", "RC0603FR-073K6L",
            "3.6 kohm 0.1W 1% 0603 run-mode leg switched by Q5 (V_TH_RUN=0.362V)",
            (317.50, 194.30), (317.50, 196.30), justify="left",
        ),
        # Q5 (2N7002, rot=0) at (312.42, 205.74): 3(D)=(314.96,200.66), 2(S)=(314.96,210.82), 1(G)=(307.34,205.74)
        make_wire("w_r18_q5d", 314.96, 199.39, 314.96, 200.66),
        make_part(
            "Transistor_FET:2N7002", "Q5", "2N7002", 312.42, 205.74, 0,
            "Package_TO_SOT_SMD:SOT-23", n2n7002_ds,
            "N-MOSFET 60V (SOT-23) driven by TP1/VDD_5V to switch Start(-1.84V) <-> Run(-0.36V)",
            "onsemi", "2N7002LT1G", ["1", "2", "3"],
            (317.50, 204.20), (317.50, 206.40), justify="left",
        ),
        make_wire("w_q5_g", 304.80, 205.74, 307.34, 205.74),
        make_label("l_vdd5_q5", "VDD_5V", 304.80, 205.74, justify="right bottom"),
        make_wire("w_q5_s", 314.96, 210.82, 314.96, 213.36),
        make_gnd(19, 314.96, 213.36),

        # U2B (Unit 2, Precision High-Speed 5.250V OVP) at (337.82, 231.14):
        # 5(+)=(330.20,228.60) V_REF, 6(-)=(330.20,233.68) V_OVS, 7(OUT)=(345.44,231.14) -> EN_FAST direct!
        make_part(
            "RevA:TLV1832", "U2", "TLV1832DGKR", 337.82, 231.14, 0,
            "Package_SO:VSSOP-8_3x3mm_P0.65mm", tlv1832_ds,
            "Dual 40V push-pull comparator, high impedance during POR (DGK-8)",
            "Texas Instruments", "TLV1832DGKR", ["5", "6", "7"],
            (337.82, 223.00), (337.82, 225.00), unit=2, uid_key="U2_u2",
        ),
        make_wire("w_u2b_p", 320.04, 228.60, 330.20, 228.60),
        make_label("l_vref_u2b", "V_REF", 320.04, 228.60, justify="right bottom"),
        make_wire("w_u2b_o", 345.44, 231.14, 349.25, 231.14),
        make_wire("w_u2b_o2",349.25,231.14,353.06,231.14),
        make_part("Device:D_Schottky", "D11", "BAT54WS", 356.87, 231.14, 0,
            "Diode_SMD:D_SOD-323", bat54_ds, "OVP gate discharge; cathode at U2B output",
            "Diodes Incorporated", "BAT54WS-7-F", ["1","2"], (356.87,226.78),(356.87,228.68),justify=""),
        make_wire("w_d11_gate", 360.68, 231.14, 368.30, 231.14),
        make_label("l_enfast_u2b", "EN_FAST", 368.30, 231.14),
        make_wire("w_r27_top", 349.25,233.68,349.25,236.22),
        make_label("l_r27_arm","ARM_DRV",349.25,233.68,justify="right bottom"),
        make_res("R27","2.2 k",349.25,240.03,0,"0603","RC0603FR-072K2L",
                 "ARM_DRV pull-down; D12 inhibits enable while U2A is high impedance",
                 (351.79,238.80),(351.79,240.80)),
        make_wire("w_r27_g",349.25,243.84,349.25,246.38),
        make_gnd(71,349.25,246.38),
        make_label("l_ovp_raw", "OVP_DRV", 353.06, 231.14, justify="right bottom"),

        # R10 (11.0k 0.1% 25ppm, horiz) + C18 (100pF C0G across R10) + R11 (10.0k 0.1% 25ppm, vert)
        make_wire("w_r10_in", 294.64, 233.68, 297.18, 233.68),
        make_junc("j_c18_l", 297.18, 233.68),
        make_label("l_vbus_r10", "VDD_BUS", 294.64, 233.68, justify="right bottom"),
        make_wire("w_r10_in2", 297.18, 233.68, 299.72, 233.68),
        make_res(
            "R10", "11.0 k", 303.53, 233.68, 90, "0603", "RT0603BRD0711KL",
            "11.0 kohm 0.1% 25ppm 0603 OVP top divider (5.250V nom, 5.20..5.30V @ 0..70C)",
            (303.53, 236.60), (303.53, 238.60), justify="",
        ),
        make_wire("w_c18_l", 297.18, 233.68, 297.18, 226.06),
        make_wire("w_c18_l2", 297.18, 226.06, 299.72, 226.06),
        make_part(
            "Device:C", "C18", "100 pF", 303.53, 226.06, 90,
            "Capacitor_SMD:C_0603_1608Metric", c100p_ds,
            "100 pF 50V C0G 0603 OVP fast-slew feedforward cap across R10",
            "Murata", "GRM1885C1H101JA01D", ["1", "2"],
            (303.53, 221.20), (303.53, 223.20), justify="",
        ),
        make_wire("w_c18_r1", 307.34, 226.06, 309.88, 226.06),
        make_wire("w_c18_r2", 309.88, 226.06, 309.88, 233.68),
        make_wire("w_vovs1", 307.34, 233.68, 309.88, 233.68),
        make_junc("j_vovs_c18", 309.88, 233.68),
        make_wire("w_vovs2", 309.88, 233.68, 314.96, 233.68),
        make_junc("j_vovs_r11", 314.96, 233.68),
        make_wire("w_vovs3", 314.96, 233.68, 330.20, 233.68),
        make_label("l_vovs", "V_OVS", 317.50, 233.68),

        make_wire("w_r11_t", 314.96, 233.68, 314.96, 236.22),
        make_res(
            "R11", "10.0 k", 314.96, 240.03, 0, "0603", "RT0603BRD0710KL",
            "10.0 kohm 0.1% 25ppm 0603 OVP bottom divider",
            (317.50, 238.80), (317.50, 240.80), justify="left",
        ),
        make_wire("w_r11_g", 314.96, 243.84, 314.96, 246.38),
        make_gnd(20, 314.96, 246.38),

        # EN_START sums R15, R16, C17 and D5/D12; R21 isolates EN_FAST at D11 and Q3.
        make_wire("w_u2a_o", 345.44, 187.96, 353.06, 187.96),
        make_label("l_arm_u2a", "ARM_DRV", 353.06, 187.96, justify="right bottom"),
        make_part("Device:D_Schottky","D12","BAT54XV2T1G",356.87,187.96,0,
                  "Diode_SMD:D_SOD-523","https://www.onsemi.com/download/data-sheet/pdf/bat54xv2t1-d.pdf",
                  "Active-low bias interlock clamp, cathode at U2A output","onsemi","BAT54XV2T1G",["1","2"],
                  (356.87,183.50),(356.87,185.40),justify=""),
        make_wire("w_d12_en",360.68,187.96,369.57,187.96),
        make_label("l_d12_en","EN_START",369.57,187.96),
        make_wire("w_en1", 353.06, 208.28, 360.68, 208.28),
        make_junc("j_en_div", 360.68, 208.28),
        make_wire("w_en2", 360.68, 208.28, 373.38, 208.28),
        make_junc("j_en_c17", 373.38, 208.28),
        make_wire("w_en3", 373.38, 208.28, 378.46, 208.28),
        make_label("l_enstart", "EN_START", 353.06, 208.28),

        # R15 sources EN_START from OVP_DRV.
        make_wire("w_r15_t", 360.68, 193.04, 360.68, 195.58),
        make_label("l_vbus_r15", "OVP_DRV", 360.68, 193.04),
        make_res(
            "R15", "22 k", 360.68, 199.39, 0, "0603", "RC0603FR-0722KL",
            "22 kohm 1% enable feed from U2B only",
            (363.22, 198.20), (363.22, 200.20), justify="left",
        ),
        make_wire("w_r15_b", 360.68, 203.20, 360.68, 208.28),

        # R16 (100k) pulls EN_START down when its drive is high impedance.
        make_wire("w_r16_t", 360.68, 208.28, 360.68, 213.36),
        make_res(
            "R16", "100 k", 360.68, 217.17, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 1% EN_START pull-down during comparator POR",
            (363.22, 216.00), (363.22, 218.00), justify="left",
        ),
        make_wire("w_r16_g", 360.68, 220.98, 360.68, 226.06),

        # C17 (22nF 50V 0603) startup blanking cap on EN_START (bypassed by U2B via R21!)
        make_wire("w_c17_t", 373.38, 208.28, 373.38, 213.36),
        make_part(
            "Device:C", "C17", "22 nF", 373.38, 217.17, 0,
            "Capacitor_SMD:C_0603_1608Metric", c22n_ds,
            "22 nF 50V X7R enable filter",
            "Murata", "GRM188R71H223KA01D", ["1", "2"],
            (375.92, 216.00), (375.92, 218.00), justify="left",
        ),
        make_wire("w_c17_g", 373.38, 220.98, 373.38, 226.06),

        # R21 (1.0k 0603, horiz) isolates C17 from U2B fast OVP output! p1=(378.46,208.28), p2=(386.08,208.28)
        make_res(
            "R21", "1.0 k", 382.27, 208.28, 90, "0603", "RC0603FR-071KL",
            "1.0 kohm 0.1W 1% 0603 isolates C17 from D11 fast OVP discharge path",
            (382.27, 203.90), (382.27, 205.80), justify="",
        ),
        make_wire("w_enfast_q3", 386.08, 208.28, 393.70, 208.28),
        make_label("l_enfast_q3", "EN_FAST", 388.62, 208.28),

        # Q3 (2N7002, rot=0) at (398.78, 208.28): 1(G)=(393.70,208.28), 3(D)=(401.32,203.20), 2(S)=(401.32,213.36)
        make_part(
            "Transistor_FET:2N7002", "Q3", "2N7002", 398.78, 208.28, 0,
            "Package_TO_SOT_SMD:SOT-23", n2n7002_ds,
            "N-MOSFET 60V (SOT-23, zero BJT storage delay) pulls V_DRV low when EN_FAST is high",
            "onsemi", "2N7002LT1G", ["1", "2", "3"],
            (395.50, 216.20), (395.50, 218.20), justify="right",
        ),
        make_wire("w_q3_c", 401.32, 203.20, 401.32, 195.58),
        make_label("l_vdrv_q3", "V_DRV", 401.32, 195.58, justify="right bottom"),
        make_wire("w_q3_e", 401.32, 213.36, 401.32, 226.06),
        make_wire("w_q3g1", 360.68, 226.06, 373.38, 226.06),
        make_junc("j_q3g_c17", 373.38, 226.06),
        make_wire("w_q3g2", 373.38, 226.06, 401.32, 226.06),
        make_wire("w_q3g_dn", 373.38, 226.06, 373.38, 229.87),
        make_gnd(21, 373.38, 229.87),

        # ======================================================================
        # BLOCK 6 (Bottom-Left, X=23..282, Y=248..286 — STRICTLY LEFT OF A3 TITLE BLOCK X>=290!):
        #   Fault-Only Negative TP3 Clamp (U6=LM2776DBVR; 100% OFF when TP1=+5V via Q6=2N7002!)
        # ======================================================================
        make_text("sub_b6", "6) Fault-only negative TP3 clamp (U6=LM2776; Q6 forces 1uA OFF when TP1=+5V, pulls TP3=-0.37V in fault)", 23.0, 249.5, 1.10, True),

        # D8 (BAT54WS, rot=180) VGG_IN -> V_CP_RAW: 2(A)=(38.10,256.54), 1(K)=(45.72,256.54)
        make_wire("w_d8_in", 30.48, 256.54, 38.10, 256.54),
        make_label("l_vggin_d8", "VGG_IN", 30.48, 256.54),
        make_part(
            "Device:D_Schottky", "D8", "BAT54WS", 41.91, 256.54, 180,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) OR-ing diode powers U6 from VGG_IN during +5V fault before VDD",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (41.91, 252.60), (41.91, 254.40), justify="",
        ),
        # D10 (BAT54WS, rot=180) VDD_BUS -> V_CP_RAW: 2(A)=(38.10,264.16), 1(K)=(45.72,264.16)
        make_wire("w_d10_in", 30.48, 264.16, 38.10, 264.16),
        make_label("l_vbus_d10", "VDD_BUS", 30.48, 264.16),
        make_part(
            "Device:D_Schottky", "D10", "BAT54WS", 41.91, 264.16, 180,
            "Diode_SMD:D_SOD-323", bat54_ds,
            "30V 200mA Schottky (SOD-323) OR-ing diode powers U6 from VDD_BUS during fault",
            "Diodes Incorporated", "BAT54WS-7-F", ["1", "2"],
            (41.91, 266.80), (41.91, 268.60), justify="",
        ),
        make_wire("w_cpraw_v", 45.72, 256.54, 45.72, 264.16),
        make_junc("j_cpraw", 45.72, 256.54),
        make_wire("w_cpraw_h", 45.72, 256.54, 50.80, 256.54),
        make_label("l_cpraw", "V_CP_RAW", 46.99, 256.54),

        # R22 (1.0k 0805 0.125W, horiz) at (54.61, 256.54, rot=90): p1=(50.80,256.54), p2=(58.42,256.54)
        make_res(
            "R22", "1.0 k", 54.61, 256.54, 90, "0805", "RC0805FR-071KL",
            "1.0 kohm 0.125W 1% 0805 U6 supply dropper (48.3mW @ +12V fault, 38.6% rated)",
            (54.61, 252.60), (54.61, 254.40), justify="",
        ),
        # V_CP_IN top rail: X=58.42 -> 63.50 (PWR_FLAG) -> 71.12 (Z1) -> 83.82 (C20) -> 96.52 (R24) -> 144.78 (U6.3 VIN)
        make_wire("w_cpin1", 58.42, 256.54, 63.50, 256.54),
        make_junc("j_cpin_flg", 63.50, 256.54),
        make_pwr_flag(5, 63.50, 256.54),
        make_label("l_cpin", "V_CP_IN", 64.77, 256.54),
        make_wire("w_cpin2", 63.50, 256.54, 71.12, 256.54),
        make_junc("j_cpin_z1", 71.12, 256.54),
        make_wire("w_cpin3", 71.12, 256.54, 83.82, 256.54),
        make_junc("j_cpin_c20", 83.82, 256.54),
        make_wire("w_cpin4", 83.82, 256.54, 96.52, 256.54),
        make_junc("j_cpin_r24", 96.52, 256.54),
        make_wire("w_cpin5", 96.52, 256.54, 144.78, 256.54),
        make_wire("w_cpin_u6", 144.78, 256.54, 144.78, 259.08),

        # Z1 (BZT52C4V7-7-F, 4.7V 500mW Zener, rot=270) at (71.12, 266.70): 1(K)=(71.12,262.89), 2(A)=(71.12,270.51)
        make_wire("w_z1_t", 71.12, 256.54, 71.12, 262.89),
        make_part(
            "Device:D_Zener", "Z1", "BZT52C4V7", 71.12, 266.70, 270,
            "Diode_SMD:D_SOD-123", bzt4v7_ds,
            "4.7V 500mW Zener (SOD-123) clamps U6 VIN <= 4.75V during +12V continuous fault",
            "Diodes Incorporated", "BZT52C4V7-7-F", ["1", "2"],
            (68.20, 265.50), (68.20, 267.50), justify="right",
        ),
        make_wire("w_z1_g", 71.12, 270.51, 71.12, 276.86),

        # C20 (1.0 uF 25V X7R 0603) at (83.82, 266.70): p1=(83.82,262.89), p2=(83.82,270.51)
        make_wire("w_c20_t", 83.82, 256.54, 83.82, 262.89),
        make_part(
            "Device:C", "C20", "1.0 uF", 83.82, 266.70, 0,
            "Capacitor_SMD:C_0603_1608Metric", c1u_ds,
            "1.0 uF 25V X7R 0603 MLCC U6 (LM2776) input bypass capacitor",
            "Murata", "GRM188R71E105KA12D", ["1", "2"],
            (86.36, 265.50), (86.36, 267.50), justify="left",
        ),
        make_wire("w_c20_g", 83.82, 270.51, 83.82, 276.86),

        # R24 (100k 0603, vert) at (96.52, 260.35, rot=0): p1=(96.52,256.54), p2=(96.52,264.16) U6_EN
        make_res(
            "R24", "100 k", 96.52, 260.35, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 U6.EN pull-up (enables U6 only when Q6 is OFF / TP1=0V)",
            (99.06, 259.20), (99.06, 261.20), justify="left",
        ),
        make_wire("w_u6en1", 96.52, 264.16, 114.30, 264.16),
        make_junc("j_u6en_q6", 114.30, 264.16),
        make_wire("w_u6en2", 114.30, 264.16, 134.62, 264.16),
        make_label("l_u6en", "U6_EN", 116.84, 264.16),

        # Q6 (2N7002, rot=0) at (111.76, 269.24): 3(D)=(114.30,264.16) U6_EN, 2(S)=(114.30,274.32) GND, 1(G)=(106.68,269.24) VDD_5V
        make_part(
            "Transistor_FET:2N7002", "Q6", "2N7002", 111.76, 269.24, 0,
            "Package_TO_SOT_SMD:SOT-23", n2n7002_ds,
            "N-MOSFET 60V (SOT-23) pulls U6.EN=0V whenever TP1=+5V -> zero switching noise in RF run",
            "onsemi", "2N7002LT1G", ["1", "2", "3"],
            (108.50, 273.00), (108.50, 275.00), justify="right",
        ),
        make_wire("w_q6_g", 101.60, 269.24, 106.68, 269.24),
        make_label("l_vdd5_q6", "VDD_5V", 101.60, 269.24, justify="right bottom"),
        make_wire("w_q6_s", 114.30, 274.32, 114.30, 276.86),

        # C21 (1.0 uF 25V X7R 0603) flying cap across U6.5(C1+) and U6.6(C1-) at (127.00, 270.51, rot=0):
        # p1=(127.00,266.70), p2=(127.00,274.32)
        make_part(
            "Device:C", "C21", "1.0 uF", 127.00, 270.51, 0,
            "Capacitor_SMD:C_0603_1608Metric", c1u_ds,
            "1.0 uF 25V X7R 0603 MLCC U6 (LM2776) flying charge-pump capacitor (C1+ to C1-)",
            "Murata", "GRM188R71E105KA12D", ["1", "2"],
            (124.46, 269.40), (124.46, 271.40), justify="right",
        ),
        make_wire("w_c21_p", 127.00, 266.70, 134.62, 266.70),
        make_wire("w_c21_n1", 127.00, 274.32, 132.08, 274.32),
        make_wire("w_c21_n2", 132.08, 274.32, 132.08, 271.78),
        make_wire("w_c21_n3", 132.08, 271.78, 134.62, 271.78),

        # U6 (LM2776DBVR, SOT-23-6, rot=0) at (144.78, 266.70):
        # 3(VIN)=(144.78,259.08), 2(GND)=(144.78,276.86), 4(EN)=(134.62,264.16),
        # 5(C1+)=(134.62,266.70), 6(C1-)=(134.62,271.78), 1(VOUT)=(154.94,264.16)
        make_part(
            "Regulator_SwitchedCapacitor:LM2776", "U6", "LM2776DBVR", 144.78, 266.70, 0,
            "Package_TO_SOT_SMD:SOT-23-6", lm2776_ds,
            "2.7-5.5V 2MHz low-noise switched-cap inverter (1uA shutdown during RF run, -4.6V in fault)",
            "Texas Instruments", "LM2776DBVR", ["1", "2", "3", "4", "5", "6"],
            (147.32, 257.60), (147.32, 259.60), justify="left",
        ),

        # V_NEG rail from U6.1(154.94,264.16) -> C22(165.10) -> R25(177.80) -> R23(191.77) -> D9(205.74) -> VGG_ADJ
        make_wire("w_vneg1", 154.94, 264.16, 165.10, 264.16),
        make_junc("j_vneg_c22", 165.10, 264.16),
        make_label("l_vneg", "V_NEG", 156.21, 264.16),
        make_wire("w_vneg2", 165.10, 264.16, 177.80, 264.16),
        make_junc("j_vneg_r25", 177.80, 264.16),
        make_wire("w_vneg3", 177.80, 264.16, 187.96, 264.16),

        # C22 (1.0 uF 25V X7R 0603) at (165.10, 270.51): p1=(165.10,266.70), p2=(165.10,274.32)
        make_wire("w_c22_t", 165.10, 264.16, 165.10, 266.70),
        make_part(
            "Device:C", "C22", "1.0 uF", 165.10, 270.51, 0,
            "Capacitor_SMD:C_0603_1608Metric", c1u_ds,
            "1.0 uF 25V X7R 0603 MLCC U6 (LM2776) negative output filter capacitor",
            "Murata", "GRM188R71E105KA12D", ["1", "2"],
            (167.64, 269.40), (167.64, 271.40), justify="left",
        ),
        make_wire("w_c22_g", 165.10, 274.32, 165.10, 276.86),

        # R25 (100k 0603, vert) at (177.80, 270.51): p1=(177.80,266.70), p2=(177.80,274.32)
        make_wire("w_r25_t", 177.80, 264.16, 177.80, 266.70),
        make_res(
            "R25", "100 k", 177.80, 270.51, 0, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 V_NEG bleed resistor (returns V_NEG to 0V when U6 shuts down)",
            (180.34, 269.40), (180.34, 271.40), justify="left",
        ),
        make_wire("w_r25_g", 177.80, 274.32, 177.80, 276.86),

        # R23 (100k 0603, horiz) at (191.77, 264.16, rot=90): p1=(187.96,264.16) V_NEG, p2=(195.58,264.16) D9_K
        make_res(
            "R23", "100 k", 191.77, 264.16, 90, "0603", "RC0603FR-07100KL",
            "100 kohm 0.1W 1% 0603 sets ~-39uA fault pull-down -> TP3=-0.37V against R2=10k",
            (191.77, 259.60), (191.77, 261.60), justify="",
        ),
        make_wire("w_d9k", 195.58, 264.16, 203.20, 264.16),
        make_label("l_d9k", "D9_K", 199.39, 264.16),

        # D9 (BAV116W-7-F, Device:D, rot=0) at (207.01, 264.16): 1(K)=(203.20,264.16) D9_K, 2(A)=(210.82,264.16) VGG_ADJ
        make_part(
            "Device:D", "D9", "BAV116W", 207.01, 264.16, 0,
            "Diode_SMD:D_SOD-123", bav116_ds,
            "130V 215mA ultra-low-leakage diode (SOD-123) pulls TP3=-0.37V in fault, isolated in run",
            "Diodes Incorporated", "BAV116W-7-F", ["1", "2"],
            (207.01, 259.60), (207.01, 261.60), justify="",
        ),
        make_wire("w_d9a", 210.82, 264.16, 220.98, 264.16),
        make_label("l_vadj_d9", "VGG_ADJ", 220.98, 264.16),

        # Block 6 common GND bar at Y=276.86
        make_wire("w_b6g1", 71.12, 276.86, 83.82, 276.86),
        make_junc("j_b6g_c20", 83.82, 276.86),
        make_wire("w_b6g2", 83.82, 276.86, 114.30, 276.86),
        make_junc("j_b6g_q6", 114.30, 276.86),
        make_wire("w_b6g3", 114.30, 276.86, 144.78, 276.86),
        make_junc("j_b6g_u6", 144.78, 276.86),
        make_wire("w_b6g4", 144.78, 276.86, 165.10, 276.86),
        make_junc("j_b6g_c22", 165.10, 276.86),
        make_wire("w_b6g5", 165.10, 276.86, 177.80, 276.86),
        make_wire("w_b6g_dn", 144.78, 276.86, 144.78, 279.40),
        make_gnd(22, 144.78, 279.40),

        # Compact Rev B4 Engineering Summary Notes (right of D9 at X=224..285 & bottom X=23..282, clear of A3 title block!)
        make_text("n_b3_1", "Rev B4: U2B drives R15 and sinks Q3 via D11 on OVP. U2A and R27 inhibit enable via D12 until gate bias is valid. TP1 peak target 5.40 V.", 278.0, 54.0, 1.05, True),
        make_text("n_b3_2", "U1 first power: verify dummy-load current transients first. Set bench CC using verified positive error. See Rev B4 card.", 278.0, 59.0, 1.05, False),
    ]

    sch = sch[:i0] + "\n".join(items) + "\n" + sch[i1:]
    SCH_PATH.write_text(sch, encoding="utf-8", newline="\n")
    print(f"Wrote Rev B4 schematic cleanly: {SCH_PATH} (baseline: {baseline_path})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Generate HMC634LC4 Rev B4 schematic from archived Rev A baseline.")
    ap.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="Path to baseline Rev A .kicad_sch")
    args = ap.parse_args()
    build(args.baseline)
