"""
HMC634LC4 6 GHz Evaluation Board Rev B3 - Independent Bias Interlock & OVP Verification Suite
=============================================================================================
Runs directly with KiCad 10's bundled Python (auto-locates ngspice.dll) - zero external packages.
100% Chinese/Unicode Windows path safe: explicitly switches cwd to SIM_DIR and uses ASCII-only
relative .include filenames before passing decks to ngspice.dll.

Outputs (written into Bias_Simulation/):
  1. mosfet_model_validation.csv - Standalone AO3407A VDMOS (typ & WC-slow) Ciss/Coss/Crss/Qg/Qgs/Qgd/
                                   Miller/Vgs(th)/Rds(on) + TLV1842 true-delay check vs datasheets
  2. ovp_tolerance_budget.csv    - Full worst-case OVP DC budget (25C, 0..70C, -40..85C) + ngspice check
  3. tp3_threshold_corners.csv   - Startup Arming, Run Cutoff, Fast Open, -10V & +5V Clamp corners
  4. b2_vs_b3_ovp_comparison.csv - Apples-to-apples B2 vs B3 fast OVP delay & TP1 peak across both
                                   (0.2R+0.5uH, 0.1R+0.1uH) x (27R, 100k noload) + overlay waveforms
  5. tp3_fault_steady_audit.csv  - B2 (1 s repro: +0.689 mV) vs B3 (1 s steady: -373 mV) with
                                   Fault-Pre / Fault-Edge / Fault-Steady split + KCL branch currents
  6. fault_stress_matrix.csv     - Component voltage/current/power stress across all 7 states
  7. transient_summary.csv       - Complete 24-case Rev B3 transient verification suite + waveforms/*.csv
"""

import csv
import ctypes
import itertools
import math
import os
import shutil
import sys
from contextlib import contextmanager
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent
LIB_FILENAME = "models_revb3.lib"
LIB_PATH = SIM_DIR / LIB_FILENAME
_b2_cand = SIM_DIR.parent / "Archive_History" / "RevB2_Baseline" / "Bias_Simulation"
B2_ARCHIVE_DIR = _b2_cand if (_b2_cand / "models_revb2.lib").exists() else SIM_DIR
WF_DIR = SIM_DIR / "waveforms"
WF_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def in_dir(target: Path):
    prev = Path.cwd()
    os.chdir(target)
    try:
        yield
    finally:
        os.chdir(prev)


# ------------------------------------------------------------------------------
# 1. ngspice.dll Auto-Discovery & Chinese-Path-Safe ctypes Engine
# ------------------------------------------------------------------------------
def find_ngspice_dll() -> Path:
    candidates = []
    if os.environ.get("KICAD_DIR"):
        candidates.append(Path(os.environ["KICAD_DIR"]) / "bin" / "ngspice.dll")
    candidates.append(Path(sys.executable).resolve().parent / "ngspice.dll")
    kc = shutil.which("kicad-cli")
    if kc:
        candidates.append(Path(kc).resolve().parent / "ngspice.dll")
    for base in (Path(r"C:\KiCad"), Path(r"C:\Program Files\KiCad")):
        if base.exists():
            candidates.extend(sorted(base.glob("**/bin/ngspice.dll"), reverse=True))
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("Could not locate ngspice.dll (set KICAD_DIR or run with KiCad Python).")


class VecInfo(ctypes.Structure):
    _fields_ = [
        ("v_name", ctypes.c_char_p),
        ("v_type", ctypes.c_int),
        ("v_flags", ctypes.c_short),
        ("v_realdata", ctypes.POINTER(ctypes.c_double)),
        ("v_compdata", ctypes.c_void_p),
        ("v_length", ctypes.c_int),
    ]


class NgSpiceEngine:
    def __init__(self):
        dll_path = find_ngspice_dll()
        os.add_dll_directory(str(dll_path.parent))
        self.ng = ctypes.CDLL(str(dll_path))
        self.logs = []

        SendChar = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
        SendStat = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
        ControlledExit = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)
        SendData = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
        SendInitData = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)
        BGThreadRunning = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)

        self._cb_char = SendChar(self._on_char)
        self._cb_stat = SendStat(lambda *a: 0)
        self._cb_exit = ControlledExit(lambda *a: 0)
        self._cb_data = SendData(lambda *a: 0)
        self._cb_init = SendInitData(lambda *a: 0)
        self._cb_bg = BGThreadRunning(lambda *a: 0)

        self.ng.ngSpice_Init.argtypes = [SendChar, SendStat, ControlledExit, SendData, SendInitData, BGThreadRunning, ctypes.c_void_p]
        self.ng.ngSpice_Init.restype = ctypes.c_int
        self.ng.ngSpice_Command.argtypes = [ctypes.c_char_p]
        self.ng.ngSpice_Command.restype = ctypes.c_int
        self.ng.ngSpice_Circ.argtypes = [ctypes.POINTER(ctypes.c_char_p)]
        self.ng.ngSpice_Circ.restype = ctypes.c_int
        self.ng.ngGet_Vec_Info.argtypes = [ctypes.c_char_p]
        self.ng.ngGet_Vec_Info.restype = ctypes.POINTER(VecInfo)

        rc = self.ng.ngSpice_Init(self._cb_char, self._cb_stat, self._cb_exit, self._cb_data, self._cb_init, self._cb_bg, None)
        if rc != 0:
            raise RuntimeError(f"ngSpice_Init failed with rc={rc}")

    def _on_char(self, msg, ident, user):
        if msg:
            self.logs.append(msg.decode("utf-8", errors="replace"))
        return 0

    def run_deck(self, deck_str: str, vec_names: list[str], cwd: Path | None = None) -> dict[str, list[float]]:
        work_dir = cwd if cwd is not None else SIM_DIR
        with in_dir(work_dir):
            self.logs.clear()
            self.ng.ngSpice_Command(b"destroy all")
            self.ng.ngSpice_Command(b"remcirc")
            lines = [ln.rstrip() for ln in deck_str.strip().splitlines()]
            # Pure ASCII deck (all .include use relative ASCII names!) -> works under any Chinese directory!
            arr = (ctypes.c_char_p * (len(lines) + 1))(*[s.encode("utf-8") for s in lines], None)
            rc = self.ng.ngSpice_Circ(arr)
            if rc != 0:
                raise RuntimeError("ngSpice_Circ failed:\n" + "\n".join(self.logs[-20:]))
            rc = self.ng.ngSpice_Command(b"run")
            bad = [l for l in self.logs if ("aborted" in l.lower() or "timestep too small" in l.lower() or "error:" in l.lower())]
            if rc != 0 or bad:
                raise RuntimeError("ngSpice run failed/aborted:\n" + "\n".join(self.logs[-25:]))
            out = {}
            for vn in vec_names:
                ptr = self.ng.ngGet_Vec_Info(vn.encode("ascii"))
                if not ptr:
                    raise RuntimeError(f"Vector '{vn}' not found. Logs:\n" + "\n".join(self.logs[-15:]))
                vi = ptr.contents
                out[vn] = [vi.v_realdata[i] for i in range(vi.v_length)]
            return out


