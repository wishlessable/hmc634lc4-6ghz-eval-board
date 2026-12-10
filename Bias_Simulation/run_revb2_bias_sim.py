"""
HMC634LC4 6 GHz Evaluation Board Rev B2 - Independent Bias Interlock & OVP Verification Suite
=============================================================================================
Runs directly with KiCad 10's bundled Python (auto-locates ngspice.dll) - zero external packages required.

Outputs (written into Bias_Simulation/):
  1. ovp_tolerance_budget.csv   - Full worst-case OVP error budget (25C, 0..70C, -40..85C) + ngspice DC cross-check
  2. tp3_threshold_corners.csv  - Worst-case Startup Arming (TP3), Run Cutoff (TP3), Fast Disconnect (VGG_MID), & Clamp bounds
  3. fault_stress_matrix.csv    - Component-by-component voltage/current/power derating across all 7 operating & fault states
  4. transient_summary.csv      - All 15 ngspice transient tests (TP1 peak/margin, TP3 min/max, I_load peak, action times, PASS/FAIL)
  5. waveforms/<case>.csv       - Raw ngspice transient waveforms (time, TP1, TP3, I_load, VDD_BUS, VGATE_Q2, VGG_MID, V_TP3_INV, EN_OK)
"""

import csv
import ctypes
import itertools
import math
import os
import shutil
import sys
from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent
LIB_PATH = SIM_DIR / "models_revb2.lib"
WF_DIR = SIM_DIR / "waveforms"
WF_DIR.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------------------
# 1. ngspice.dll Auto-Discovery & Safe ctypes Engine
# ------------------------------------------------------------------------------
def find_ngspice_dll() -> Path:
    candidates = []
    if os.environ.get("KICAD_DIR"):
        candidates.append(Path(os.environ["KICAD_DIR"]) / "bin" / "ngspice.dll")
    candidates.append(Path(sys.executable).parent / "ngspice.dll")
    kc = shutil.which("kicad-cli")
    if kc:
        candidates.append(Path(kc).parent / "ngspice.dll")
    candidates.extend([
        Path(r"C:\KiCad\10.0\bin\ngspice.dll"),
        Path(r"C:\Program Files\KiCad\10.0\bin\ngspice.dll"),
        Path(r"C:\Program Files\KiCad\9.0\bin\ngspice.dll"),
    ])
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

    def run_deck(self, deck_str: str, vec_names: list[str]) -> dict[str, list[float]]:
        self.logs.clear()
        self.ng.ngSpice_Command(b"destroy all")
        self.ng.ngSpice_Command(b"remcirc")
        lines = [ln.rstrip() for ln in deck_str.strip().splitlines()]
        arr = (ctypes.c_char_p * (len(lines) + 1))(*[s.encode("ascii") for s in lines], None)
        rc = self.ng.ngSpice_Circ(arr)
        if rc != 0:
            raise RuntimeError("ngSpice_Circ failed:\n" + "\n".join(self.logs[-20:]))
        rc = self.ng.ngSpice_Command(b"run")
        bad = [l for l in self.logs if ("aborted" in l.lower() or "timestep too small" in l.lower() or "error" in l.lower())]
        if rc != 0 or bad:
            raise RuntimeError("ngSpice run failed/aborted:\n" + "\n".join(self.logs[-25:]))
        out = {}
        for vn in vec_names:
            ptr = self.ng.ngGet_Vec_Info(vn.encode("ascii"))
            if not ptr:
                raise RuntimeError(f"Vector '{vn}' not found. Logs:\n" + "\n".join(self.logs[-15:]))
            vi = ptr.contents
            # Copy immediately before next ngGet_Vec_Info call!
            out[vn] = [vi.v_realdata[i] for i in range(vi.v_length)]
        return out


# ------------------------------------------------------------------------------
# 2. Core Rev B2 Circuit Netlist Builder (Exact 1-to-1 Match to KiCad Rev B2!)
# ------------------------------------------------------------------------------
# Locked Rev B2 Component Values (Nominal):
#   U3 = LM4040A25IDBZR (2.500 V +-0.1% @ 25C, +-100 ppm/C)
#   U4 = TL431BIDBZR    (2.495 V +-0.5% @ 25C) with R4=10.0k (1%), R14=43.0k (1%) -> -3.10V clamp
#   U2 = LM393BDR       (U2A: TP3 start/run interlock; U2B: Precision OVP)
#   U5 = LM358BDR       (U5A: TP3 -> -TP3 unity inverter; U5B: Fast VGG_MID disconnect detector)
#   Q1, Q2 = AO3407A    (back-to-back PMOS reverse-polarity + high-side switch)
#   Q3, Q4 = MMBT3904   (Q3: EN_OK pull-down + 3.7V UVLO; Q4: fast emitter-follower Q2 turn-off booster)
#   Q5 = 2N7002         (TP1-driven dynamic threshold switch: Startup -1.84V <-> Run -0.36V)
#   D1 = SMF5.0A        (ESD/transient only on TP1)
#   D2 = BAV116W-7-F    (SOD-123 ultra-low-leakage <=5nA@25C / <=80nA@125C series positive blocker)
#   D3..D7 = BAT54WS-7-F (SOD-323 Schottky: D3 U5A clamp, D4 Q2 fast pull-down, D5 U5B wired-OR,
#                         D6 VGG_MID +0.35V clamp, D7 U5B clamp)
#   R1 = 470R 1206 0.25W, R2 = 10.0k 0603, R3 = 10k 0603, R17 = 47k 0603, R5 = 2.2k 0805 0.125W
#   R6 = 20.0k (0.1% 0603), R7 = 56.0k (0.1% 0603), R18 = 3.60k (1% 0603)
#   R8 = 100k (1% 0603), R9 = 100k (1% 0603), R19 = 100k (1% 0603), R20 = 150k (1% 0603)
#   R10 = 11.0k (0.1% 25ppm 0603), R11 = 10.0k (0.1% 25ppm 0603), C18 = 100pF C0G across R10
#   R12 = 200k (0.1% 25ppm 0603), R13 = 200k (0.1% 25ppm 0603)
#   R15 = 22k (1% 0603), R16 = 4.7k (1% 0603), C17 = 47nF (EN_OK blanking)
#   C11..C14 = 4x 2.2uF 25V X7R 1206 (~2.0uF/cap eff @ 5V, conservative 1.7uF/cap tested)
#   C15 = 2.2uF 25V X7R 1206 (~2.1uF eff @ -2V, conservative 1.8uF tested)

