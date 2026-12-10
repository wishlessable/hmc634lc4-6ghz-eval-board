"""Attempt start with insufficient negative bias, including extra Schottky reverse currents."""
import csv
from run_revb4_bias_sim import ENGINE, build, drive, calibrate, OUT

def run():
    threshold = calibrate(1)
    rows=[]
    for temp in (25,70):
        for resid in (0,1e-6,5e-6):
            deck=build("unarmed partial bias",drive("vdd",[(0,0),(.003,0),(.0032,5)]),
                       drive("vgg",[(0,0),(.0001,-1.35)]),".tran .25u 6m","dummy27",threshold,0,80,
                       temp_c=temp,extra_lines=(f"Bld5 u5b_out en_start I={{{resid}*tanh(max(V(u5b_out,en_start),0)/0.1)}}\n"
                       f"Bld12 arm en_start I={{{resid}*tanh(max(V(arm,en_start),0)/0.1)}}\n"
                       f"Bld11 ov en_fast I={{{resid}*tanh(max(V(ov,en_fast),0)/0.1)}}"))
            v=ENGINE.run_deck(deck,["v(tp1)","v(tp3)","v(en_fast)","v(arm)"])
            peak=max(v["v(tp1)"])
            rows.append([temp,resid*1e6,peak,max(v["v(en_fast)"]),v["v(tp3)"][-1],"PASS" if peak<.05 else "FAIL"])
            print(*rows[-1],flush=True)
    with (OUT/"leakage.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f);w.writerow(["temp_C","extra_uA_per_diode","TP1_peak_V","EN_FAST_peak_V","TP3_end_V","result"]);w.writerows(rows)
    if any(row[-1]!="PASS" for row in rows):raise SystemExit(1)
if __name__=="__main__":
    run()