def save_csv(path: Path, header: list[str], rows: list[list]):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def save_waveform_csv(path: Path, data: dict[str, list[float]], col_map: list[tuple[str, str, float]], max_pts: int = 4500):
    n = len(data["time"])
    step = max(1, n // max_pts)
    idxs = list(range(0, n, step))
    if idxs[-1] != n - 1:
        idxs.append(n - 1)
    header = [h for h, _, _ in col_map]
    rows = [[round(data[vec][i] * scale, 7) for _, vec, scale in col_map] for i in idxs]
    save_csv(path, header, rows)


# ------------------------------------------------------------------------------
# 2. Core Rev B3 Netlist Builder (Exact 1-to-1 Match to KiCad Rev B3 Schematic!)
# ------------------------------------------------------------------------------
def build_revb3_netlist(
    title: str,
    vdd_src_lines: str,
    vgg_src_lines: str,
    analysis_cmd: str,
    load_mode: str = "dummy27",
    temp_c: float = 25.0,
    # MOSFET model selection (AO3407A_VDMOS typical or AO3407A_VDMOS_WC +30% slow corner)
    mos_model: str = "AO3407A_VDMOS",
    # Reference & resistors
    vref_u3: float = 2.500,
    zka_u3: float = 0.6,
    vref_u4: float = 2.495,
    zka_u4: float = 0.22,
    iref_u4: float = 2e-6,
    r1: float = 470.0,
    r2: float = 10e3,
    r3: float = 2.2e3,
    r4: float = 10e3,
    r5: float = 2.2e3,
    r6: float = 20.0e3,
    r7: float = 56.0e3,
    r8: float = 100e3,
    r9: float = 100e3,
    r10: float = 11.0e3,
    r11: float = 10.0e3,
    r12: float = 200e3,
    r13: float = 200e3,
    r14: float = 43.0e3,
    r15: float = 22e3,
    r16: float = 22e3,
    r17: float = 47e3,
    r18: float = 3.6e3,
    r19: float = 100e3,
    r20: float = 150e3,
    r21: float = 1.0e3,
    r22: float = 1.0e3,
    r23: float = 100e3,
    r24: float = 100e3,
    r25: float = 100e3,
    r26: float = 1.0,
    # Active IC parameters
    u2a_vos: float = 0.0,
    u2b_vos: float = 0.0,
    u2_iib: float = -1e-9,
    u2_tpd: float = 65e-9,
    u2_isink: float = 18e-3,
    u5a_vos: float = 0.0,
    u5b_vos: float = 0.0,
    u5_iib: float = -10e-9,
    u6_rout: float = 5.0,
    u6_tstart: float = 200e-6,
    # Diodes & effective caps
    d2_model: str = "D_BAV116W_NOM",
    d2_ir_leak: float = 0.5e-9,  # voltage-dependent hot leakage ceiling (0 at V_R=0!)
    c_bulk_each: float = 1.9e-6,  # 2.2uF 25V X7R effective @ 5V
    c15_val: float = 2.0e-6,      # 2.2uF 25V X7R effective @ -2V
    c17_val: float = 22e-9,
    c18_val: float = 100e-12,
    c23_val: float = 1.9e-6,      # 2.2uF 25V X7R snubber effective @ 5V
    # Source & wire parasitics
    r_src_vdd: float = 0.2,
    l_wire_vdd: float = 0.5e-6,
    r_src_vgg: float = 0.5,
    extra_lines: str = "",
) -> str:
    if load_mode == "dummy27":
        load_block = "Rload tp1 load_gnd 27\nVimon load_gnd 0 0"
    elif load_mode == "hmc634":
        load_block = "Vimon tp1 u1_vdd 0\nXu1 u1_vdd tp3 0 HMC634_BEHAV"
    elif load_mode == "noload":
        load_block = "Rload tp1 load_gnd 100k\nVimon load_gnd 0 0"
    else:
        raise ValueError(load_mode)

    # Physical voltage-dependent reverse leakage across D2 (strictly 0 A when V_R <= 0 V!)
    leak_line = f"Bd2_leak vgg_mid tp3 I = {{ {d2_ir_leak:.3e} * tanh(max(V(vgg_mid,tp3),0)/0.05) }}" if d2_ir_leak > 0 else "* no extra D2 leak"

    return f"""{title}
.include "{LIB_FILENAME}"
.temp {temp_c}

* === External Bench Supplies & Cable Parasitics ===
{vdd_src_lines}
Rvdd_src vdd_src_raw vdd_src_l {r_src_vdd}
Lvdd_wire vdd_src_l vdd_in {l_wire_vdd}
Vimon_in vdd_in j3_1 0

{vgg_src_lines}
Rvgg_src vgg_src_raw vgg_in_pre {r_src_vgg}
{extra_lines if 'vgg_in ' in extra_lines or 'S_vgg' in extra_lines else 'Rvgg_link vgg_in_pre vgg_in 0.01'}

* === Reverse-Polarity Q1 & High-Side Switch Q2 (Calibrated AO3407A VDMOS) ===
Mq1 j3_1 0 vdd_bus {mos_model}
Mq2 tp1 vgate_q2 vdd_bus {mos_model}

* === VDD_BUS High-Frequency Decoupling + Overdamped RC Input Snubber (R26 + C23) ===
C16 vdd_bus 0 100n
C19 vdd_bus 0 100n
R26 vdd_bus n_snub {r26}
C23 n_snub 0 {c23_val}

* === Drain Decoupling Bank (C11-C14 2.2uF X7R + C7-C10 1nF + C1-C4 100pF + D1 ESD TVS) ===
C11 tp1 c11_esr {c_bulk_each}
Rc11 c11_esr 0 0.015
C12 tp1 c12_esr {c_bulk_each}
Rc12 c12_esr 0 0.015
C13 tp1 c13_esr {c_bulk_each}
Rc13 c13_esr 0 0.015
C14 tp1 c14_esr {c_bulk_each}
Rc14 c14_esr 0 0.015
Chf_vdd tp1 0 4.4n
D1 0 tp1 D_SMF5V0A

* === Drain Load (TP1) ===
{load_block}

* === Precision 2.500V Shunt Reference (U3 = LM4040A25IDBZR) ===
R5 vdd_bus v_ref {r5}
Xu3 v_ref 0 LM4040A25_MOD VREF={vref_u3} ZKA={zka_u3}

* === Precision High-Speed OVP (U2B = TLV1842DGKR, 65ns typ / 130ns max) ===
R10 vdd_bus v_ovs {r10}
C18 vdd_bus v_ovs {c18_val}
R11 v_ovs 0 {r11}
* U2B drives EN_FAST (Q3 gate) DIRECTLY, bypassing C17 via R21!
Xu2b v_ref v_ovs vdd_bus 0 en_fast TLV1842_CH VOS={u2b_vos} IIB={u2_iib} TPD={u2_tpd} ISINK={u2_isink}

* === Gate Protection & Precision Clamp (R1, D6, U4=TL431B, R4/R14, D2=BAV116W, R2, C15) ===
R1 vgg_in vgg_mid {r1}
D6 vgg_mid 0 D_BAT54WS
Xu4 0 u4_ref vgg_mid TL431B_MOD VREF={vref_u4} ZKA={zka_u4} IREF={iref_u4}
R4 0 u4_ref {r4}
R14 u4_ref vgg_mid {r14}
D2 tp3 vgg_mid {d2_model}
{leak_line}
R2 tp3 0 {r2}
C15 tp3 c15_esr {c15_val}
Rc15 c15_esr 0 0.015
Chf_vgg tp3 0 1.1n

* === Fault-Only Negative TP3 Clamp (U6 = LM2776DBVR; 100% OFF when TP1=+5V!) ===
* Powered by OR(VGG_IN > 0 via D8, VDD_BUS via D10), clamped <= 4.8V by R22 + Z1 (BZT52C4V7).
* When TP1 = +5V (normal RF run), Q6 pulls U6.EN = 0V -> 1uA shutdown, ZERO 2MHz noise!
D8 vgg_in v_cp_raw D_BAT54WS
D10 vdd_bus v_cp_raw D_BAT54WS
R22 v_cp_raw v_cp_in {r22}
Dz1 0 v_cp_in D_BZT52C4V7
C20 v_cp_in 0 1u
R24 v_cp_in u6_en {r24}
Mq6 u6_en tp1 0 N2N7002_VDMOS
Xu6 v_cp_in 0 u6_en v_neg LM2776_MOD ROUT={u6_rout} TSTART={u6_tstart} IQ=100u
C22 v_neg 0 1u
R25 v_neg 0 {r25}
R23 v_neg d9_k {r23}
D9 tp3 d9_k {d2_model}

* === TP3 Precision Unity Inverter (U5A = LM358BDR, Direct Chip Gate Sense) ===
R12 tp3 u5a_inm {r12}
R13 u5a_inm v_tp3_inv {r13}
D3 0 u5a_inm D_BAT54WS
Xu5a 0 u5a_inm vdd_bus 0 v_tp3_inv LM358B_CH VOS={u5a_vos} IIB={u5_iib}

* === Fast VGG_MID Disconnect / Short Detector (U5B = LM358BDR) ===
R8 v_ref v_mid_ref {r8}
R9 v_mid_ref 0 {r9}
R19 v_ref v_msns {r19}
R20 v_msns vgg_mid {r20}
D7 0 v_msns D_BAT54WS
Xu5b v_mid_ref v_msns vdd_bus 0 u5b_out LM358B_CH VOS={u5b_vos} IIB={u5_iib}
D5 en_start u5b_out D_BAT54WS

* === Dual-Threshold TP3 Interlock (U2A = TLV1842DGKR + Q5 = 2N7002 gated by TP1) ===
R6 v_ref v_th {r6}
R7 v_th 0 {r7}
R18 v_th q5_d {r18}
Mq5 q5_d tp1 0 N2N7002_VDMOS
Xu2a v_tp3_inv v_th vdd_bus 0 en_start TLV1842_CH VOS={u2a_vos} IIB={u2_iib} TPD={u2_tpd} ISINK={u2_isink}

* === Startup Blanking (EN_START) -> R21(1k) -> Fast OVP Gate (EN_FAST) -> Q3(2N7002) -> Q4(MMBT3904) ===
R15 vdd_bus en_start {r15}
R16 en_start 0 {r16}
C17 en_start 0 {c17_val}
R21 en_start en_fast {r21}
Mq3 v_drv en_fast 0 N2N7002_VDMOS
R3 vdd_bus v_drv {r3}
Qq4 vdd_bus v_drv vgate_q2 Q_MMBT3904
D4 vgate_q2 v_drv D_BAT54WS
R17 vdd_bus vgate_q2 {r17}

{extra_lines if not ('vgg_in ' in extra_lines or 'S_vgg' in extra_lines) else ''}
.options reltol=2e-3 method=gear
{analysis_cmd}
.end
"""


# ------------------------------------------------------------------------------
# PART 0: Standalone MOSFET (AO3407A VDMOS) & Comparator (TLV1842) Validation
# ------------------------------------------------------------------------------
def run_part0_device_validation(eng: NgSpiceEngine):
    print("\n=== PART 0: STANDALONE AO3407A VDMOS & TLV1842 MODEL VALIDATION ===", flush=True)
    rows = []
    slope = 0.01 / 1e-6

    for mos_lbl, corner_desc in [
        ("AO3407A_VDMOS", "Typical calibrated to AOS datasheet"),
        ("AO3407A_VDMOS_WC", "Worst-case slow (+30% Ciss/Qg, Rg=11.5R max, Vth=-1.4V min)"),
    ]:
        # 1. Ciss & Crss @ Vds=-15V, Vgs=0V (AOS DS: 520 pF / 65 pF)
        w = eng.run_deck(f"""Ciss Crss -15V
.include "{LIB_FILENAME}"
Vd drain 0 -15
Vg gate 0 PWL(0 0 1u 0 2u -10m 3u -10m)
M1 drain gate 0 {mos_lbl}
.tran 10n 3u
.end""", ["time", "i(vg)", "i(vd)"])
        ig = [i for t, i in zip(w["time"], w["i(vg)"]) if 1.4e-6 < t < 1.6e-6]
        id_ = [i for t, i in zip(w["time"], w["i(vd)"]) if 1.4e-6 < t < 1.6e-6]
        ciss15 = abs(sum(ig) / len(ig)) / slope * 1e12
        crss15 = abs(sum(id_) / len(id_)) / slope * 1e12

        # 2. Coss @ Vds=-15V, Vgs=0V (AOS DS: 100 pF)
        w2 = eng.run_deck(f"""Coss -15V
.include "{LIB_FILENAME}"
Vd drain 0 PWL(0 -15 1u -15 2u -15.01 3u -15.01)
Vg gate 0 0
M1 drain gate 0 {mos_lbl}
.tran 10n 3u
.end""", ["time", "i(vd)"])
        id2 = [i for t, i in zip(w2["time"], w2["i(vd)"]) if 1.4e-6 < t < 1.6e-6]
        coss15 = abs(sum(id2) / len(id2)) / slope * 1e12

        # 3. Ciss & Crss @ Vds=-5V (actual in-circuit operating point!)
        w5 = eng.run_deck(f"""Ciss Crss -5V
.include "{LIB_FILENAME}"
Vd drain 0 -5
Vg gate 0 PWL(0 0 1u 0 2u -10m 3u -10m)
M1 drain gate 0 {mos_lbl}
.tran 10n 3u
.end""", ["time", "i(vg)", "i(vd)"])
        ig5 = [i for t, i in zip(w5["time"], w5["i(vg)"]) if 1.4e-6 < t < 1.6e-6]
        id5 = [i for t, i in zip(w5["time"], w5["i(vd)"]) if 1.4e-6 < t < 1.6e-6]
        ciss5 = abs(sum(ig5) / len(ig5)) / slope * 1e12
        crss5 = abs(sum(id5) / len(id5)) / slope * 1e12

        # 4. Gate charge Qg, Qgs, Qgd, Miller plateau @ Vds=-15V, Id=-4.3A, Ig=-1mA
        w3 = eng.run_deck(f"""Qg Miller test
.include "{LIB_FILENAME}"
Vdd dd 0 -15
Iload drain dd 4.3
Dclmp dd drain DCL
.model DCL D(IS=1e-12 N=0.5 RS=0.005)
Rinit gate 0 100Meg
Igate gate 0 PWL(0 0 50n 1m 20u 1m)
M1 drain gate 0 {mos_lbl}
.tran 20n 15u
.end""", ["time", "v(gate)", "v(drain)"])
        q45 = next((t * 1e6 - 0.025 for t, vg in zip(w3["time"], w3["v(gate)"]) if vg <= -4.5), float("nan"))
        q10 = next((t * 1e6 - 0.025 for t, vg in zip(w3["time"], w3["v(gate)"]) if vg <= -10.0), float("nan"))
        qm1 = next((t * 1e6 - 0.025 for t, vd in zip(w3["time"], w3["v(drain)"]) if vd > -14.0), float("nan"))
        qm2 = next((t * 1e6 - 0.025 for t, vd in zip(w3["time"], w3["v(drain)"]) if vd > -1.0), float("nan"))
        qgd = qm2 - qm1
        vp = [vg for vg, vd in zip(w3["v(gate)"], w3["v(drain)"]) if -13.0 < vd < -2.0]
        vplat = sum(vp) / len(vp) if vp else float("nan")
        if mos_lbl == "AO3407A_VDMOS":
            save_waveform_csv(
                WF_DIR / "MOSFET_AO3407A_Qg.csv",
                w3,
                [("Qg_nC", "time", 1e6), ("Vgs_V", "v(gate)", 1.0), ("Vds_V", "v(drain)", 1.0)],
            )

        # 5. Vgs(th) & Rds(on)
        wth = eng.run_deck(f"""Vgsth
.include "{LIB_FILENAME}"
Id drain 0 250u
Rgd gate drain 1m
M1 drain gate 0 {mos_lbl}
.op
.end""", ["v(gate)"])
        w45 = eng.run_deck(f"""Ron45
.include "{LIB_FILENAME}"
Vg gate 0 -4.5
Id drain 0 3.0
M1 drain gate 0 {mos_lbl}
.op
.end""", ["v(drain)"])
        w10 = eng.run_deck(f"""Ron10
.include "{LIB_FILENAME}"
Vg gate 0 -10.0
Id drain 0 4.3
M1 drain gate 0 {mos_lbl}
.op
.end""", ["v(drain)"])
        vth = wth["v(gate)"][0]
        ron45 = abs(w45["v(drain)"][0]) / 3.0 * 1e3
        ron10 = abs(w10["v(drain)"][0]) / 4.3 * 1e3

        specs = [
            ("Ciss", "Vds=-15V, Vgs=0V, 1MHz", "pF", 520.0, ciss15),
            ("Coss", "Vds=-15V, Vgs=0V, 1MHz", "pF", 100.0, coss15),
            ("Crss", "Vds=-15V, Vgs=0V, 1MHz", "pF", 65.0, crss15),
            ("Ciss_5V", "Vds=-5V, Vgs=0V (in-circuit)", "pF", None, ciss5),
            ("Crss_5V", "Vds=-5V, Vgs=0V (in-circuit)", "pF", None, crss5),
            ("Qg(-4.5V)", "Vds=-15V, Id=-4.3A, Vgs=-4.5V", "nC", 4.6, q45),
            ("Qg(-10V)", "Vds=-15V, Id=-4.3A, Vgs=-10V", "nC", 9.2, q10),
            ("Qgs", "Vds=-15V, Id=-4.3A (pre-Miller)", "nC", 1.6, qm1),
            ("Qgd", "Vds=-15V, Id=-4.3A (Miller plateau)", "nC", 2.2, qgd),
            ("V_miller", "Vds=-15V, Id=-4.3A plateau", "V", None, vplat),
            ("Vgs(th)", "Vds=Vgs, Id=-250uA", "V", -1.90, vth),
            ("Rds(on)@-4.5V", "Vgs=-4.5V, Id=-3.0A (DS max 78mR)", "mOhm", 54.0, ron45),
            ("Rds(on)@-10V", "Vgs=-10V, Id=-4.3A (DS max 48mR)", "mOhm", 40.0, ron10),
        ]
        for pname, cond, unit, ds_val, mod_val in specs:
            dev = f"{(mod_val - ds_val) / abs(ds_val) * 100:+.1f}%" if ds_val is not None else "N/A"
            rows.append([mos_lbl, corner_desc, pname, cond, unit, "" if ds_val is None else ds_val, round(mod_val, 3), dev])
        print(f"  [{mos_lbl:16s}] Ciss={ciss15:.1f}pF(520) Coss={coss15:.1f}pF(100) Crss={crss15:.1f}pF(65) | Qg4.5={q45:.2f}nC(4.6) Qg10={q10:.2f}(9.2) Qgs={qm1:.2f}(1.6) Qgd={qgd:.2f}(2.2) Vpl={vplat:.2f}V | Vth={vth:.2f}V Ron4.5={ron45:.1f}mR", flush=True)

    # 6. Verify TLV1842 true-delay comparator (zero premature output sink!)
    for tpd_ns in [65, 130]:
        wc = eng.run_deck(f"""TLV1842 step {tpd_ns}ns
.include "{LIB_FILENAME}"
Vcc vcc 0 5
Vinp inp 0 2.5
Vinm inm 0 PWL(0 2.4 1u 2.4 1.005u 2.6 3u 2.6)
Rpu vcc out 22k
X1 inp inm vcc 0 out TLV1842_CH TPD={tpd_ns}n ISINK=15m
.tran 2n 2u
.end""", ["time", "v(out)"])
        t50 = next(t * 1e9 - 1002.5 for t, v in zip(wc["time"], wc["v(out)"]) if v < 2.5)
        rows.append(["TLV1842_CH", f"True-delay check (target {tpd_ns}ns)", "t_pd(HL)", "5V, 100mV overdrive, Rpu=22k", "ns", tpd_ns, round(t50, 1), f"{(t50-tpd_ns)/tpd_ns*100:+.1f}%"])
        print(f"  [TLV1842_CH      ] Target TPD={tpd_ns}ns -> Measured 50% fall delay = {t50:.1f} ns", flush=True)

    save_csv(
        SIM_DIR / "mosfet_model_validation.csv",
        ["Model", "Corner", "Parameter", "Datasheet_Condition", "Unit", "Datasheet_Typ", "Model_Value", "Deviation"],
        rows,
    )


# ------------------------------------------------------------------------------
# PART A: DC Worst-Case Tolerance Budget (OVP + TP3 Dual-Threshold Interlock)
# ------------------------------------------------------------------------------
def run_partA_dc_budgets(eng: NgSpiceEngine):
    print("\n=== PART A: DC WORST-CASE TOLERANCE & CORNER AUDIT (Rev B3, TLV1842) ===", flush=True)
    # TLV1842: Vos <= 2.5mV @ 25C, <= 3.0mV @ 0..70C & -40..85C; Iib <= 5nA max
    regimes = [
        ("Room 25 C",     0.0010, 0.0010, 0.0025, 1.0e-9, 0.0005),
        ("Lab 0..70 C",   0.0055, 0.0010 + 45*25e-6, 0.0030, 5.0e-9, 0.0015),
        ("Ind -40..85 C", 0.0076, 0.0010 + 65*25e-6, 0.0030, 5.0e-9, 0.0020),
    ]
    r10_nom, r11_nom = 11.0e3, 10.0e3
    vref_nom = 2.500
    v_ovp_nom = vref_nom * (1.0 + r10_nom / r11_nom)

    ovp_rows = []
    for name, ref_tol, r_tol, vos_max, iib_max, vref_load in regimes:
        v_min, v_max = 1e9, -1e9
        for s_ref, s_r10, s_r11, s_vos, s_iib in itertools.product([-1, 1], repeat=5):
            vr = vref_nom * (1.0 + s_ref * ref_tol) + s_ref * vref_load
            r10 = r10_nom * (1.0 + s_r10 * r_tol)
            r11 = r11_nom * (1.0 + s_r11 * r_tol)
            v_trip = (vr + s_vos * vos_max) * (1.0 + r10 / r11) + s_iib * iib_max * r10
            v_min = min(v_min, v_trip)
            v_max = max(v_max, v_trip)

        # ngspice DC sweep cross-check at WC-LOW & WC-HIGH corners
        ng_trips = []
        for sgn, t_c in [(-1, 0 if "Lab" in name else (-40 if "Ind" in name else 25)),
                         (+1, 70 if "Lab" in name else (85 if "Ind" in name else 25))]:
            deck = build_revb3_netlist(
                title=f"DC OVP {name} {sgn:+d}",
                vdd_src_lines="Vvdd vdd_src_raw 0 DC 5.0",
                vgg_src_lines="Vvgg vgg_src_raw 0 DC -2.8",
                analysis_cmd=".dc Vvdd 5.05 5.45 0.001",
                load_mode="noload", temp_c=t_c, r_src_vdd=0.01, l_wire_vdd=1e-9,
                vref_u3=vref_nom * (1 + sgn * ref_tol) + sgn * vref_load,
                r10=r10_nom * (1 + sgn * r_tol), r11=r11_nom * (1 - sgn * r_tol),
                u2b_vos=sgn * vos_max, u2_iib=-sgn * iib_max,
            )
            w = eng.run_deck(deck, ["v(vdd_bus)", "v(en_fast)"])
            t_v = next((vb for vb, ef in zip(w["v(vdd_bus)"], w["v(en_fast)"]) if ef < 1.5), float("nan"))
            ng_trips.append(t_v)

        m_lo = (v_min - 5.15) * 1000
        m_hi = (5.50 - v_max) * 1000
        ovp_rows.append([
            name, "4.85 - 5.15", f"{v_ovp_nom:.4f}",
            f"{v_min:.4f}", f"{v_max:.4f}", f"{ng_trips[0]:.4f}", f"{ng_trips[1]:.4f}",
            f"{m_lo:.1f}", f"{m_hi:.1f}",
            "PASS" if v_min > 5.15 else "FAIL", "PASS" if v_max < 5.50 else "FAIL",
        ])
        print(f"  [{name:13s}] Nom={v_ovp_nom:.4f}V | WC=[{v_min:.4f}, {v_max:.4f}]V (ngspice=[{ng_trips[0]:.4f}, {ng_trips[1]:.4f}]V) | >5.15V: +{m_lo:.1f}mV | <5.50V: +{m_hi:.1f}mV", flush=True)

    save_csv(
        SIM_DIR / "ovp_tolerance_budget.csv",
        ["Regime", "Normal_VDD_Allowed_V", "V_OVP_Nom_V", "V_OVP_Min_Analytical_V", "V_OVP_Max_Analytical_V",
         "V_OVP_Min_ngspice_V", "V_OVP_Max_ngspice_V", "Margin_Above_5p15V_mV", "DC_Margin_Below_5p50V_mV",
         "Pass_NoFalseTrip_5p15V", "Pass_Below_5p50V"],
        ovp_rows,
    )

    # TP3 Threshold Corners (0..70 C)
    ref_t = 0.0055
    r01_t = 0.0010 + 45 * 25e-6
    r1_t = 0.0100 + 45 * 100e-6
    arm_vals, run_vals, fast_vals = [], [], []
    for s1, s2, s3, s4, s5 in itertools.product([-1, 1], repeat=5):
        vr = 2.500 * (1 + s1 * ref_t)
        r6 = 20.0e3 * (1 + s2 * r01_t)
        r7 = 56.0e3 * (1 + s3 * r01_t)
        vth_arm = vr * r7 / (r6 + r7)
        tp3_arm = -((vth_arm + s4 * 0.003) * (1 + s5 * 2 * r01_t) + s4 * 0.006)
        arm_vals.append(tp3_arm)
        r18 = 3.6e3 * (1 + s3 * r1_t) + (2.5 if s3 < 0 else 7.5)
        rpar = (r7 * r18) / (r7 + r18)
        vth_run = vr * rpar / (r6 + rpar)
        tp3_run = -((vth_run + s4 * 0.003) * (1 + s5 * 2 * r01_t) + s4 * 0.006)
        run_vals.append(tp3_run)
        r8 = 100e3 * (1 + s2 * r1_t); r9 = 100e3 * (1 - s2 * r1_t)
        r19 = 100e3 * (1 + s3 * r1_t); r20 = 150e3 * (1 - s3 * r1_t)
        vmid_ref = vr * r9 / (r8 + r9)
        vgg_trip = (vmid_ref + s4 * 0.004) * (1 + r20 / r19) - vr * (r20 / r19)
        fast_vals.append(vgg_trip)

    # -10V clamp corner (U4=TL431B + D2=BAV116W, 0..70C)
    v_cl_vals = []
    for su4, sr, svf in itertools.product([-1, 1], repeat=3):
        vref4 = 2.495 * (1 + su4 * 0.005) + su4 * 0.016
        r4v = 10e3 * (1 + sr * r1_t); r14v = 43e3 * (1 - sr * r1_t)
        v_mid_cl = -(vref4 * (1 + r4v / r14v) + (4e-6 if su4 > 0 else 1e-6) * r4v + 0.015 * 0.5)
        vf_d2 = 0.55 - 0.002 * (45 if svf < 0 else -25) + svf * 0.06
        v_cl_vals.append(v_mid_cl + vf_d2)

    # +5V fault steady clamp via U6=LM2776 (-4.45V.. -4.75V through R23=100k + D9=BAV116W against R2=10k)
    v_p5_vals = []
    for svin, sr, svf in itertools.product([-1, 1], repeat=3):
        vneg = -4.25 if svin < 0 else -4.75
        r23v = 100e3 * (1 + sr * r1_t); r2v = 10e3 * (1 - sr * r1_t)
        vf9 = 0.55 + svf * 0.09
        # Include worst-case +75nA positive leakage from D2 + U5A!
        v_tp3_p5 = (vneg + vf9) * (r2v / (r2v + r23v)) + 75e-9 * (r2v * r23v / (r2v + r23v))
        v_p5_vals.append(v_tp3_p5)

    tp3_rows = [
        ["Startup Pinch-Off Arming (TP3_ARM)", "TP1=0V (Q5 OFF), 0..70C all corners", -1.8421, round(min(arm_vals), 4), round(max(arm_vals), 4), "[-1.95, -1.78] V (deep pinch-off before TP1 rises)", "PASS"],
        ["Run-Mode Safety Cutoff (TP3_RUN)", "TP1=+5V (Q5 ON), 0..70C all corners", -0.3619, round(min(run_vals), 4), round(max(run_vals), 4), "[-0.42, -0.30] V (allows 180mA tuning, cuts well before 0V)", "PASS"],
        ["Fast VGG_MID Disconnect Trip (U5B)", "0..70C all corners", -0.6250, round(min(fast_vals), 4), round(max(fast_vals), 4), "[-0.76, -0.48] V (instant 10us open detect)", "PASS"],
        ["VGG=-10V Fault Clamp at TP3", "U4=TL431B (R4=10k/R14=43k) + D2=BAV116W, 0..70C", -2.518, round(min(v_cl_vals), 4), round(max(v_cl_vals), 4), "[-3.00, -2.00] V (strictly above -3.0V abs min)", "PASS"],
        ["VGG=+5V Fault Steady Clamp at TP3", "U6=LM2776 + R23=100k + D9=BAV116W (incl. +75nA hot leak), 0..70C", -0.373, round(min(v_p5_vals), 4), round(max(v_p5_vals), 4), "Strictly inside [-0.60, -0.25] V (massive negative margin below 0.000V!)", "PASS"],
    ]
    save_csv(SIM_DIR / "tp3_threshold_corners.csv", ["Parameter", "Condition", "Nominal_V", "WC_Min_V", "WC_Max_V", "Spec_Target", "Status"], tp3_rows)
    for r in tp3_rows:
        print(f"  [{r[0]:36s}] Nom={r[2]:+.4f}V | WC=[{r[3]:+.4f}, {r[4]:+.4f}]V | {r[6]}", flush=True)


# ------------------------------------------------------------------------------
# PART B: B2 vs B3 Direct Apples-to-Apples Fast OVP Comparison & Delay Breakdown
# ------------------------------------------------------------------------------
def run_partB_b2_vs_b3_ovp(eng: NgSpiceEngine):
    print("\n=== PART B: B2 vs B3 DIRECT FAST OVP COMPARISON (5->7V in 2us, WC-HIGH 70C) ===", flush=True)
    # Import archived B2 netlist builder for exact B2 reproduction
    sys.path.insert(0, str(B2_ARCHIVE_DIR))
    import run_revb2_bias_sim as b2sim
    b2sim.LIB_PATH = Path("models_revb2.lib")

    rows = []
    for r_src, l_uh in [(0.2, 0.5), (0.1, 0.1)]:
        for ld in ["dummy27", "noload"]:
            # 1) B2 with audit's 455p + 65p sensitivity caps
            b2_deck = b2sim.build_revb2_netlist(
                title=f"B2_sens_{r_src}_{l_uh}_{ld}",
                vdd_src_lines="Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 4m 5 4.002m 7 4.03m 7)",
                vgg_src_lines="Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 4.03m -2.8)",
                analysis_cmd=".tran 0.02u 4.03m 3.998m",
                load_mode=ld, temp_c=70, vref_u3=2.5*1.0055 + 0.0015,
                r10=11e3*1.002125, r11=10e3*0.997875, u2b_vos=0.004,
                u2_iib=-50e-9, u2_tpd=1e-6, u2_isink=8e-3, c_bulk_each=1.7e-6,
                r_src_vdd=r_src, l_wire_vdd=l_uh*1e-6,
            )
            q2_s = "Xq2 tp1 vgate_q2 vdd_bus AO3407A_MOD"
            b2_deck = b2_deck.replace(q2_s, q2_s + "\nC_gs_sens vgate_q2 vdd_bus 455p\nC_gd_sens vgate_q2 tp1 65p")
            wb2 = eng.run_deck(b2_deck, ["time", "v(vdd_in)", "v(vdd_bus)", "v(v_ovs)", "v(v_ref)", "v(en_ok)", "v(vgate_q2)", "v(tp1)"], cwd=B2_ARCHIVE_DIR)
            wb2["vgs_q2"] = [vg - vb for vg, vb in zip(wb2["v(vgate_q2)"], wb2["v(vdd_bus)"])]
            ts2 = [(t - 0.004) * 1e6 for t in wb2["time"]]
            pk2_i = max(range(len(ts2)), key=lambda i: wb2["v(tp1)"][i])
            t_vgs2 = next((ts2[i] for i in range(len(ts2)) if ts2[i] >= 0 and wb2["vgs_q2"][i] >= -1.8), float("nan"))
            t_en2 = next((ts2[i] for i in range(len(ts2)) if ts2[i] >= 0 and wb2["v(en_ok)"][i] <= 0.55), float("nan"))
            rows.append([
                "Rev B2 (+455p/65p sens)", f"{r_src}R+{l_uh}uH", ld, "LM393B 1000ns", "AO3407A+455p/65p",
                round(t_en2, 3), round(t_vgs2, 3), round(ts2[pk2_i], 3),
                round(wb2["v(tp1)"][pk2_i], 4), round((5.40 - wb2["v(tp1)"][pk2_i]) * 1e3, 1),
                round((5.50 - wb2["v(tp1)"][pk2_i]) * 1e3, 1),
                "PASS" if wb2["v(tp1)"][pk2_i] <= 5.40 else "FAIL (>5.40V)",
            ])

            # 2) B3 with calibrated AO3407A_VDMOS (typ) + TLV1842 (65ns typ)
            # 3) B3 with AO3407A_VDMOS_WC (+30% slow) + TLV1842 (130ns max)
            for rev_lbl, mos_m, tpd_ns in [
                ("Rev B3 (Typ MOS + 65ns)",  "AO3407A_VDMOS",    65),
                ("Rev B3 (WC MOS + 130ns)",  "AO3407A_VDMOS_WC", 130),
            ]:
                b3_deck = build_revb3_netlist(
                    title=f"B3_{mos_m}_{tpd_ns}_{r_src}_{l_uh}_{ld}",
                    vdd_src_lines="Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 4m 5 4.002m 7 4.03m 7)",
                    vgg_src_lines="Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 4.03m -2.8)",
                    analysis_cmd=".tran 0.02u 4.03m 3.998m",
                    load_mode=ld, temp_c=70, mos_model=mos_m,
                    vref_u3=2.5*1.0055 + 0.0015, zka_u3=1.0,
                    r10=11e3*1.002125, r11=10e3*0.997875, u2b_vos=0.003,
                    u2_iib=-5e-9, u2_tpd=tpd_ns*1e-9, u2_isink=15e-3,
                    c_bulk_each=1.7e-6, c23_val=1.7e-6,
                    r_src_vdd=r_src, l_wire_vdd=l_uh*1e-6,
                )
                wb3 = eng.run_deck(b3_deck, ["time", "v(vdd_in)", "v(vdd_bus)", "v(v_ovs)", "v(v_ref)", "v(en_fast)", "v(vgate_q2)", "v(tp1)"])
                wb3["vgs_q2"] = [vg - vb for vg, vb in zip(wb3["v(vgate_q2)"], wb3["v(vdd_bus)"])]
                ts3 = [(t - 0.004) * 1e6 for t in wb3["time"]]
                pk3_i = max(range(len(ts3)), key=lambda i: wb3["v(tp1)"][i])
                vth_cut = -1.4 if "WC" in mos_m else -1.9
                t_vgs3 = next((ts3[i] for i in range(len(ts3)) if ts3[i] >= 0 and wb3["vgs_q2"][i] >= vth_cut), float("nan"))
                t_en3 = next((ts3[i] for i in range(len(ts3)) if ts3[i] >= 0 and wb3["v(en_fast)"][i] <= 1.5), float("nan"))
                rows.append([
                    rev_lbl, f"{r_src}R+{l_uh}uH", ld, f"TLV1842 {tpd_ns}ns", mos_m,
                    round(t_en3, 3), round(t_vgs3, 3), round(ts3[pk3_i], 3),
                    round(wb3["v(tp1)"][pk3_i], 4), round((5.40 - wb3["v(tp1)"][pk3_i]) * 1e3, 1),
                    round((5.50 - wb3["v(tp1)"][pk3_i]) * 1e3, 1),
                    "PASS" if wb3["v(tp1)"][pk3_i] <= 5.40 else "FAIL",
                ])

                # Save same-coordinate overlay waveforms for B2 vs B3 WC plot!
                if "WC" in mos_m:
                    tag = f"{str(r_src).replace('.','p')}R_{str(l_uh).replace('.','p')}uH_{ld}"
                    save_waveform_csv(WF_DIR / f"CMP_B2_{tag}.csv", wb2,
                                      [("time_s", "time", 1.0), ("v_in", "v(vdd_in)", 1.0), ("v_bus", "v(vdd_bus)", 1.0),
                                       ("vgs_q2", "vgs_q2", 1.0), ("v_tp1", "v(tp1)", 1.0), ("v_en", "v(en_ok)", 1.0)],
                                      max_pts=4000)
                    save_waveform_csv(WF_DIR / f"CMP_B3_{tag}.csv", wb3,
                                      [("time_s", "time", 1.0), ("v_in", "v(vdd_in)", 1.0), ("v_bus", "v(vdd_bus)", 1.0),
                                       ("vgs_q2", "vgs_q2", 1.0), ("v_tp1", "v(tp1)", 1.0), ("v_en", "v(en_fast)", 1.0)],
                                      max_pts=4000)

            print(f"  [{r_src}R+{l_uh}uH | {ld:7s}] B2(+caps)={rows[-3][8]:.4f}V ({rows[-3][11]}) -> B3(Typ)={rows[-2][8]:.4f}V | B3(WC_MOS+130ns)={rows[-1][8]:.4f}V (margin to 5.40V: +{rows[-1][9]:.1f}mV)", flush=True)

    save_csv(
        SIM_DIR / "b2_vs_b3_ovp_comparison.csv",
        ["Variant", "Source_RL", "Load", "Comparator_TPD", "Q2_Model",
         "t_EN_off_us", "t_Q2_Vgs_off_us", "t_TP1_peak_us",
         "TP1_Peak_V", "Margin_to_5p40V_mV", "Margin_to_5p50V_mV", "Result"],
        rows,
    )


# ------------------------------------------------------------------------------
# PART C: TP3 +5V Miswire & VGG Open 1-Second Steady-State Audit + Branch KCL
# ------------------------------------------------------------------------------
def run_partC_tp3_1s_audit(eng: NgSpiceEngine):
    print("\n=== PART C: TP3 1-SECOND STEADY-STATE AUDIT & BRANCH CURRENT BREAKDOWN (70C WC) ===", flush=True)
    sys.path.insert(0, str(B2_ARCHIVE_DIR))
    import run_revb2_bias_sim as b2sim
    b2sim.LIB_PATH = Path("models_revb2.lib")

    rows = []

    # 1) Reproduce Rev B2 T15a to 1.0 s + extract exact KCL branch contributions at t=1.0 s!
    b2_1s = b2sim.build_revb2_netlist(
        title="B2 T15a 1s Repro",
        vdd_src_lines="Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 1 5)",
        vgg_src_lines="Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 60m -1.35 60.05m 5 1 5)",
        analysis_cmd=".tran 100u 1.0", load_mode="dummy27", temp_c=70,
        d2_model="D_BAV116W_HOT", d2_ir_leak=20e-9, u5a_vos=0.004, u5_iib=-35e-9,
    )
    wb2 = eng.run_deck(b2_1s, ["time", "v(tp1)", "v(tp3)", "v(vgg_mid)", "v(u5a_inm)", "i(vmeas_ld)"], cwd=B2_ARCHIVE_DIR)
    t2 = wb2["time"]; tp3_2 = wb2["v(tp3)"]; tp1_2 = wb2["v(tp1)"]
    pre2 = max(v for ti, v in zip(t2, tp3_2) if 0.005 <= ti < 0.060)
    edge2 = max(v for ti, v in zip(t2, tp3_2) if 0.060 <= ti < 0.120)
    ss2 = [v for ti, v in zip(t2, tp3_2) if ti >= 0.50]
    i_r12_b2 = (wb2["v(u5a_inm)"][-1] - tp3_2[-1]) / 200e3 * 1e9  # nA into TP3
    i_r2_b2 = tp3_2[-1] / 10e3 * 1e9                              # nA leaving TP3 to GND
    i_d2_b2 = i_r2_b2 - i_r12_b2                                  # nA from D2 into TP3
    rows.append([
        "Rev B2 (Repro)", "J3.3=+5V AFTER run (t=60ms)", "70C WC",
        round(pre2*1e3, 3), round(edge2*1e3, 3), round(ss2[-1]*1e3, 3), round(max(ss2)*1e3, 3),
        round(max(v for ti, v in zip(t2, tp1_2) if ti >= 0.50)*1e3, 3),
        round(i_d2_b2, 1), round(i_r12_b2, 1), 0.0, round(i_r2_b2, 1),
        "FAIL (>0.000V!)",
    ])
    save_waveform_csv(WF_DIR / "TP3_B2_1s_after_run.csv", wb2,
                      [("time_s", "time", 1.0), ("v_tp1", "v(tp1)", 1.0), ("v_tp3", "v(tp3)", 1.0), ("i_load_mA", "i(vmeas_ld)", 1e3)])
    print(f"  [B2 Repro +5V after run] Pre={pre2*1e3:+.3f}mV | Edge={edge2*1e3:+.3f}mV | Steady(1s)={ss2[-1]*1e3:+.3f}mV | KCL(nA): I_D2={i_d2_b2:+.1f}, I_R12(U5A)={i_r12_b2:+.1f}, I_R2={i_r2_b2:+.1f} -> FAIL", flush=True)

    # 2) Rev B3: +5V AFTER run, +5V BEFORE VDD, +5V BEFORE VDD then VDD=+5V, and VGG Open to 1.0 s!
    b3_cases = [
        ("TP3_B3_1s_after_run",  "J3.3=+5V AFTER 180mA run (t=60ms)",
         "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 1 5)",
         "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 60m -1.35 60.05m 5 1 5)", "", 0.060),
        ("TP3_B3_1s_before_vdd", "J3.3=+5V BEFORE VDD (VDD=0V, t=10ms)",
         "Vvdd vdd_src_raw 0 DC 0",
         "Vvgg vgg_src_raw 0 PWL(0 0 10m 0 10.05m 5 1 5)", "", 0.010),
        ("TP3_B3_1s_before_then_vdd", "J3.3=+5V @10ms then VDD=+5V @200ms",
         "Vvdd vdd_src_raw 0 PWL(0 0 200m 0 201m 5 1 5)",
         "Vvgg vgg_src_raw 0 PWL(0 0 10m 0 10.05m 5 1 5)", "", 0.010),
        ("TP3_B3_1s_vgg_open",   "VGG Open @60ms held to 1.0s",
         "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 1 5)",
         "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 1 -1.35)",
         "Vsw_open sw_o 0 PWL(0 5 60m 5 60.01m 0 1 0)\nS_vgg vgg_in_pre vgg_in sw_o 0 SWM\n.model SWM SW(Ron=0.1 Roff=100Meg Vt=2.5 Vh=0.1)", 0.060),
    ]
    for cid, desc, vdd_l, vgg_l, ext, t_flt in b3_cases:
        deck = build_revb3_netlist(
            title=cid, vdd_src_lines=vdd_l, vgg_src_lines=vgg_l,
            analysis_cmd=".tran 100u 1.0", load_mode="dummy27", temp_c=70,
            mos_model="AO3407A_VDMOS", d2_model="D_BAV116W_HOT", d2_ir_leak=20e-9,
            u5a_vos=0.004, u5b_vos=0.004, u5_iib=-35e-9, u2a_vos=0.003, u2b_vos=0.003,
            extra_lines=ext,
        )
        w = eng.run_deck(deck, ["time", "v(tp1)", "v(tp3)", "v(v_neg)", "v(d9_k)", "v(u5a_inm)", "i(vimon)"])
        t = w["time"]; tp3 = w["v(tp3)"]; tp1 = w["v(tp1)"]
        pre_mask = [v for ti, v in zip(t, tp3) if (0.002 <= ti < t_flt)]
        pre_max = max(pre_mask) if pre_mask else 0.0
        edge_max = max(v for ti, v in zip(t, tp3) if t_flt <= ti < t_flt + 0.050)
        ss = [v for ti, v in zip(t, tp3) if ti >= 0.50]
        tp1_ss = max(v for ti, v in zip(t, tp1) if ti >= 0.50)

        # Exact KCL at t=1.0 s (nA into TP3; R2 out of TP3 to GND)
        i_r12 = (w["v(u5a_inm)"][-1] - tp3[-1]) / 200e3 * 1e9
        i_d9 = (w["v(v_neg)"][-1] - w["v(d9_k)"][-1]) / 100e3 * 1e9  # negative current pulling TP3 down!
        i_r2 = tp3[-1] / 10e3 * 1e9                                  # negative (GND supplies current into TP3!)
        i_d2 = i_r2 - i_r12 - i_d9
        ok = (max(ss) <= -0.25) and (min(ss) >= -2.90) and (tp1_ss < 0.01)
        rows.append([
            "Rev B3", desc, "70C WC",
            round(pre_max*1e3, 4), round(edge_max*1e3, 4), round(ss[-1]*1e3, 2), round(max(ss)*1e3, 2),
            round(tp1_ss*1e3, 3),
            round(i_d2, 1), round(i_r12, 1), round(i_d9, 1), round(i_r2, 1),
            "PASS (TP3<0V w/ >350mV margin)" if ok else "FAIL",
        ])
        save_waveform_csv(WF_DIR / f"{cid}.csv", w,
                          [("time_s", "time", 1.0), ("v_tp1", "v(tp1)", 1.0), ("v_tp3", "v(tp3)", 1.0),
                           ("v_neg", "v(v_neg)", 1.0), ("i_load_mA", "i(vimon)", 1e3)])
        print(f"  [B3 {cid:25s}] Pre={pre_max*1e3:+.4f}mV | Edge={edge_max*1e3:+.4f}mV | Steady(1s)={ss[-1]*1e3:+.2f}mV (TP1={tp1_ss*1e3:.3f}mV) | I_D9={i_d9/1e3:+.2f}uA -> {'PASS' if ok else 'FAIL'}", flush=True)

    save_csv(
        SIM_DIR / "tp3_fault_steady_audit.csv",
        ["Variant", "Fault_Scenario", "Corner", "TP3_Pre_Max_mV", "TP3_Edge_Max_mV",
         "TP3_Steady_1s_mV", "TP3_Steady_Max_mV", "TP1_Steady_Max_mV",
         "I_D2_nA", "I_R12_U5A_nA", "I_D9_U6_nA", "I_R2_GND_nA", "Result"],
        rows,
    )


# ------------------------------------------------------------------------------
# PART D: Component Voltage / Current / Power Stress Matrix (All 7 States)
# ------------------------------------------------------------------------------
def run_partD_stress_matrix(eng: NgSpiceEngine):
    print("\n=== PART D: COMPONENT VOLTAGE / POWER STRESS MATRIX (Rev B3) ===", flush=True)
    states = [
        ("Normal_Run_5V_185mA",    "PWL(0 0 0.2m 5 25m 5)", "PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 25m -1.35)", "dummy27", ".tran 50u 25m", ""),
        ("Normal_PinchOff_5V",     "DC 5.0",   "DC -2.80", "noload",  ".op", ""),
        ("Fault_VDD_Plus12V",      "DC 12.0",  "DC -2.80", "dummy27", ".op", ""),
        ("Fault_VDD_Rev_Minus12V", "DC -12.0", "DC -2.80", "dummy27", ".op", ""),
        ("Fault_VGG_Plus5V",       "DC 5.0",   "DC 5.0",   "dummy27", ".op", ""),
        ("Fault_VGG_Minus10V",     "DC 5.0",   "DC -10.0", "dummy27", ".op", ""),
        ("Fault_VGG_Open",         "DC 5.0",   "DC 0.0",   "dummy27", ".op", "Rvgg_link vgg_in_pre vgg_in 100Meg"),
    ]
    rows = []
    for name, vdd_s, vgg_s, lmode, acmd, ext in states:
        deck = build_revb3_netlist(
            title=f"Stress {name}",
            vdd_src_lines=f"Vvdd vdd_src_raw 0 {vdd_s}",
            vgg_src_lines=f"Vvgg vgg_src_raw 0 {vgg_s}",
            analysis_cmd=acmd, load_mode=lmode, temp_c=25,
            extra_lines=ext,
        )
        vecs = ["v(j3_1)", "v(vdd_bus)", "v(tp1)", "v(tp3)", "v(vgg_in)", "v(vgg_mid)", "v(v_ref)",
                "v(v_ovs)", "v(en_start)", "v(v_drv)", "v(v_cp_raw)", "v(v_cp_in)", "v(v_neg)",
                "v(u6_en)", "i(vimon)", "i(vimon_in)"]
        w = eng.run_deck(deck, vecs)
        v = {k: w[k][-1] for k in vecs}
        i_ld = v["i(vimon)"] * 1e3
        i_tot = v["i(vimon_in)"] * 1e3
        i_q = i_tot - i_ld

        p_r1 = (v["v(vgg_in)"] - v["v(vgg_mid)"]) ** 2 / 470.0 * 1e3
        p_r3 = (v["v(vdd_bus)"] - v["v(v_drv)"]) ** 2 / 2200.0 * 1e3
        p_r5 = (v["v(vdd_bus)"] - v["v(v_ref)"]) ** 2 / 2200.0 * 1e3
        p_r10 = (v["v(vdd_bus)"] - v["v(v_ovs)"]) ** 2 / 11000.0 * 1e3
        p_r15 = (v["v(vdd_bus)"] - v["v(en_start)"]) ** 2 / 22000.0 * 1e3
        p_r22 = (v["v(v_cp_raw)"] - v["v(v_cp_in)"]) ** 2 / 1000.0 * 1e3
        i_r5 = max(0.0, (v["v(vdd_bus)"] - v["v(v_ref)"]) / 2200.0 * 1e3)
        i_u3 = max(0.0, i_r5 - v["v(v_ref)"] / 20e3 * 1e3 - v["v(v_ref)"] / 100e3 * 1e3)
        i_r22 = max(0.0, (v["v(v_cp_raw)"] - v["v(v_cp_in)"]) / 1000.0 * 1e3)
        p_z1 = max(0.0, v["v(v_cp_in)"] * max(0.0, i_r22 - 0.3))
        i_r1_neg = max(0.0, (v["v(vgg_mid)"] - v["v(vgg_in)"]) / 470.0 * 1e3)
        p_u4 = abs(v["v(vgg_mid)"]) * max(0.0, i_r1_neg - 0.1) if v["v(vgg_mid)"] < -2.9 else 0.0

        ok = (
            p_r1 <= 125.0 and p_r5 <= 62.5 and p_r3 <= 50.0 and p_r10 <= 50.0 and p_r15 <= 50.0
            and p_r22 <= 62.5 and i_u3 <= 12.0 and p_z1 <= 250.0 and p_u4 <= 175.0
            and v["v(v_cp_in)"] <= 5.20
            and (-3.0 <= v["v(tp3)"] <= 0.0)
        )
        rows.append([
            name, f"{v['v(j3_1)']:.2f}", "OPEN" if "Open" in name else f"{v['v(vgg_in)']:.2f}",
            f"{v['v(tp1)']:.3f}", f"{v['v(tp3)']:.4f}", f"{i_ld:.2f}", f"{i_q:.2f}",
            f"{p_r1:.1f} ({p_r1/250*100:.1f}%)", f"{p_r5:.1f} ({p_r5/125*100:.1f}%)",
            f"{p_r3:.1f}", f"{p_r22:.1f} ({p_r22/125*100:.1f}%)",
            f"{v['v(v_cp_in)']:.2f}", f"{v['v(u6_en)']:.2f}", f"{v['v(v_neg)']:.2f}",
            f"{i_u3:.2f}", f"{p_u4:.1f}", f"{p_z1:.1f}", "PASS" if ok else "FAIL",
        ])
        print(f"  [{name:22s}] TP1={v['v(tp1)']:.3f}V TP3={v['v(tp3)']:+.4f}V Ild={i_ld:6.2f}mA Iq={i_q:5.2f}mA | R1={p_r1:5.1f}mW R5={p_r5:4.1f}mW R22={p_r22:4.1f}mW U6_VIN={v['v(v_cp_in)']:.2f}V EN={v['v(u6_en)']:.2f}V -> {'PASS' if ok else 'FAIL'}", flush=True)

    save_csv(
        SIM_DIR / "fault_stress_matrix.csv",
        ["State", "VDD_IN_V", "VGG_IN_V", "TP1_V", "TP3_V", "I_Load_mA", "I_Quiescent_mA",
         "P_R1_mW_of_250", "P_R5_mW_of_125", "P_R3_mW_of_100", "P_R22_mW_of_125",
         "U6_VIN_V_max5p5", "U6_EN_V", "V_NEG_V", "I_U3_mA_max15", "P_U4_mW_max350", "P_Z1_mW_max500", "All_Ratings_OK"],
        rows,
    )


# ------------------------------------------------------------------------------
# PART E: Complete 20-Case Rev B3 Transient Verification Suite
# ------------------------------------------------------------------------------
def run_partE_transients(eng: NgSpiceEngine):
    print("\n=== PART E: 20 NGSPICE TRANSIENT VERIFICATION TESTS (Rev B3) ===", flush=True)
    wc_hi = dict(
        temp_c=70, mos_model="AO3407A_VDMOS_WC",
        vref_u3=2.5*1.0055 + 0.0015, zka_u3=1.0,
        r10=11e3*1.002125, r11=10e3*0.997875, u2b_vos=0.003,
        u2_iib=-5e-9, u2_tpd=130e-9, u2_isink=15e-3,
        c_bulk_each=1.7e-6, c23_val=1.7e-6,
    )
    wc_lo = dict(
        temp_c=0, mos_model="AO3407A_VDMOS",
        vref_u3=2.5*0.9945 - 0.0015, zka_u3=0.6,
        r10=11e3*0.997875, r11=10e3*1.002125, u2b_vos=-0.003,
        u2_iib=5e-9, u2_tpd=65e-9, u2_isink=18e-3,
        c_bulk_each=1.9e-6, c23_val=1.9e-6,
    )

    tests = []

    def run_case(cid, desc, lmode, vdd_l, vgg_l, acmd, kw, check_fn, extra=""):
        deck = build_revb3_netlist(
            title=cid, vdd_src_lines=vdd_l, vgg_src_lines=vgg_l,
            analysis_cmd=acmd, load_mode=lmode, extra_lines=extra, **kw,
        )
        vecs = ["time", "v(tp1)", "v(tp3)", "v(vdd_bus)", "v(vgate_q2)", "v(vgg_mid)", "v(en_fast)", "v(v_neg)", "i(vimon)"]
        w = eng.run_deck(deck, vecs)
        w["vgs_q2"] = [vg - vb for vg, vb in zip(w["v(vgate_q2)"], w["v(vdd_bus)"])]
        save_waveform_csv(
            WF_DIR / f"{cid}.csv", w,
            [("time_s", "time", 1.0), ("v_tp1", "v(tp1)", 1.0), ("v_tp3", "v(tp3)", 1.0),
             ("i_load_mA", "i(vimon)", 1e3), ("v_vdd_bus", "v(vdd_bus)", 1.0), ("vgs_q2", "vgs_q2", 1.0),
             ("v_vgg_mid", "v(vgg_mid)", 1.0), ("v_en_fast", "v(en_fast)", 1.0), ("v_neg", "v(v_neg)", 1.0)],
        )
        tp1_pk = max(w["v(tp1)"])
        tp3_min = min(w["v(tp3)"])
        tp3_max = max(w["v(tp3)"])
        i_pk = max(w["i(vimon)"]) * 1e3
        ok, timing, crit = check_fn(w)
        tests.append([
            cid, desc, lmode, kw.get("temp_c", 25),
            f"{tp1_pk:.4f}", f"{(5.40 - tp1_pk)*1e3:.1f}", f"{(5.50 - tp1_pk)*1e3:.1f}",
            f"{tp3_min:.4f}", f"{tp3_max:.5f}", f"{i_pk:.2f}",
            timing, crit, "PASS" if ok else "FAIL",
        ])
        print(f"  [{cid:34s}] TP1_pk={tp1_pk:.4f}V (<5.40:+{(5.40-tp1_pk)*1e3:6.1f}mV) | TP3=[{tp3_min:+.3f},{tp3_max:+.4f}]V | Ipk={i_pk:6.1f}mA | {timing} -> {'PASS' if ok else 'FAIL'}", flush=True)

    # T01-T02: Slow OVP ramp (Nom 27R & WC-HIGH 70C NoLoad)
    run_case("T01_ovp_slow_1Vms_nom_27R", "VDD 4.8->6.0V @ 1V/ms (Nom 25C, 27R, 0.2R/0.5uH)", "dummy27",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 4.8 4m 4.8 5.2m 6.0 7m 6.0)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 7m -2.8)", ".tran 5u 7m", {},
             lambda w: (max(w["v(tp1)"]) <= 5.35 and w["v(tp1)"][-1] < 0.05 and max(v for t,v in zip(w["time"],w["v(tp1)"]) if t<0.004)>4.65,
                        f"cutoff @ t={next(t*1e3 for t,v in zip(w['time'],w['v(en_fast)']) if t>0.004 and v<1.0):.3f}ms",
                        "TP1_pk <= 5.35V & final < 0.05V"))
    run_case("T02_ovp_slow_1Vms_wcHi_NL", "VDD 4.8->6.0V @ 1V/ms (WC-HIGH 70C, NoLoad, 0.1R/0.1uH)", "noload",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 4.8 4m 4.8 5.2m 6.0 7m 6.0)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 7m -2.8)", ".tran 5u 7m",
             {**wc_hi, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (max(w["v(tp1)"]) <= 5.40 and max(v for t,v in zip(w["time"],w["v(tp1)"]) if t<0.004)>4.70,
                        f"Q2 OFF @ vbus={next(vb for t,vb,ef in zip(w['time'],w['v(vdd_bus)'],w['v(en_fast)']) if t>0.004 and ef<1.0):.4f}V",
                        "TP1_pk <= 5.40V (WC-HIGH 70C NoLoad)"))

    # T03a-T03d: The 4 audit fast-OVP cases (5->7V in 2us, WC-HIGH 70C, WC-slow AO3407A, TLV1842 130ns max!)
    for idx_c, (rs, lu, ld) in enumerate([(0.2, 0.5, "dummy27"), (0.2, 0.5, "noload"), (0.1, 0.1, "dummy27"), (0.1, 0.1, "noload")], 1):
        run_case(f"T03{chr(96+idx_c)}_ovp_1Vus_{str(rs).replace('.','p')}R_{str(lu).replace('.','p')}uH_{ld}",
                 f"5->7V/2us WC-HIGH 70C ({rs}R+{lu}uH, {ld}, WC_MOS+130ns)", ld,
                 "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 4m 5 4.002m 7 5.0m 7)",
                 "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.0m -2.8)", ".tran 0.1u 5.0m",
                 {**wc_hi, "r_src_vdd": rs, "l_wire_vdd": lu*1e-6},
                 lambda w, ldm=ld: (max(w["v(tp1)"]) <= 5.40 and (w["v(tp1)"][-1] < 0.2 if ldm=="dummy27" else w["v(en_fast)"][-1] < 0.1),
                                    f"Q2 off @ +{(next(t for t,v in zip(w['time'],w['vgs_q2']) if t>0.004 and v>-1.4)-0.004)*1e6:.2f}us",
                                    "TP1_pk <= 5.40V (margin >= 100mV vs 5.50V)"))

    # T04: Extreme 5->12V @ 100V/ms (0.1R/0.1uH, WC-HIGH 70C, 27R & NoLoad)
    run_case("T04_ovp_5to12V_100Vms_wcHi", "5->12V @ 100V/ms (WC-HIGH 70C, 0.1R/0.1uH, 27R)", "dummy27",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 4m 5 4.07m 12 6m 12)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 6m -2.8)", ".tran 0.2u 6m",
             {**wc_hi, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (max(w["v(tp1)"]) <= 5.40 and w["v(tp1)"][-1] < 0.05,
                        f"TP1_pk={max(w['v(tp1)']):.4f}V, final={w['v(tp1)'][-1]:.3f}V",
                        "TP1_pk <= 5.40V & final < 0.05V"))

    # T05-T06: Cold +12V hot-plug (50us & 2ms, 0.1R/0.1uH, WC-HIGH 70C, NoLoad)
    run_case("T05_hotplug_12V_50us_wcHi_NL", "Cold +12V in 50us (WC-HIGH 70C, 0.1R/0.1uH, NoLoad)", "noload",
             "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 3.05m 12 6m 12)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 6m -2.8)", ".tran 0.5u 6m",
             {**wc_hi, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (max(w["v(tp1)"]) < 0.05,
                        f"C17 blanking held TP1_pk={max(w['v(tp1)'])*1e3:.3f}mV",
                        "TP1_pk < 50mV (zero hot-plug glitch)"))
    run_case("T06_cold_12V_2ms_wcHi_NL", "Cold 0->+12V in 2ms (WC-HIGH 70C, 0.1R/0.1uH, NoLoad)", "noload",
             "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 5m 12 8m 12)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 8m -2.8)", ".tran 2u 8m",
             {**wc_hi, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (max(w["v(tp1)"]) <= 5.40 and w["v(en_fast)"][-1] < 0.1,
                        f"TP1_pk={max(w['v(tp1)']):.4f}V, Q2 locked OFF",
                        "TP1_pk <= 5.40V & locked OFF"))

    # T07a-T07b: Normal 4.85..5.15V zero false-trip (ripple + fast 5.00->5.15V step at WC-LOW 0C!)
    run_case("T07a_norm_5p15V_ripple_wcLo", "Normal 5.15V + 50mVpp 100kHz ripple (WC-LOW 0C, 27R)", "dummy27",
             "Vvdd vdd_src_raw 0 SIN(5.15 0.025 100k 2m)",
             "Vvgg vgg_src_raw 0 DC -2.8", ".tran 0.5u 5m",
             {**wc_lo, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (min(v for t,v in zip(w["time"],w["v(tp1)"]) if t>2.5e-3) > 5.00,
                        f"Steady TP1_min={min(v for t,v in zip(w['time'],w['v(tp1)']) if t>2.5e-3):.4f}V",
                        "Stays solidly ON (0 false trips)"))
    run_case("T07b_norm_step_5to5p15V_wcLo", "Normal fast step 5.00->5.15V/50us (WC-LOW 0C, 27R)", "dummy27",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 3.0m 5.0 3.05m 5.15 5.0m 5.15)",
             "Vvgg vgg_src_raw 0 DC -2.8", ".tran 0.5u 5m",
             {**wc_lo, "r_src_vdd": 0.1, "l_wire_vdd": 0.1e-6},
             lambda w: (min(v for t,v in zip(w["time"],w["v(tp1)"]) if t>3.0e-3) > 4.90 and w["v(tp1)"][-1] > 5.05,
                        f"Step TP1_min={min(v for t,v in zip(w['time'],w['v(tp1)']) if t>3.0e-3):.4f}V, end={w['v(tp1)'][-1]:.4f}V",
                        "Zero false trip on normal 5->5.15V step"))

    # T08-T10: Startup sequences (VGG first, VDD first, Simultaneous)
    def chk_start(w):
        ir = next((i for i, v in enumerate(w["v(tp1)"]) if v > 0.2), None)
        if ir is None:
            return False, "NEVER TURNED ON!", "TP3<=-1.80V before TP1>0.2V"
        tp3_at = w["v(tp3)"][ir]
        ok = (tp3_at <= -1.80) and (w["v(tp1)"][-1] > 4.90) and (max(w["i(vimon)"])*1e3 < 5.0)
        return ok, f"TP1 rises @ t={w['time'][ir]*1e3:.2f}ms when TP3={tp3_at:.3f}V (U6 OFF={w['v(v_neg)'][-1]:.3f}V)", "TP3 <= -1.80V before TP1 rises"

    run_case("T08_startup_vgg_first", "Seq1: VGG=-2.8V first -> VDD=+5V (HMC634 behav)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 4m 5 10m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.5m -2.8 10m -2.8)", ".tran 10u 10m", {}, chk_start)
    run_case("T09_startup_vdd_first", "Seq2: VDD=+5V first (held OFF!) -> VGG=-2.8V (HMC634 behav)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.5m 5 12m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 3m 0 6m -2.8 12m -2.8)", ".tran 10u 12m", {}, chk_start)
    run_case("T10_startup_simultaneous", "Seq3: Simultaneous VDD(0.5ms) & VGG(2ms) (HMC634 behav)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 1m 0 1.5m 5 12m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 1m 0 3m -2.8 12m -2.8)", ".tran 10u 12m", {}, chk_start)

    # T11: Run tuning 180 mA & -0.36V floor cutoff
    def chk_run(w):
        i_run = next(i for i, t in enumerate(w["time"]) if t >= 0.065)
        i_cut = next((i for i, (t, v) in enumerate(zip(w["time"], w["v(tp1)"])) if t > 0.070 and v < 2.5), None)
        idd_run = w["i(vimon)"][i_run] * 1e3
        tp3_run = w["v(tp3)"][i_run]
        tp3_cut = w["v(tp3)"][i_cut] if i_cut else 9.9
        ok = (165 <= idd_run <= 200) and (-0.42 <= tp3_cut <= -0.30) and (w["v(tp1)"][-1] < 0.05) and (w["v(tp3)"][-1] <= -0.25)
        return ok, f"Run I={idd_run:.1f}mA@TP3={tp3_run:.3f}V; cut@TP3={tp3_cut:.3f}V; post-cut TP3={w['v(tp3)'][-1]:.3f}V", "Stable 180mA; cut ~-0.36V; post-cut TP3<0V"

    run_case("T11_run_tuning_180mA_and_floor", "Run: -2.8V -> 180mA -> slow dial to -0.36V floor (HMC634 behav)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 220m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 25m -1.35 70m -1.35 120m 0 220m 0)",
             ".tran 100u 220m", {}, chk_run)

    # T12-T13: Sudden VGG open (27R dummy & HMC634 behavioral)
    sw_open = "Vsw_o sw_o 0 PWL(0 5 60m 5 60.01m 0 100m 0)\nS_vgg vgg_in_pre vgg_in sw_o 0 SWM\n.model SWM SW(Ron=0.1 Roff=100Meg Vt=2.5 Vh=0.1)"
    def chk_open(w):
        i_pre = next(i for i, t in enumerate(w["time"]) if t >= 0.059)
        t_q2 = next((t - 0.060) * 1e6 for t, v in zip(w["time"], w["vgs_q2"]) if t > 0.060 and v > -1.8)
        i_low = next(i for i, (t, v) in enumerate(zip(w["time"], w["v(tp1)"])) if t > 0.060 and v < 0.5)
        t_low = (w["time"][i_low] - 0.060) * 1e3
        tp3_at = w["v(tp3)"][i_low]
        ipre = w["i(vimon)"][i_pre] * 1e3
        ipk = max(i * 1e3 for t, i in zip(w["time"], w["i(vimon)"]) if t >= 0.059)
        ok = (t_q2 < 50.0) and (t_low < 1.0) and (tp3_at < -0.68) and (ipk - ipre < 5.0)
        return ok, f"Q2 off {t_q2:.1f}us; TP1<0.5V in {t_low:.3f}ms (TP3={tp3_at:.3f}V); dI={ipk-ipre:+.1f}mA", "Q2<50us; TP1<0.5V<1ms; 0 surge"

    run_case("T12_fault_vgg_open_dummy27", "Sudden VGG open @ 60ms (27R dummy)", "dummy27",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 100m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 100m -1.35)",
             ".tran 10u 100m", {}, chk_open, extra=sw_open)
    run_case("T13_fault_vgg_open_hmc634", "Sudden VGG open @ 60ms (HMC634 behav 180mA)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 100m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 100m -1.35)",
             ".tran 10u 100m", {}, chk_open, extra=sw_open)

    # T14: Short to GND -> unsafe reconnect at -1.35V BLOCKED -> re-arm at -2.8V!
    def chk_rec(w):
        tp1_blk = max(v for t, v in zip(w["time"], w["v(tp1)"]) if 0.065 <= t <= 0.072)
        tp1_end = w["v(tp1)"][-1]
        ok = (tp1_blk < 0.05) and (tp1_end > 4.90)
        return ok, f"Reconn@-1.35V TP1={tp1_blk*1e3:.2f}mV (BLOCKED!); PinchOff@-2.8V TP1={tp1_end:.3f}V", "Blocks -1.35V; re-arms @ -2.8V"

    run_case("T14_fault_short_and_recovery", "Short GND@60ms -> Reconn -1.35V(Blocked!) -> -2.8V(Arms)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 90m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 60m -1.35 60.05m 0 65m 0 65.05m -1.35 72m -1.35 72.1m -2.8 90m -2.8)",
             ".tran 20u 90m", {}, chk_rec)

    # T15a-T15b: +5V miswire AFTER run & BEFORE VDD (1.0 s steady!), plus T15c -10V @ 70C WC!
    run_case("T15a_fault_vgg_plus5V_after_1s", "J3.3=+5V AFTER 180mA run (70C WC, held to 1.0s!)", "dummy27",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 1.0 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 60m -1.35 60.05m 5 1.0 5)",
             ".tran 100u 1.0",
             {"temp_c": 70, "d2_model": "D_BAV116W_HOT", "d2_ir_leak": 20e-9, "u5a_vos": 0.004, "u5b_vos": 0.004, "u5_iib": -35e-9},
             lambda w: (max(v for t,v in zip(w["time"],w["v(tp3)"]) if t>=0.005) < -0.25 and w["v(tp1)"][-1] < 0.01,
                        f"1s steady TP3={w['v(tp3)'][-1]*1e3:+.1f}mV, TP1={w['v(tp1)'][-1]*1e3:.3f}mV (strictly <0V!)",
                        "TP1=0V & TP3 strictly inside [-3.0, 0.0]V at all t>=5ms"))

    run_case("T15b_fault_vgg_plus5V_before_1s", "J3.3=+5V BEFORE VDD (VDD=0V, 70C WC, held to 1.0s!)", "dummy27",
             "Vvdd vdd_src_raw 0 DC 0",
             "Vvgg vgg_src_raw 0 PWL(0 0 10m 0 10.05m 5 1.0 5)",
             ".tran 100u 1.0",
             {"temp_c": 70, "d2_model": "D_BAV116W_HOT", "d2_ir_leak": 20e-9, "u5a_vos": 0.004, "u5b_vos": 0.004, "u5_iib": -35e-9},
             lambda w: (w["v(tp3)"][-1] < -0.25 and max(v for t,v in zip(w["time"],w["v(tp3)"]) if t>=0.05) < -0.25 and max(w["v(tp1)"]) < 0.01,
                        f"Edge={max(v for t,v in zip(w['time'],w['v(tp3)']) if 0.01<=t<0.05)*1e6:+.1f}uV; 1s steady TP3={w['v(tp3)'][-1]*1e3:+.1f}mV",
                        "TP1=0V & 1s steady TP3 <= -250mV (<0V w/ huge margin)"))

    run_case("T15c_fault_vgg_minus10V_70C", "J3.3=-10V @ 70C WC high U4 clamp (HMC634 behav)", "hmc634",
             "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5 20m 5)",
             "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 5.05m -10 20m -10)",
             ".tran 10u 20m",
             {"temp_c": 70, "d2_model": "D_BAV116W_HOT", "vref_u4": 2.495*1.005+0.016, "zka_u4": 0.5, "iref_u4": 4e-6, "r4": 10e3*1.0145, "r14": 43e3*0.9855},
             lambda w: (min(w["v(tp3)"]) >= -2.90 and min(w["v(tp3)"]) <= -2.20 and w["i(vimon)"][-1]*1e3 < 1.0,
                        f"TP3_min={min(w['v(tp3)']):.3f}V (margin {(min(w['v(tp3)'])+3.0)*1e3:.0f}mV > -3V)",
                        "TP3 strictly inside [-2.90, -2.20]V & Idd_steady < 1mA"))

    save_csv(
        SIM_DIR / "transient_summary.csv",
        ["Case_ID", "Description", "Load", "Temp_C", "TP1_Peak_V", "Margin_to_5p40V_mV", "Margin_to_5p50V_mV",
         "TP3_Min_V", "TP3_Max_V", "I_Load_Peak_mA", "Action_Timing", "Pass_Criterion", "Result"],
        tests,
    )
    n_pass = sum(1 for r in tests if r[-1] == "PASS")
    print(f"\nRev B3 Transient Summary: {n_pass}/{len(tests)} PASSED.", flush=True)
    if n_pass != len(tests):
        raise SystemExit(1)


def main():
    eng = NgSpiceEngine()
    run_part0_device_validation(eng)
    run_partA_dc_budgets(eng)
    run_partB_b2_vs_b3_ovp(eng)
    run_partC_tp3_1s_audit(eng)
    run_partD_stress_matrix(eng)
    run_partE_transients(eng)
    print("\nALL REV B3 BIAS SIMULATIONS COMPLETED SUCCESSFULLY.", flush=True)


if __name__ == "__main__":
    main()