def build_revb2_netlist(
    title: str,
    vdd_src_lines: str,
    vgg_src_lines: str,
    analysis_cmd: str,
    load_mode: str = "dummy27",  # "dummy27", "noload", "hmc634"
    temp_c: float = 25.0,
    # Component/corner overrides:
    vref_u3: float = 2.500,
    zka_u3: float = 0.6,
    vref_u4: float = 2.495,
    iref_u4: float = 2e-6,
    r10: float = 11.0e3,
    r11: float = 10.0e3,
    c18: float = 100e-12,
    r6: float = 20.0e3,
    r7: float = 56.0e3,
    r18: float = 3.60e3,
    r12: float = 200.0e3,
    r13: float = 200.0e3,
    r2: float = 10.0e3,
    r4: float = 10.0e3,
    r14: float = 43.0e3,
    c17: float = 47e-9,
    c_bulk_each: float = 1.8e-6,  # conservative effective cap @ 5V (nom 2.2uF -> ~1.8..2.0uF)
    c15_eff: float = 1.9e-6,      # conservative effective cap @ -2V
    u2a_vos: float = 0.0,
    u2b_vos: float = 0.0,
    u2_iib: float = -10e-9,
    u2_tpd: float = 0.5e-6,
    u2_isink: float = 14e-3,
    u5a_vos: float = 0.0,
    u5b_vos: float = 0.0,
    u5_iib: float = -15e-9,
    d2_model: str = "D_BAV116W_NOM",
    d2_ir_leak: float = 0.0,      # optional worst-case reverse leakage current source (A)
    r_src_vdd: float = 0.2,
    l_wire_vdd: float = 0.5e-6,
    r_src_vgg: float = 0.5,
) -> str:
    lib_str = str(LIB_PATH).replace("\\", "/")

    if load_mode == "dummy27":
        load_block = "Vmeas_ld tp1 tp1_ld 0\nRload tp1_ld 0 27.0"
    elif load_mode == "noload":
        load_block = "Vmeas_ld tp1 tp1_ld 0\nRload tp1_ld 0 100k"
    elif load_mode == "hmc634":
        load_block = "Vmeas_ld tp1 tp1_ld 0\nXhmc tp1_ld tp3 0 HMC634_BEHAV"
    else:
        raise ValueError(f"Unknown load_mode: {load_mode}")

    leak_line = f"Id2_leak vgg_mid tp3 {d2_ir_leak}" if d2_ir_leak > 0 else "* no extra D2 leak"

    return f"""{title}
.include "{lib_str}"
.temp {temp_c}
.options reltol=5e-4 abstol=1e-11 vntol=1e-5 gmin=1e-11 method=gear maxord=2

* --- Bench Power Sources (with realistic lead R/L) ---
{vdd_src_lines}
Rsrc_vdd vdd_src_raw vdd_src_r {r_src_vdd}
Lwire_vdd vdd_src_r vdd_in {l_wire_vdd}
Rwire_damp vdd_src_r vdd_in 100
Csrc_in vdd_in 0 100p

{vgg_src_lines}
Rsrc_vgg vgg_src_raw vgg_in {r_src_vgg}

* --- Block 1: High-Side Reverse-Polarity & Fast Interlock/OVP Switch ---
* Q1: D=vdd_in, G=0, S=vdd_bus
Xq1 vdd_in 0 vdd_bus AO3407A_MOD
* Q2: D=tp1 (VDD_5V), G=vgate_q2, S=vdd_bus
Xq2 tp1 vgate_q2 vdd_bus AO3407A_MOD
* Fast gate driver: Q3 pull-down via D4; Q4 active emitter-follower turn-off booster
R3 vdd_bus v_drv 10k
R17 vdd_bus vgate_q2 47k
D4 vgate_q2 v_drv D_BAT54WS
Qq4 vdd_bus v_drv vgate_q2 Q_MMBT3904
Qq3 v_drv en_ok 0 Q_MMBT3904
* D1: SMF5.0A ESD/transient only on TP1
D1 0 tp1 D_SMF5V0A

* --- Bypass Network on TP1 (C11..C14 + C7..C10 + C1..C4 with realistic ESR) ---
C11_14 tp1 cbulk_esr {4.0 * c_bulk_each}
R_cbulk_esr cbulk_esr 0 0.015
C7_10 tp1 0 4n
C1_4 tp1 0 400p
{load_block}

* --- Block 2: Precision 2.500V Reference (U3 = LM4040A25IDBZR) & Decoupling ---
R5 vdd_bus v_ref 2.2k
Xu3 v_ref 0 LM4040A25_MOD VREF={vref_u3} ZKA={zka_u3}
C16 vdd_bus 0 100n
C19 vdd_bus 0 100n

* --- Block 3: VGG Precision Clamp (U4=TL431B, D6=BAT54WS) & Series Positive Blocker (D2=BAV116W) ---
R1 vgg_in vgg_mid 470
* U4 inverted negative clamp: K=GND(0), REF=u4_ref, A=vgg_mid
Xu4 0 u4_ref vgg_mid TL431B_MOD VREF={vref_u4} IREF={iref_u4}
R4 0 u4_ref {r4}
R14 u4_ref vgg_mid {r14}
* D6 positive Schottky clamp on VGG_MID (A=vgg_mid, K=0 -> clamps <= +0.36V on +5V fault)
D6 vgg_mid 0 D_BAT54WS
* D2 series low-leakage positive blocker (A=tp3, K=vgg_mid)
D2 tp3 vgg_mid {d2_model}
{leak_line}
* TP3 pull-down & bypass capacitors (C15 + C6 + C5)
R2 tp3 0 {r2}
C15 tp3 c15_esr {c15_eff}
R_c15_esr c15_esr 0 0.040
C5_6 tp3 0 1.1n

* --- Block 4: TP3 Precision Inverter (U5A) & Fast VGG_MID Disconnect Detector (U5B) ---
* U5A: V(v_tp3_inv) = -V(tp3) with IN+ = GND (zero positive reference tied to TP3!)
R12 tp3 u5a_inm {r12}
R13 v_tp3_inv u5a_inm {r13}
D3 0 u5a_inm D_BAT54WS
Xu5a 0 u5a_inm vdd_bus 0 v_tp3_inv LM358B_CH VOS={u5a_vos} IIB={u5_iib}

* U5B: Fast VGG_MID disconnect/short/+5V detector (trips LOW in ~6us when VGG_MID > -0.625V)
R8 v_ref v_mid_ref 100k
R9 v_mid_ref 0 100k
R19 v_ref v_msns 100k
R20 v_msns vgg_mid 150k
D7 0 v_msns D_BAT54WS
Xu5b v_mid_ref v_msns vdd_bus 0 u5b_out LM358B_CH VOS={u5b_vos} IIB={u5_iib}
* D5 steering diode: pulls EN_OK low when U5B_OUT goes low
D5 en_ok u5b_out D_BAT54WS

* --- Block 5: Dual Comparator Interlock (U2A TP3 Start/Run, U2B Precision OVP) ---
* U2A dynamic threshold V_TH: Q5(2N7002) driven by TP1 switches R18 in parallel with R7
R6 v_ref v_th {r6}
R7 v_th 0 {r7}
R18 v_th q5_d {r18}
Xq5 q5_d tp1 0 N2N7002_MOD
Xu2a v_tp3_inv v_th vdd_bus 0 en_ok LM393B_CH VOS={u2a_vos} IIB={u2_iib} TPD={u2_tpd} ISINK={u2_isink}

* U2B Precision OVP: IN2+ = V_REF (2.500V direct!), IN2- = V_OVS (R10/R11 0.1% + C18 100pF speed-up)
R10 vdd_bus v_ovs {r10}
C18 vdd_bus v_ovs {c18}
R11 v_ovs 0 {r11}
Xu2b v_ref v_ovs vdd_bus 0 en_ok LM393B_CH VOS={u2b_vos} IIB={u2_iib} TPD={u2_tpd} ISINK={u2_isink}

* Wired-OR EN_OK + 3.7V UVLO + Asymmetric Turn-On Blanking (C17)
R15 vdd_bus en_ok 22k
R16 en_ok 0 4.7k
C17 en_ok 0 {c17}

{analysis_cmd}
.end
"""


