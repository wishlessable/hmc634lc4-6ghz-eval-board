"""DC rails, component tolerances and power-on margins of the B4 enable network."""
import csv
from itertools import product
from run_revb4_bias_sim import ENGINE, OUT, build, drive, calibrate

def main():
    fits={1:calibrate(1),2.5:calibrate(2.5)}
    header=["case","temp_C","Q3_Vth25_V","V_in","R15_ohm","R16_ohm","C17_nF","TP1_peak_V","TP1_final_V","EN_FAST_final_V","Iq_mA","R27_final_mW","result"]
    rows=[]
    for name,temp in product(["low_supply","fast_cold","normal_Iq","12V_stress"],[0,70]):
        normal=name in ["low_supply","normal_Iq"]
        nominal=name in ["normal_Iq","12V_stress"]
        target=2.5 if normal else 1
        vi={"low_supply":4.85,"normal_Iq":5}.get(name,12)
        r15=22000*(1 if nominal else 1.01 if normal else .99)
        r16=100000*(1 if nominal else .99 if normal else 1.01)
        c=22e-9*(1 if nominal else 1.2 if normal else .8)
        load="dummy27" if name=="low_supply" else "noload"
        r27=2200*(1 if nominal else .99 if normal else 1.01)
        deck=build(name,drive("vdd",[(0,0),(.003,0),(.003+(0.0002 if normal else .00005),vi)]),
                   drive("vgg",[(0,0),(.0001,-2.8)]),".tran .4u 8m",load,fits[target],80,80,
                   temp_c=temp,r_src_vdd=.1,l_wire_vdd=.1e-6,r15=r15,r16=r16,c17_val=c,
                   mos_model="AO3407A_VDMOS_WC",u2_tpd=130e-9,u2_isink=.015).replace("R27 arm 0 2.2k",f"R27 arm 0 {r27}")
        v=ENGINE.run_deck(deck,["v(tp1)","v(en_fast)","v(arm)","i(vimon_in)","i(vimon)"])
        peak=max(v["v(tp1)"]); final=v["v(tp1)"][-1]
        iq=1000*(v["i(vimon_in)"][-1]-v["i(vimon)"][-1])
        power=1000*v["v(arm)"][-1]**2/r27
        ok=(abs(final-vi)<.1 and peak<=5.4) if normal else (peak<.05 and power<100)
        rows.append([name,temp,target,vi,r15,r16,c*1e9,peak,final,v["v(en_fast)"][-1],iq,power,"PASS" if ok else "FAIL"])
    with (OUT/"enable_margins.csv").open("w",newline="",encoding="utf-8-sig") as f:
        wr=csv.writer(f);wr.writerow(header);wr.writerows(rows)
    if any(x[-1]!="PASS" for x in rows):raise SystemExit("Check enable_margins.csv")
if __name__=="__main__":main()