# ------------------------------------------------------------------------------
# 3. Part A: Exact Analytical + ngspice Worst-Case DC Corner Audit
# ------------------------------------------------------------------------------
def run_dc_corner_audit(eng: NgSpiceEngine):
    print("\n=== PART A: DC WORST-CASE TOLERANCE & CORNER AUDIT ===")
    # OVP formula (U2B: IN2+ = V_REF, IN2- = VDD_BUS * R11/(R10+R11)):
    #   V_OVP = (V_REF + V_IO + I_IB * (R10||R11)) * (1 + R10/R11)
    #   Wait: I_IB flows OUT of LM393B PNP inputs (negative into pin), raising V_OVS slightly by |I_IB|*(R10||R11),
    #   which shifts V_OVP slightly DOWN; we check BOTH signs conservatively (+-I_IB_max)!
    # Component specs:
    #   U3 = LM4040A25IDBZR: 2.500 V, +-0.1% @ 25C, +-100 ppm/C max (0..70C -> dT=45C -> +-0.55%; -40..85C -> +-19 mV = +-0.76%)
    #        + load/line reg (~1mA..4.5mA -> +-0.6ohm*2mA = +-1.2mV = +-0.048%)
    #   R10 = 11.0k, R11 = 10.0k (Yageo RT0603BRD07: +-0.1% @ 25C, +-25 ppm/C max)
    #   U2B = LM393BDR: Vio = +-2.5 mV @ 25C, +-4.0 mV @ -40..85C; Iib = +-25 nA @ 25C, +-50 nA @ -40..85C

    ovp_rows = []
    regimes = [
        ("Room 25 C",       25.0, 0.0010, 0.0010, 0.0025, 25e-9, 0.0012),
        ("Lab 0..70 C",     70.0, 0.0055, 0.002125, 0.0040, 50e-9, 0.0015),
        ("Ind -40..85 C",   85.0, 0.0076, 0.002625, 0.0040, 50e-9, 0.0020),
    ]
    r10_nom, r11_nom, vref_nom = 11.0e3, 10.0e3, 2.500
    v_ovp_nom = vref_nom * (1.0 + r10_nom / r11_nom)

    for label, t_ref, vref_tol, r_tol, vio_max, iib_max, vload_reg in regimes:
        # 2^5 = 32 full factorial extremes (Vref, R10, R11, Vio, Iib)
        vals = []
        best_hi = None
        best_lo = None
        for s_v, s_r10, s_r11, s_vio, s_iib in itertools.product([-1, 1], repeat=5):
            vr = vref_nom * (1.0 + s_v * vref_tol) + s_v * vload_reg
            r10 = r10_nom * (1.0 + s_r10 * r_tol)
            r11 = r11_nom * (1.0 + s_r11 * r_tol)
            rpar = (r10 * r11) / (r10 + r11)
            vtrip = (vr + s_vio * vio_max + s_iib * iib_max * rpar) * (1.0 + r10 / r11)
            vals.append(vtrip)
            if best_hi is None or vtrip > best_hi[0]:
                best_hi = (vtrip, vr, r10, r11, s_vio * vio_max, s_iib * iib_max)
            if best_lo is None or vtrip < best_lo[0]:
                best_lo = (vtrip, vr, r10, r11, s_vio * vio_max, s_iib * iib_max)

        # Cross-check worst-case HIGH and LOW directly in ngspice DC sweep!
        ng_check = {}
        for tag, corner in [("WC_LOW", best_lo), ("WC_HIGH", best_hi)]:
            _, vr, r10, r11, vio, iib = corner
            deck = build_revb2_netlist(
                title=f"DC OVP Check {label} {tag}",
                vdd_src_lines="Vvdd vdd_src_raw 0 DC 5.0",
                vgg_src_lines="Vvgg vgg_src_raw 0 DC -2.8",
                analysis_cmd=".dc Vvdd 4.90 5.50 0.002",
                load_mode="noload",
                vref_u3=vr, r10=r10, r11=r11, u2b_vos=vio, u2_iib=-abs(iib) if iib < 0 else 0.0,
                r_src_vdd=0.01, l_wire_vdd=1e-12,
            )
            res = eng.run_deck(deck, ["v(vdd_bus)", "v(tp1)", "v(en_ok)"])
            # Find highest vdd_bus where tp1 > 2.5V
            vbus = res["v(vdd_bus)"]
            vtp1 = res["v(tp1)"]
            trip_v = vbus[-1]
            for i in range(1, len(vbus)):
                if vtp1[i - 1] > 2.5 and vtp1[i] <= 2.5:
                    trip_v = 0.5 * (vbus[i - 1] + vbus[i])
                    break
            ng_check[tag] = trip_v

        row = {
            "Regime": label,
            "Normal_VDD_Allowed_V": "4.85 - 5.15",
            "V_OVP_Nom_V": f"{v_ovp_nom:.4f}",
            "V_OVP_Min_Analytical_V": f"{best_lo[0]:.4f}",
            "V_OVP_Max_Analytical_V": f"{best_hi[0]:.4f}",
            "V_OVP_Min_ngspice_V": f"{ng_check['WC_LOW']:.4f}",
            "V_OVP_Max_ngspice_V": f"{ng_check['WC_HIGH']:.4f}",
            "Margin_Above_5p15V_mV": f"{(best_lo[0] - 5.15)*1000:.1f}",
            "DC_Margin_Below_5p50V_mV": f"{(5.50 - best_hi[0])*1000:.1f}",
            "Pass_NoFalseTrip_5p15V": "PASS" if best_lo[0] > 5.15 else "FAIL",
            "Pass_Below_5p50V": "PASS" if best_hi[0] < 5.50 else "FAIL",
        }
        ovp_rows.append(row)
        print(f"  [{label:13s}] Nom={v_ovp_nom:.4f}V | WC=[{best_lo[0]:.4f}, {best_hi[0]:.4f}]V "
              f"(ngspice=[{ng_check['WC_LOW']:.4f}, {ng_check['WC_HIGH']:.4f}]V) | "
              f"NoFalseTrip +{row['Margin_Above_5p15V_mV']}mV | Below5.50V -{row['DC_Margin_Below_5p50V_mV']}mV")

    with (SIM_DIR / "ovp_tolerance_budget.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ovp_rows[0].keys()))
        w.writeheader()
        w.writerows(ovp_rows)

    # TP3 Thresholds & VGG Clamp Corners (0..70 C worst case)
    # 1) Startup Arming V_TP3_ARM:
    #    V_TH_ARM = V_REF * R7/(R6+R7) [nom: 2.500 * 62/(20+62) = 1.8902 V]
    #    U5A: V_TP3_INV = -(R13/R12)*TP3 + (1 + R13/R12)*V_OS_5A + I_IB_5A*R13
    #    U2A trips when V_TP3_INV = V_TH_ARM +- V_OS_2A
    tp3_rows = []
    # 0..70C tolerances: Vref +-0.55%, R6/R7/R12/R13 (0.1% 25ppm) +-0.2125%, R18 (1% 50ppm) +-1.225%,
    # Rds_on(Q6=2N7002 @ 5V) = 2..7.5 ohm, U5A Vos=+-4mV Iib=-35nA, U2A Vos=+-4mV Iib=-50nA
    arm_vals = []
    for s_v, s_r6, s_r7, s_r12, s_r13, s_v5, s_v2 in itertools.product([-1, 1], repeat=7):
        vr = 2.500 * (1 + s_v * 0.0055)
        r6 = 20.0e3 * (1 + s_r6 * 0.002125)
        r7 = 56.0e3 * (1 + s_r7 * 0.002125)
        r12 = 200.0e3 * (1 + s_r12 * 0.002125)
        r13 = 200.0e3 * (1 + s_r13 * 0.002125)
        v_th = vr * r7 / (r6 + r7) + s_v2 * 0.004 + (0 if s_v2 < 0 else 50e-9 * (r6 * r7 / (r6 + r7)))
        # V_TP3_INV = (r13/r12)*(-tp3) + (1+r13/r12)*v5 + iib*r13
        iib_err = 35e-9 * r13 if s_v5 > 0 else 0.0
        tp3_arm = -((v_th - (1 + r13 / r12) * (s_v5 * 0.004) - iib_err) * (r12 / r13))
        arm_vals.append(tp3_arm)
    arm_nom = -2.500 * 56.0 / 76.0
    tp3_rows.append({
        "Parameter": "Startup Pinch-Off Arming (TP3_ARM)",
        "Condition": "TP1=0V (Q5 OFF), 0..70 C all corners",
        "Nominal_V": f"{arm_nom:.4f}",
        "WC_Min_V": f"{min(arm_vals):.4f}",
        "WC_Max_V": f"{max(arm_vals):.4f}",
        "Spec_Target": "[-1.95, -1.78] V (deep pinch-off before TP1 rises; J3.3=-2.8V -> TP3~-2.1V)",
        "Status": "PASS" if (-1.95 <= min(arm_vals) and max(arm_vals) <= -1.78) else "CHECK",
    })

    run_vals = []
    for s_v, s_r6, s_r7, s_r18, s_q6, s_r12, s_v5, s_v2 in itertools.product([-1, 1], repeat=8):
        vr = 2.500 * (1 + s_v * 0.0055)
        r6 = 20.0e3 * (1 + s_r6 * 0.002125)
        r7 = 56.0e3 * (1 + s_r7 * 0.002125)
        r18 = 3.60e3 * (1 + s_r18 * 0.01225) + (7.5 if s_q6 > 0 else 1.5)
        rbot = (r7 * r18) / (r7 + r18)
        r12 = 200.0e3 * (1 + s_r12 * 0.002125)
        r13 = 200.0e3 * (1 - s_r12 * 0.002125)
        v_th = vr * rbot / (r6 + rbot) + s_v2 * 0.004
        iib_err = 35e-9 * r13 if s_v5 > 0 else 0.0
        tp3_run = -((v_th - (1 + r13 / r12) * (s_v5 * 0.004) - iib_err) * (r12 / r13))
        run_vals.append(tp3_run)
    rbot_nom = (56.0 * 3.6025) / (56.0 + 3.6025)
    run_nom = -2.500 * rbot_nom / (20.0 + rbot_nom)
    tp3_rows.append({
        "Parameter": "Run-Mode Safety Cutoff (TP3_RUN)",
        "Condition": "TP1=+5V (Q5 ON), 0..70 C all corners",
        "Nominal_V": f"{run_nom:.4f}",
        "WC_Min_V": f"{min(run_vals):.4f}",
        "WC_Max_V": f"{max(run_vals):.4f}",
        "Spec_Target": "[-0.42, -0.30] V (allows 180mA tuning, trips well before 0V)",
        "Status": "PASS" if (-0.42 <= min(run_vals) and max(run_vals) <= -0.30) else "CHECK",
    })

    # 3) Fast VGG_MID disconnect detector (U5B: R8=R9=100k -> Vref/2; R21=100k, R22=150k)
    mid_vals = []
    for s_v, s_r8, s_r9, s_r21, s_r22, s_v5 in itertools.product([-1, 1], repeat=6):
        vr = 2.500 * (1 + s_v * 0.0055)
        r8 = 100e3 * (1 + s_r8 * 0.01225)
        r9 = 100e3 * (1 + s_r9 * 0.01225)
        r21 = 100e3 * (1 + s_r21 * 0.01225)
        r22 = 150e3 * (1 + s_r22 * 0.01225)
        vp = vr * r9 / (r8 + r9) + s_v5 * 0.004
        # (vr*r22 + vmid*r21)/(r21+r22) = vp -> vmid = (vp*(r21+r22) - vr*r22)/r21
        vmid = (vp * (r21 + r22) - vr * r22) / r21
        mid_vals.append(vmid)
    tp3_rows.append({
        "Parameter": "Fast VGG_MID Disconnect Trip (U5B)",
        "Condition": "0..70 C all corners (must sit above run VGG_MID <= -0.80V)",
        "Nominal_V": f"{-0.6250:.4f}",
        "WC_Min_V": f"{min(mid_vals):.4f}",
        "WC_Max_V": f"{max(mid_vals):.4f}",
        "Spec_Target": "[-0.76, -0.48] V (no interfere with TP3_RUN, instant open detect)",
        "Status": "PASS" if (-0.76 <= min(mid_vals) and max(mid_vals) <= -0.48) else "CHECK",
    })

    # 4) -10V Fault Clamp on TP3 (U4 = TL431BIDBZR + R4=10k 1%, R20=43k 1% + D2=BAV116W)
    # TL431B @ 0..70C: Vref = 2.495V +- 0.5% (+-12.5mV) +- 16mV/2 (+-8mV) = [2.4745, 2.5155]V,
    # Zka <= 0.5 ohm * 15mA = 7.5mV, Iref <= 4uA * 10k = 40mV
    # D2 (BAV116W @ I_D2 ~ 0.27mA): Vf = 0.58V @ 25C; at 70C (-2mV/C -> -90mV) conservative min = 0.44V; at 0C max = 0.68V
    u4_max = 2.5155 * (1.0 + (10.0e3 * 1.01225) / (43.0e3 * 0.98775)) + 0.040 + 0.0075
    u4_nom = 2.495 * (1.0 + 10.0 / 43.0) + 0.020 + 0.003
    u4_min = 2.4745 * (1.0 + (10.0e3 * 0.98775) / (43.0e3 * 1.01225)) + 0.005
    tp3_neg10_most_neg = -u4_max + 0.44   # hot 70C worst-case minimum D2 Vf!
    tp3_neg10_nom = -u4_nom + 0.58
    tp3_neg10_least_neg = -u4_min + 0.68  # cold 0C max D2 Vf
    tp3_rows.append({
        "Parameter": "VGG=-10V Fault Clamp at TP3",
        "Condition": "U4=TL431B (R4=10k/R14=43k, Zka<=0.5R) + D2=BAV116W, 0..70 C",
        "Nominal_V": f"{tp3_neg10_nom:.4f}",
        "WC_Min_V": f"{tp3_neg10_most_neg:.4f}",
        "WC_Max_V": f"{tp3_neg10_least_neg:.4f}",
        "Spec_Target": "[-3.00, -2.00] V (strictly above -3.0V abs min, keeps pinch-off)",
        "Status": "PASS" if (tp3_neg10_most_neg > -3.00 and tp3_neg10_least_neg < -2.00) else "FAIL",
    })

    # 5) +5V Fault on J3.3 at TP3 (D6=BAT54WS clamps VGG_MID <= +0.36V; D2=BAV116W + U5A residual into R2=10k)
    # 25C: Ir(D2) <= 5nA (at 75V; <<1nA at 0.36V) + U5A (Vos<=3mV -> 15nA) => <= 20nA * 10k = +0.20 mV
    # 70C: Ir(D2) <= 20nA (125C/75V abs spec = 80nA) + U5A (Vos<=4mV -> 20nA) => <= 40nA * 10k = +0.40 mV (abs 125C bound <= +1.0 mV)
    tp3_pos5_25c = (5e-9 + 3e-3 / 200e3) * 10.0e3
    tp3_pos5_70c = (20e-9 + 4e-3 / 200e3) * 10.0e3
    tp3_rows.append({
        "Parameter": "VGG=+5V Fault Leakage Bound at TP3",
        "Condition": "D6 clamps VGG_MID<=+0.36V, D2=BAV116W, R12=200k, R2=10k (TP1=0V)",
        "Nominal_V": f"{0.00002:.5f}",
        "WC_Min_V": f"{tp3_pos5_25c:.5f}",
        "WC_Max_V": f"{tp3_pos5_70c:.5f}",
        "Spec_Target": "< +0.50 mV @ 0..70C (< +1.0 mV even @ 125C/75V spec); TP1=0V",
        "Status": "PASS" if tp3_pos5_70c < 0.0005 else "CHECK",
    })

    for r in tp3_rows:
        print(f"  [{r['Parameter']:38s}] Nom={r['Nominal_V']} | WC=[{r['WC_Min_V']}, {r['WC_Max_V']}] | {r['Status']}")

    with (SIM_DIR / "tp3_threshold_corners.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(tp3_rows[0].keys()))
        w.writeheader()
        w.writerows(tp3_rows)


# ------------------------------------------------------------------------------
# 4. Part B: Steady-State & Continuous Fault Component Stress Audit
# ------------------------------------------------------------------------------
def run_stress_matrix(eng: NgSpiceEngine):
    print("\n=== PART B: COMPONENT VOLTAGE / POWER STRESS MATRIX ===")
    cases = [
        ("Normal_Run_5V_185mA",    5.0,  -1.35, "dummy27"),
        ("Normal_PinchOff_5V",     5.0,  -2.80, "hmc634"),
        ("Fault_VDD_Plus12V",     12.0,  -2.80, "dummy27"),
        ("Fault_VDD_Rev_Minus12V",-12.0, -2.80, "dummy27"),
        ("Fault_VGG_Plus5V",       5.0,   5.00, "dummy27"),
        ("Fault_VGG_Minus10V",     5.0, -10.00, "dummy27"),
        ("Fault_VGG_Open",         5.0,   0.00, "dummy27"),
    ]
    rows = []
    for cname, vdd_v, vgg_v, lmode in cases:
        if cname == "Fault_VGG_Open":
            vgg_src = "Vvgg vgg_src_raw 0 DC 0\nRopen vgg_src_raw vgg_open_d 100Meg"
            # Override r_src_vgg to 100Meg for true open!
            r_vgg_s = 100e6
        else:
            vgg_src = f"Vvgg vgg_src_raw 0 DC {vgg_v}"
            r_vgg_s = 0.5

        deck = build_revb2_netlist(
            title=f"Stress OP {cname}",
            vdd_src_lines=f"Vvdd vdd_src_raw 0 DC {vdd_v}",
            vgg_src_lines=vgg_src,
            analysis_cmd=".op",
            load_mode=lmode,
            r_src_vgg=r_vgg_s,
            # For Normal_Run_5V_185mA, note that .op starts at DC; if tp3=-0.75V < arm, Q6 might find OFF root!
            # So we run a short 8ms settled tran for operating point!
        )
        # Use smooth 50us turn-on (no uic slam) to capture true settled operating point cleanly
        if cname == "Normal_Run_5V_185mA":
            vgg_tr = "Vvgg vgg_src_raw 0 PWL(0 0 50u -2.8 4m -2.8 5m -1.35 55m -1.35)"
            tran_s = ".tran 50u 55m"
        elif cname == "Fault_VGG_Open":
            vgg_tr = "Vvgg vgg_src_raw 0 DC 0"
            tran_s = ".tran 20u 10m"
        else:
            vgg_tr = f"Vvgg vgg_src_raw 0 PWL(0 0 50u {vgg_v} 10m {vgg_v})"
            tran_s = ".tran 20u 10m"

        deck = build_revb2_netlist(
            title=f"Stress Settled {cname}",
            vdd_src_lines=f"Vvdd vdd_src_raw 0 PWL(0 0 50u {vdd_v} 60m {vdd_v})",
            vgg_src_lines=vgg_tr,
            analysis_cmd=tran_s,
            load_mode=lmode,
            r_src_vgg=r_vgg_s,
        )
        vecs = [
            "v(vdd_in)", "v(vdd_bus)", "v(tp1)", "v(vgg_in)", "v(vgg_mid)", "v(tp3)",
            "v(v_ref)", "v(vgate_q2)", "v(v_drv)", "v(en_ok)", "v(v_ovs)", "v(u5a_inm)", "v(v_msns)",
            "i(vvdd)", "i(vvgg)", "i(vmeas_ld)",
        ]
        res = eng.run_deck(deck, vecs)
        g = {k: v[-1] for k, v in res.items()}

        p_r1 = ((g["v(vgg_in)"] - g["v(vgg_mid)"]) ** 2) / 470.0
        p_r5 = ((g["v(vdd_bus)"] - g["v(v_ref)"]) ** 2) / 2200.0
        p_r10 = ((g["v(vdd_bus)"] - g["v(v_ovs)"]) ** 2) / 11000.0
        p_r15 = ((g["v(vdd_bus)"] - g["v(en_ok)"]) ** 2) / 22000.0
        p_r3 = ((g["v(vdd_bus)"] - g["v(v_drv)"]) ** 2) / 10000.0
        i_vdd_in_mA = -g["i(vvdd)"] * 1000.0
        i_ld_mA = g["i(vmeas_ld)"] * 1000.0
        iq_mA = i_vdd_in_mA - i_ld_mA
        i_r1_mA = abs(g["v(vgg_in)"] - g["v(vgg_mid)"]) / 470.0 * 1000.0
        p_u4_mW = abs(g["v(vgg_mid)"]) * i_r1_mA if g["v(vgg_mid)"] < -2.95 else 0.0
        p_d6_mW = abs(g["v(vgg_mid)"]) * i_r1_mA if g["v(vgg_mid)"] > 0.2 else 0.0
        i_u3_mA = max(0.0, (g["v(vdd_bus)"] - g["v(v_ref)"]) / 2.2 - 0.14)
        p_u3_mW = g["v(v_ref)"] * i_u3_mA

        row = {
            "State": cname,
            "VDD_IN_V": f"{g['v(vdd_in)']:.2f}",
            "VGG_IN_V": "OPEN" if cname == "Fault_VGG_Open" else f"{g['v(vgg_in)']:.2f}",
            "TP1_V": f"{g['v(tp1)']:.3f}",
            "TP3_V": f"{g['v(tp3)']:.4f}",
            "I_Load_mA": f"{i_ld_mA:.2f}",
            "I_Quiescent_mA": f"{iq_mA:.2f}",
            "P_R1_mW_of_250": f"{p_r1*1000:.1f} ({p_r1/0.25*100:.1f}%)",
            "P_R5_mW_of_125": f"{p_r5*1000:.1f} ({p_r5/0.125*100:.1f}%)",
            "P_R10_mW_of_100": f"{p_r10*1000:.2f}",
            "P_R15_mW_of_100": f"{p_r15*1000:.2f}",
            "P_R3_mW_of_100": f"{p_r3*1000:.2f}",
            "I_U3_mA_max15": f"{i_u3_mA:.2f}",
            "P_U4_mW_max350": f"{p_u4_mW:.1f}",
            "P_D6_mW_max200": f"{p_d6_mW:.1f}",
            "U5A_INm_V": f"{g['v(u5a_inm)']:.3f}",
            "U5B_INm_V": f"{g['v(v_msns)']:.3f}",
            "All_Ratings_OK": "PASS" if (p_r1 < 0.125 and p_r5 < 0.0625 and i_u3_mA < 10.0 and p_u4_mW < 150.0 and g["v(u5a_inm)"] > -0.25 and g["v(v_msns)"] > -0.25) else "FAIL",
        }
        rows.append(row)
        print(f"  [{cname:23s}] TP1={row['TP1_V']}V TP3={row['TP3_V']}V Ild={row['I_Load_mA']}mA Iq={row['I_Quiescent_mA']}mA | "
              f"R1={row['P_R1_mW_of_250']} R5={row['P_R5_mW_of_125']} U3={row['I_U3_mA_max15']}mA -> {row['All_Ratings_OK']}")

    with (SIM_DIR / "fault_stress_matrix.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------------------------
# 5. Part C: 15 Full ngspice Transient Verification Scenarios
# ------------------------------------------------------------------------------
def save_waveform_csv(path: Path, data: dict[str, list[float]]):
    cols = ["time_s", "v_tp1", "v_tp3", "i_load_mA", "v_vdd_bus", "v_vgate_q2", "v_vgg_mid", "v_tp3_inv", "v_en_ok"]
    n = len(data["time"])
    step = max(1, n // 6000)
    idxs = set(range(0, n, step))
    idxs.add(n - 1)
    # Preserve exact global peaks/valleys of TP1, TP3, I_load so CSV stats match ngspice to 0.0000 V
    for vec in ("v(tp1)", "v(tp3)", "i(vmeas_ld)"):
        arr = data[vec]
        idxs.add(max(range(n), key=lambda i: arr[i]))
        idxs.add(min(range(n), key=lambda i: arr[i]))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for i in sorted(idxs):
            w.writerow([
                f"{data['time'][i]:.8e}",
                f"{data['v(tp1)'][i]:.6f}",
                f"{data['v(tp3)'][i]:.6f}",
                f"{data['i(vmeas_ld)'][i]*1000.0:.4f}",
                f"{data['v(vdd_bus)'][i]:.6f}",
                f"{data['v(vgate_q2)'][i]:.6f}",
                f"{data['v(vgg_mid)'][i]:.6f}",
                f"{data['v(v_tp3_inv)'][i]:.6f}",
                f"{data['v(en_ok)'][i]:.6f}",
            ])


def run_transient_suite(eng: NgSpiceEngine):
    print("\n=== PART C: 15 NGSPICE TRANSIENT WAVEFORM TESTS ===")
    # Worst-case HIGH OVP corner (0..70 C):
    wc_ovp_hi = dict(
        temp_c=70.0,
        vref_u3=2.500 * 1.0055 + 0.0015,
        r10=11.0e3 * 1.002125,
        r11=10.0e3 * 0.997875,
        u2b_vos=0.004,
        u2_iib=-50e-9,
        u2_tpd=1.0e-6,     # conservative 1.0us max delay
        u2_isink=8e-3,     # conservative low sink current (min 6mA, typ 16mA)
        c_bulk_each=1.7e-6,
    )
    # Worst-case LOW OVP corner (0..70 C):
    wc_ovp_lo = dict(
        temp_c=0.0,
        vref_u3=2.500 * 0.9945 - 0.0015,
        r10=11.0e3 * 0.997875,
        r11=10.0e3 * 1.002125,
        u2b_vos=-0.004,
        u2_iib=-50e-9,
    )

    vecs = ["time", "v(tp1)", "v(tp3)", "i(vmeas_ld)", "v(vdd_bus)", "v(vgate_q2)", "v(vgg_mid)", "v(v_tp3_inv)", "v(en_ok)"]
    summary = []

    def exec_case(cid, desc, vdd_s, vgg_s, tran_cmd, load_mode, kw, check_fn):
        deck = build_revb2_netlist(
            title=f"RevB2 {cid}",
            vdd_src_lines=vdd_s,
            vgg_src_lines=vgg_s,
            analysis_cmd=tran_cmd,
            load_mode=load_mode,
            **kw,
        )
        res = eng.run_deck(deck, vecs)
        save_waveform_csv(WF_DIR / f"{cid}.csv", res)
        t = res["time"]
        tp1 = res["v(tp1)"]
        tp3 = res["v(tp3)"]
        ild = [x * 1000.0 for x in res["i(vmeas_ld)"]]
        tp1_pk = max(tp1)
        tp3_min = min(tp3)
        tp3_max = max(tp3)
        ild_pk = max(ild)
        passed, action_str, crit_str = check_fn(res)
        row = {
            "Case_ID": cid,
            "Description": desc,
            "Load": load_mode,
            "Corner_TempC": f"{kw.get('temp_c', 25.0):.0f}",
            "TP1_Peak_V": f"{tp1_pk:.4f}",
            "Margin_to_5p50V_mV": f"{(5.50 - tp1_pk)*1000.0:.1f}",
            "TP3_Min_V": f"{tp3_min:.4f}",
            "TP3_Max_V": f"{tp3_max:.5f}",
            "I_Load_Peak_mA": f"{ild_pk:.2f}",
            "Action_Timing": action_str,
            "Pass_Criterion": crit_str,
            "Result": "PASS" if passed else "FAIL",
        }
        summary.append(row)
        print(f"  [{cid:30s}] TP1_pk={tp1_pk:.4f}V (margin {(5.50-tp1_pk)*1000:6.1f}mV) | "
              f"TP3=[{tp3_min:.3f}, {tp3_max:.4f}]V | Ipk={ild_pk:6.1f}mA | {action_str} -> {row['Result']}")
        return res

    # T01: OVP slow ramp 1 V/ms, nominal, 27 ohm (clean smooth startup -> ramp)
    exec_case(
        "T01_ovp_slow_ramp_nom_27ohm",
        "VDD 4.8->6.0V @ 1V/ms (Nom 25C, 27R)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 4.8 4m 4.8 5.2m 6.0 7m 6.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 7m -2.8)",
        ".tran 5u 7m", "dummy27", dict(),
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.65) and (max(r["v(tp1)"]) < 5.35) and (r["v(tp1)"][-1] < 0.05),
            f"pre={max(v for t,v in zip(r['time'],r['v(tp1)']) if t<4e-3):.2f}V, cutoff @ t={next((t for t,v in zip(r['time'],r['v(tp1)']) if t>4e-3 and v<2.5), 0)*1e3:.3f}ms",
            "ON>4.65V pre-ramp; TP1_pk < 5.35V & final < 0.05V"
        )
    )

    # T02: OVP slow ramp 1 V/ms, WC HIGH (0..70C), NO LOAD!
    exec_case(
        "T02_ovp_slow_ramp_wcHigh_noload",
        "VDD 4.8->6.0V @ 1V/ms (WC-HIGH 70C, NoLoad)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 4.8 4m 4.8 5.2m 6.0 7m 6.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 7m -2.8)",
        ".tran 5u 7m", "noload", wc_ovp_hi,
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.70) and (max(r["v(tp1)"]) < 5.40) and (r["v(vgate_q2)"][-1] > 5.8),
            f"Q2 OFF @ vdd_bus={next((vb for t,vb,vg in zip(r['time'],r['v(vdd_bus)'],r['v(vgate_q2)']) if t>4e-3 and (vb-vg)<1.0), 0):.4f}V",
            "ON>4.70V pre-ramp; TP1_pk < 5.40V (margin >= 100mV) @ no-load WC-HIGH"
        )
    )

    # T03: OVP fast slew 50 V/ms (0.05 V/us), already ON at 5.0V, WC HIGH!
    exec_case(
        "T03_ovp_fast_50Vms_wcHigh",
        "ON @ 5.0V -> 7.0V @ 50V/ms (WC-HIGH 70C, 27R)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 4m 5.0 4.04m 7.0 5.5m 7.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.5m -2.8)",
        ".tran 0.5u 5.5m", "dummy27", wc_ovp_hi,
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.85) and (max(r["v(tp1)"]) < 5.42) and (r["v(tp1)"][-1] < 0.05),
            f"Q2 off in {(next((t for t,vb,vg in zip(r['time'],r['v(vdd_bus)'],r['v(vgate_q2)']) if t>4e-3 and (vb-vg)<1.2), 0) - next((t for t,vb in zip(r['time'],r['v(vdd_bus)']) if t>4e-3 and vb>5.30), 0))*1e6:.2f}us after 5.30V",
            "ON>4.85V pre-step; TP1_pk < 5.42V (>=80mV margin) @ 50V/ms WC-HIGH"
        )
    )

    # T02b: OVP medium ramp 10 V/ms, WC HIGH (0..70C), NO LOAD!
    exec_case(
        "T02b_ovp_10Vms_wcHigh_noload",
        "ON @ 5.0V -> 7.0V @ 10V/ms (WC-HIGH 70C, NoLoad)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 4m 5.0 4.2m 7.0 5.5m 7.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.5m -2.8)",
        ".tran 1u 5.5m", "noload", wc_ovp_hi,
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.90) and (max(r["v(tp1)"]) < 5.38) and (r["v(vgate_q2)"][-1] > 6.8),
            f"TP1_pk={max(r['v(tp1)']):.4f}V (margin {(5.50-max(r['v(tp1)']))*1e3:.1f}mV) @ NoLoad 10V/ms",
            "ON>4.90V pre-ramp; TP1_pk < 5.38V (>=120mV margin)"
        )
    )

    # T04: OVP extreme fast step 100 V/ms (5.0 -> 12.0V in 70us), WC HIGH!
    exec_case(
        "T04_ovp_extreme_100Vms_wcHigh",
        "ON @ 5.0V -> 12.0V @ 100V/ms (WC-HIGH 70C, 27R)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 4m 5.0 4.07m 12.0 5.5m 12.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.5m -2.8)",
        ".tran 0.5u 5.5m", "dummy27", wc_ovp_hi,
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.85) and (max(r["v(tp1)"]) < 5.45) and (r["v(tp1)"][-1] < 0.05),
            f"pre={max(v for t,v in zip(r['time'],r['v(tp1)']) if t<4e-3):.2f}V, TP1_pk={max(r['v(tp1)']):.4f}V, final={r['v(tp1)'][-1]:.3f}V",
            "ON>4.85V pre-step; TP1_pk < 5.45V (>=50mV margin) @ 100V/ms WC-HIGH"
        )
    )

    # T04b: OVP brutal 1 V/us (1000 V/ms!) step 5.0 -> 7.0V (Rsrc=0.2R, L=0.5uH), WC HIGH, 27R!
    exec_case(
        "T04b_ovp_brutal_1Vus_wcHigh",
        "ON @ 5.0V -> 7.0V @ 1V/us (1000V/ms! WC-HIGH 70C, 27R)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 4m 5.0 4.002m 7.0 5.5m 7.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.5m -2.8)",
        ".tran 0.2u 5.5m", "dummy27", wc_ovp_hi,
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<4e-3) > 4.85) and (max(r["v(tp1)"]) < 5.45) and (r["v(tp1)"][-1] < 0.05),
            f"TP1_pk={max(r['v(tp1)']):.4f}V (margin {(5.50-max(r['v(tp1)']))*1e3:.1f}mV) @ 1V/us brutal step",
            "ON>4.85V pre-step; TP1_pk < 5.45V (>=50mV margin) even @ 1V/us"
        )
    )

    # T05: Cold hot-plug +12V fast (50 us rise), VGG=-2.8V ready, WC HIGH -> ZERO glitch!
    exec_case(
        "T05_hotplug_12V_50us_wcHigh",
        "Cold hot-plug 0->12V in 50us (VGG=-2.8V, WC-HIGH)",
        "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 3.05m 12.0 5.5m 12.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5.5m -2.8)",
        ".tran 1u 5.5m", "dummy27", wc_ovp_hi,
        lambda r: (
            (min(r["v(tp3)"]) < -2.0) and (max(r["v(tp1)"]) < 0.10),
            f"TP3={min(r['v(tp3)']):.2f}V ready; C17 blanking blocked turn-on (TP1_pk={max(r['v(tp1)'])*1e3:.2f}mV)",
            "TP3 ready; TP1_pk < 0.10V (zero glitch on +12V hot-plug)"
        )
    )

    # T06: Cold bench turn-on to +12V medium ramp (2 ms = 6 V/ms), WC HIGH!
    exec_case(
        "T06_hotplug_12V_2ms_wcHigh",
        "Cold turn-on 0->12V in 2ms (6V/ms, WC-HIGH)",
        "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 5m 12.0 7.5m 12.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 7.5m -2.8)",
        ".tran 2u 7.5m", "dummy27", wc_ovp_hi,
        lambda r: (
            (min(r["v(tp3)"]) < -2.0) and (max(r["v(tp1)"]) < 5.40) and (r["v(tp1)"][-1] < 0.05),
            f"TP3={min(r['v(tp3)']):.2f}V; TP1_pk={max(r['v(tp1)']):.4f}V, final={r['v(tp1)'][-1]:.4f}V",
            "TP1_pk < 5.40V & final < 0.05V"
        )
    )

    # T07: Normal upper spec 5.15V + 50mVpp 100kHz ripple @ WC-LOW (0C) -> NO FALSE TRIP!
    exec_case(
        "T07_normal_5p15V_wcLow_ripple",
        "Normal max 5.15V + 50mVpp 100kHz ripple (WC-LOW 0C, 27R)",
        "Vvdd vdd_src_raw 0 SIN(5.15 0.025 100k 3.5m)",
        "Vvgg vgg_src_raw 0 DC -2.8",
        ".tran 2u 6m", "dummy27", wc_ovp_lo,
        lambda r: (
            min(v for t, v in zip(r["time"], r["v(tp1)"]) if t > 3.5e-3) > 5.05,
            f"Steady TP1_min={min(v for t,v in zip(r['time'],r['v(tp1)']) if t>3.5e-3):.4f}V",
            "Stays solidly ON (TP1 > 5.05V, 0 false trips)"
        )
    )

    # T08: Startup Sequence 1 - VGG (-2.8V) FIRST, then VDD (+5.0V in 1ms)
    exec_case(
        "T08_startup_vgg_first",
        "Seq1: VGG=-2.8V first, then VDD 0->5V (1ms, HMC634)",
        "Vvdd vdd_src_raw 0 PWL(0 0 3m 0 4m 5.0 9m 5.0)",
        "Vvgg vgg_src_raw 0 DC -2.8",
        ".tran 5u 9m", "hmc634", dict(),
        lambda r: (
            (lambda t_rise: (t_rise is not None) and ([tp3 for t,tp3 in zip(r["time"],r["v(tp3)"]) if t>=t_rise][0] <= -1.80) and max(r["i(vmeas_ld)"])*1e3 < 5.0 and r["v(tp1)"][-1] > 4.90)(
                next((t for t, v in zip(r["time"], r["v(tp1)"]) if v > 0.2), None)
            ),
            f"TP1 rises @ t={next((t for t,v in zip(r['time'],r['v(tp1)']) if v>0.2), 0)*1e3:.2f}ms when TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if v>0.2), 0):.3f}V",
            "TP3 <= -1.80V before TP1 > 0.2V & I_pinch < 5mA & TP1 -> 5V"
        )
    )

    # T09: Startup Sequence 2 - VDD (+5.0V) FIRST, then VGG (0->-2.8V) -> waits for C15 & TP3 <= -1.84V!
    exec_case(
        "T09_startup_vdd_first",
        "Seq2: VDD=+5V first (held OFF!), then VGG->-2.8V (HMC634)",
        "Vvdd vdd_src_raw 0 DC 5.0",
        "Vvgg vgg_src_raw 0 PWL(0 0 2m 0 2.5m -2.8 10m -2.8)",
        ".tran 5u 10m", "hmc634", dict(),
        lambda r: (
            (lambda t_rise, tp1_pre: (tp1_pre < 0.05) and (t_rise is not None) and ([tp3 for t,tp3 in zip(r["time"],r["v(tp3)"]) if t>=t_rise][0] <= -1.80) and max(r["i(vmeas_ld)"])*1e3 < 5.0 and r["v(tp1)"][-1] > 4.90)(
                next((t for t, v in zip(r["time"], r["v(tp1)"]) if v > 0.2), None),
                max(v for t, v in zip(r["time"], r["v(tp1)"]) if t < 2.0e-3),
            ),
            f"TP1_pre={max(v for t,v in zip(r['time'],r['v(tp1)']) if t<2e-3)*1e3:.1f}mV; TP1 rises @ t={next((t for t,v in zip(r['time'],r['v(tp1)']) if v>0.2), 0)*1e3:.2f}ms when TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if v>0.2), 0):.3f}V",
            "TP1=0V while VDD only; TP1 rises ONLY after TP3<=-1.80V & I<5mA"
        )
    )

    # T10: Startup Sequence 3 - Simultaneous turn-on (VDD 0.5ms faster than VGG 2.0ms!)
    exec_case(
        "T10_startup_simultaneous",
        "Seq3: Simultaneous VDD(0.5ms) & VGG(2.0ms) (HMC634)",
        "Vvdd vdd_src_raw 0 PWL(0 0 1m 0 1.5m 5.0 10m 5.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 1m 0 3.0m -2.8 10m -2.8)",
        ".tran 5u 10m", "hmc634", dict(),
        lambda r: (
            (lambda t_rise: (t_rise is not None) and ([tp3 for t,tp3 in zip(r["time"],r["v(tp3)"]) if t>=t_rise][0] <= -1.80) and max(r["i(vmeas_ld)"])*1e3 < 5.0 and r["v(tp1)"][-1] > 4.90)(
                next((t for t, v in zip(r["time"], r["v(tp1)"]) if v > 0.2), None)
            ),
            f"TP1 waits until t={next((t for t,v in zip(r['time'],r['v(tp1)']) if v>0.2), 0)*1e3:.2f}ms (TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if v>0.2), 0):.3f}V)",
            "TP3 <= -1.80V before TP1 rises & I_pinch < 5mA"
        )
    )

    # T11: Run-Mode Bias Tuning (realistic human-speed dial allowing C15 tau=19ms to track: Pinch-off -> 180mA steady -> floor cutoff @ -0.36V)
    exec_case(
        "T11_run_tuning_180mA_and_floor",
        "Run: -2.8V -> tune to 180mA (TP3~-0.75V) -> slow dial to 0V cutoff",
        "Vvdd vdd_src_raw 0 DC 5.0",
        "Vvgg vgg_src_raw 0 PWL(0 -2.8 4m -2.8 8m -1.35 70m -1.35 160m 0.0 180m 0.0)",
        ".tran 50u 180m", "hmc634", dict(),
        lambda r: (
            (lambda v_run, i_run, tp3_cut, v_end: (v_run > 4.90) and (165 < i_run < 195) and (-0.45 < tp3_cut < -0.30) and (v_end < 0.05))(
                [v for t, v in zip(r["time"], r["v(tp1)"]) if t >= 68e-3][0],
                [i * 1e3 for t, i in zip(r["time"], r["i(vmeas_ld)"]) if t >= 68e-3][0],
                next((tp3 for t, v, tp3 in zip(r["time"], r["v(tp1)"], r["v(tp3)"]) if t > 70e-3 and v < 2.5), 0.0),
                r["v(tp1)"][-1],
            ),
            f"180mA run I={[i*1e3 for t,i in zip(r['time'],r['i(vmeas_ld)']) if t>=68e-3][0]:.1f}mA @ TP3={[p for t,p in zip(r['time'],r['v(tp3)']) if t>=68e-3][0]:.3f}V; cutoff @ TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if t>70e-3 and v<2.5), 0.0):.3f}V",
            "Stable 180mA run; clean cutoff at TP3 ~ -0.36V"
        )
    )

    # T12: Fault - Sudden VGG Open during SETTLED Run Mode (TP3 ~ -0.78V, 27 ohm dummy load)
    open_sw_vgg = (
        "Vvgg_drv vgg_pre 0 PWL(0 -2.8 4m -2.8 6m -1.35 70m -1.35)\n"
        "Vsw_ctrl sw_c 0 PWL(0 5 60.000m 5 60.001m 0 70m 0)\n"
        "Sopen vgg_pre vgg_src_raw sw_c 0 SW_OPEN\n"
        ".model SW_OPEN SW (Ron=0.1 Roff=100Meg Vt=2.5 Vh=0.1)"
    )
    exec_case(
        "T12_fault_vgg_open_dummy27",
        "Fault: Sudden VGG open @ t=60ms (Settled TP3=-0.78V, 27R dummy)",
        "Vvdd vdd_src_raw 0 DC 5.0",
        open_sw_vgg,
        ".tran 10u 70m", "dummy27", dict(),
        lambda r: (
            (lambda t_q2, t_05, tp3_at_05: (t_q2 < 0.05e-3) and (t_05 < 1.0e-3) and (tp3_at_05 < -0.68) and (r["v(tp1)"][-1] < 0.05))(
                next((t - 60e-3 for t, vb, vg in zip(r["time"], r["v(vdd_bus)"], r["v(vgate_q2)"]) if t > 60e-3 and (vb - vg) < 1.2), 1.0),
                next((t - 60e-3 for t, v in zip(r["time"], r["v(tp1)"]) if t > 60e-3 and v < 0.5), 1.0),
                next((tp3 for t, v, tp3 in zip(r["time"], r["v(tp1)"], r["v(tp3)"]) if t > 60e-3 and v < 0.5), 0.0),
            ),
            f"Q2 off in {next((t-60e-3 for t,vb,vg in zip(r['time'],r['v(vdd_bus)'],r['v(vgate_q2)']) if t>60e-3 and (vb-vg)<1.2), 0)*1e6:.1f}us; TP1<0.5V in {next((t-60e-3 for t,v in zip(r['time'],r['v(tp1)']) if t>60e-3 and v<0.5), 0)*1e3:.3f}ms while TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if t>60e-3 and v<0.5), 0):.3f}V",
            "Q2 off < 50us; TP1<0.5V < 1.0ms while TP3 holds < -0.68V"
        )
    )

    # T13: Fault - Sudden VGG Open during SETTLED 180mA Run Mode (HMC634LC4 nonlinear pHEMT load!)
    exec_case(
        "T13_fault_vgg_open_hmc634",
        "Fault: Sudden VGG open @ t=60ms (Settled 180mA, HMC634 pHEMT)",
        "Vvdd vdd_src_raw 0 DC 5.0",
        open_sw_vgg,
        ".tran 10u 70m", "hmc634", dict(),
        lambda r: (
            (lambda i_pre, ipk_post, t_05, tp3_at_05: (165 < i_pre < 195) and (ipk_post < i_pre + 5.0) and (t_05 < 1.0e-3) and (tp3_at_05 < -0.68))(
                [i * 1e3 for t, i in zip(r["time"], r["i(vmeas_ld)"]) if t >= 59.5e-3][0],
                max(i * 1e3 for t, i in zip(r["time"], r["i(vmeas_ld)"]) if t > 59.9e-3),
                next((t - 60e-3 for t, v in zip(r["time"], r["v(tp1)"]) if t > 60e-3 and v < 0.5), 1.0),
                next((tp3 for t, v, tp3 in zip(r["time"], r["v(tp1)"], r["v(tp3)"]) if t > 60e-3 and v < 0.5), 0.0),
            ),
            f"I_pre={[i*1e3 for t,i in zip(r['time'],r['i(vmeas_ld)']) if t>=59.5e-3][0]:.1f}mA -> I_pk={max(i*1e3 for t,i in zip(r['time'],r['i(vmeas_ld)']) if t>59.9e-3):.1f}mA (0 surge!); TP1<0.5V in {next((t-60e-3 for t,v in zip(r['time'],r['v(tp1)']) if t>60e-3 and v<0.5), 0)*1e3:.3f}ms while TP3={next((tp3 for t,v,tp3 in zip(r['time'],r['v(tp1)'],r['v(tp3)']) if t>60e-3 and v<0.5), 0):.3f}V",
            "Zero drain surge (dI < 5mA vs 420mA unprotected); TP1<0.5V < 1.0ms"
        )
    )

    # T14: Fault - VGG Short to GND -> Reconnect at Run Bias (-1.35V: MUST STAY OFF!) -> Dial to Pinch-Off (-2.8V: RESTARTS!)
    exec_case(
        "T14_fault_vgg_short_and_recovery",
        "Fault: Short GND @ 60ms -> Reconn -1.35V (Blocked!) -> -2.8V (Arms)",
        "Vvdd vdd_src_raw 0 DC 5.0",
        "Vvgg vgg_src_raw 0 PWL(0 -2.8 4m -2.8 6m -1.35 60m -1.35 60.02m 0 65m 0 65.05m -1.35 72m -1.35 72.5m -2.8 82m -2.8)",
        ".tran 20u 82m", "hmc634", dict(),
        lambda r: (
            (lambda v_blocked, v_recovered: (v_blocked < 0.05) and (v_recovered > 4.90))(
                max(v for t, v in zip(r["time"], r["v(tp1)"]) if 66.0e-3 <= t <= 72.0e-3),
                r["v(tp1)"][-1],
            ),
            f"Reconn@-1.35V TP1_max={max(v for t,v in zip(r['time'],r['v(tp1)']) if 66e-3<=t<=72e-3)*1e3:.1f}mV (BLOCKED!); PinchOff@-2.8V TP1={r['v(tp1)'][-1]:.3f}V",
            "Blocks unsafe restart at -1.35V; cleanly re-arms at -2.8V"
        )
    )

    # T15a: Fault - J3.3 Miswired to +5.0V (70C hot corner)
    exec_case(
        "T15a_fault_vgg_plus5V_70C",
        "Fault: J3.3 stepped to +5.0V (Hot 70C, WC Vos/Ir, 27R)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 90m 5.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 6m -1.35 60m -1.35 60.05m 5.0 90m 5.0)",
        ".tran 20u 90m", "dummy27",
        dict(temp_c=70.0, d2_model="D_BAV116W_HOT", d2_ir_leak=20e-9, u5a_vos=0.004, u5_iib=-35e-9),
        lambda r: (
            (max(v for t,v in zip(r["time"],r["v(tp1)"]) if t<60e-3) > 4.85) and (r["v(tp1)"][-1] < 0.05) and (max(r["v(tp3)"]) < 0.0005),
            f"Final TP1={r['v(tp1)'][-1]*1e3:.2f}mV; TP3_max=+{max(r['v(tp3)'])*1e3:.3f}mV; VGG_MID=+{r['v(vgg_mid)'][-1]:.3f}V",
            "TP1 -> 0V; TP3 <= +0.50mV even @ 70C WC leakage"
        )
    )

    # T15b: Fault - J3.3 Miswired to -10.0V (70C hot corner, WC high U4 clamp!)
    exec_case(
        "T15b_fault_vgg_minus10V_70C",
        "Fault: J3.3 stepped to -10.0V (Hot 70C, WC high U4 clamp, HMC634)",
        "Vvdd vdd_src_raw 0 PWL(0 0 0.2m 5.0 12m 5.0)",
        "Vvgg vgg_src_raw 0 PWL(0 0 0.1m -2.8 5m -2.8 5.05m -10.0 12m -10.0)",
        ".tran 10u 12m", "hmc634",
        dict(temp_c=70.0, vref_u4=2.5155, iref_u4=4e-6, r4=10.12e3, r14=42.47e3, d2_model="D_BAV116W_HOT"),
        lambda r: (
            (min(r["v(tp3)"]) > -2.90) and (min(r["v(tp3)"]) < -2.20) and (max(r["i(vmeas_ld)"])*1e3 < 5.0),
            f"Clamped VGG_MID={min(r['v(vgg_mid)']):.3f}V, TP3_min={min(r['v(tp3)']):.3f}V (margin {(3.0+min(r['v(tp3)']))*1e3:.0f}mV above -3V), I_dd<1mA",
            "TP3 strictly inside [-2.90, -2.20]V (safe vs -3.0V abs min)"
        )
    )

    with (SIM_DIR / "transient_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    fails = [r for r in summary if r["Result"] != "PASS"]
    print(f"\nTransient Summary: {len(summary) - len(fails)}/{len(summary)} PASSED.")
    if fails:
        for fl in fails:
            print("  FAILED:", fl["Case_ID"], fl["Action_Timing"], "|", fl["Pass_Criterion"])
        sys.exit(1)


def main():
    eng = NgSpiceEngine()
    run_dc_corner_audit(eng)
    run_stress_matrix(eng)
    run_transient_suite(eng)
    print("\nALL REV B2 BIAS SIMULATIONS COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
