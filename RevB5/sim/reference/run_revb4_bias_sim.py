"""Rev B4 component and fault corners. Run with KiCad Python; CSV files go into RevB4_Verification."""
import csv
import itertools
import re
from bisect import bisect_left
from pathlib import Path
import run_revb3_bias_sim as base

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "RevB4_Verification" / "release"
OUT.mkdir(exist_ok=True)
ENGINE = base.NgSpiceEngine()
LIB = (HERE / base.LIB_FILENAME).read_text(encoding="utf8")
LIB = "\n".join(x for x in LIB.splitlines() if not x.lstrip().startswith("*"))
Q3 = re.search(r"(?m)^\.model N2N7002_VDMOS .*?(?:\n\+[^\n]*)+", LIB).group()
# Output stage sensitivity model, not a TI vendor macromodel. Both drivers go high-Z
# during POR. Short supply dips reset the timer; separate channel delays are supported.
PP = """
.subckt TLV1832_B4 inp inm vcc vee out params: VOS=0 IIB=-1n TPD=65n ISINK=15m TPOR=80u RO=80
Bpow good 0 V={0.5+0.5*tanh((V(vcc,vee)-1.9)/0.005)}
Rtime good timer {max(TPOR,1n)/0.693147/1n}
Ctime timer 0 1n
Breset timer 0 I={V(timer)*(1-V(good))/20}
Bready ready 0 V={V(good)*(0.5+0.5*tanh((V(timer)-0.5)/0.003))}
Bcmd cmd 0 V={0.5+0.5*tanh((V(inp,inm)+VOS)/0.001)}
Rdel cmd del 1k
Cdel del 0 {TPD/0.693147/1k}
Bhigh hi 0 V={0.5+0.5*tanh((V(del)-0.5)/0.025)}
Bsource vcc out I={V(ready)*V(hi)*ISINK*tanh(max(V(vcc,out),0)/RO/ISINK)}
Bsink out vee I={V(ready)*(1-V(hi))*ISINK*tanh(max(V(out,vee),0)/RO/ISINK)}
Biip vcc inp I={-IIB*V(ready)}
Biim vcc inm I={-IIB*V(ready)}
BIq vcc vee I={75u*V(good)}
Rin inp inm 100Meg
Resd out vee 1G
Cout out vee 5p
Dtop out vcc D_B4_ESD
Dbot vee out D_B4_ESD
.model D_B4_ESD D(Is=1e-15 N=1.1 Rs=3)
.ends
"""
def q3model(vto):
    return Q3.replace("N2N7002_VDMOS","Q3_B4").replace("Vto=1.80",f"Vto={vto:.9f}")

def threshold(vto):
    d = f"Q3 250 uA diode connected\n{q3model(vto)}\n.temp 25\nItest 0 d 250u\nMq d d 0 Q3_B4\n.op\n.end"
    return ENGINE.run_deck(d,["v(d)"])["v(d)"][0]

def calibrate(target):
    vto = 1.8
    for _ in range(3):
        vto += target - threshold(vto)
    return vto

def build(title,vdd,vgg,analysis,load,vto,por_a,por_b,**args):
    args = {"r15":22000,"r16":100000,"c17_val":22e-9, **args}
    deck = base.build_revb3_netlist(title,vdd,vgg,analysis,load,**args)
    edits = {
        '0 en_start TLV1842_CH':f'0 arm TLV1832_B4 TPOR={por_a*1e-6}',
        '0 en_fast TLV1842_CH':f'0 ov TLV1832_B4 TPOR={por_b*1e-6}',
        'R15 vdd_bus en_start':'R27 arm 0 2.2k\nD12 en_start arm D_BAT54WS\nD11 en_fast ov D_BAT54WS\nR15 ov en_start',
        'Mq3 v_drv en_fast 0 N2N7002_VDMOS':'Mq3 v_drv en_fast 0 Q3_B4',
        f'.include "{base.LIB_FILENAME}"':LIB+'\n'+PP+'\n'+q3model(vto)
    }
    for source,dest in edits.items():
        if deck.count(source)!=1:
            raise ValueError(source)
        deck=deck.replace(source,dest)
    return deck

def drive(node, points):
    return f"V{node} {node}_src_raw 0 PWL("+" ".join(f"{t:.10g} {v:g}" for t,v in points)+")"

def run():
    fits={v:calibrate(v) for v in [1.0,2.5]}
    results=[]
    vec=["time","v(tp1)","v(tp3)","v(en_fast)","v(vdd_bus)","v(arm)","v(ov)","v(vgate_q2)"]
    vgg=drive("vgg",[(0,0),(.0001,-2.8)])
    hot=dict(mos_model="AO3407A_VDMOS_WC",vref_u3=2.5*1.0055+.0015,zka_u3=1.0,
             r10=11e3*1.002125,r11=10e3*.997875,u2b_vos=.003,u2_iib=-5e-9,
             u2_tpd=130e-9,u2_isink=.015,c_bulk_each=1.7e-6,c23_val=1.7e-6)
    header="case Q3_Vth25_V temp_C POR_A_us POR_B_us load source_ohm wire_uH TP1_peak_V TP1_final_V TP3_final_V EN_fast_final_V TP3_edge_max_V TP3_steady_max_V TP3_min_V TP1_prefault_V Q2_Vgs_30us_after_OVP_V Q2_Vgs_final_V result".split()
    def case(name,target,temp,pa,pb,load,r,l,vp,analysis,mode,opts=None,gate=vgg,fault=None,trace=False):
        args=dict(temp_c=temp,r_src_vdd=r,l_wire_vdd=l*1e-6,**(opts or {}))
        w=ENGINE.run_deck(build(name,drive("vdd",vp),gate,analysis,load,fits[target],pa,pb,**args),vec)
        t=w["time"]; d=w["v(tp1)"]; g=w["v(tp3)"]; en=w["v(en_fast)"]
        peak=max(d); ss=max([x for ti,x in zip(t,g) if ti>=.5],default=float("nan"))
        edge=max([x for ti,x in zip(t,g) if fault is not None and fault<=ti<fault+.05],default=float("nan"))
        before=[x for ti,x in zip(t,d) if fault is not None and fault-.0002<=ti<fault]
        pre=min(before,default=float("nan"))
        q2_vgs=w["v(vgate_q2)"][-1]-w["v(vdd_bus)"][-1]
        vgs30=float("nan")
        if name=="warm7":
            index=bisect_left(t,fault+30e-6)
            vgs30=w["v(vgate_q2)"][index]-w["v(vdd_bus)"][index]
        if mode=="normal": ok=abs(d[-1]-vp[-1][1])<.10 and peak<=5.4
        elif mode=="cold": ok=peak<.05 and d[-1]<.05 and abs(q2_vgs)<.20
        elif mode=="warm": ok=pre>4.8 and peak<=5.4 and abs(q2_vgs)<.20 and en[-1]<.5 and (load!="dummy27" or d[-1]<.20) and (name!="brownout_to_12" or d[-1]<.05)
        elif mode=="recover": ok=pre>4.8 and peak<=5.4 and abs(d[-1]-5)<.10
        elif mode=="fault": ok=ss<=0 and min(g)>=-3 and d[-1]<.1 and (name!="fault_after_run" or pre>4.8)
        else: raise ValueError(mode)
        row=[name,target,temp,pa,pb,load,r,l,peak,d[-1],g[-1],en[-1],edge,ss,min(g),pre,vgs30,q2_vgs,"PASS" if ok else "FAIL"]
        results.append(row)
        with (OUT/"bias_corners.csv").open("w",newline="",encoding="utf-8-sig") as f:
            wr=csv.writer(f);wr.writerow(header);wr.writerows(results)
        if trace:
            stride=max(1,len(t)//9000)
            ix=set(range(0,len(t),stride))|{d.index(peak),len(t)-1}
            with (OUT/(name+"_trace.csv")).open("w",newline="",encoding="utf-8-sig") as f:
                wr=csv.writer(f);wr.writerow(vec);wr.writerows([w[k][i] for k in vec] for i in sorted(ix))
        print(name,target,pa,pb,load,round(peak,6),round(d[-1],6),row[-1],flush=True)
    for v,target in itertools.product([4.85,5,5.15],fits):
        case(f"start_{v:g}",target,25,80,80,"dummy27",.1,.1,[(0,0),(.003,0),(.0032,v)],".tran .25u 6m","normal")
    for target,load,delays in itertools.product(fits,["noload","dummy27"],[(80,80),(0,80),(80,0)]):
        case("cold12",target,70,*delays,load,.1,.1,[(0,0),(.003,0),(.00305,12)],".tran .05u 3.35m 2.995m","cold",hot,
            trace=target==1 and load=="noload" and delays==(80,80))
    for target,load,(r,l) in itertools.product(fits,["dummy27","noload"],[(.1,.1),(.2,.5)]):
        case("warm7",target,70,80,80,load,r,l,[(0,0),(.0002,5),(.004,5),(.004002,7)],".tran .02u 5m 3.8m","warm",hot,fault=.004)
    for target,good in itertools.product(fits,[True,False]):
        end=5 if good else 12
        case("brownout_to_"+str(end),target,70,80,80,"dummy27",.1,.1,[(0,0),(.0002,5),(.004,5),(.00402,0),(.00452,0),(.00457,end)],".tran .1u 5.2m 3.8m","recover" if good else "warm",hot,fault=.004)
    faults=dict(mos_model="AO3407A_VDMOS",d2_model="D_BAV116W_HOT",d2_ir_leak=20e-9,u5a_vos=.004,u5b_vos=.004,u5_iib=-35e-9,u2a_vos=.003,u2b_vos=.003)
    for name,vp,gp,t0 in [
        ("fault_after_run",[(0,0),(.0002,5)],[(0,0),(.0001,-2.8),(.005,-2.8),(.006,-1.35),(.06,-1.35),(.06005,5)],.06),
        ("fault_cold",[(0,0),(1,0)],[(0,0),(.01,0),(.01005,5)],.01),
        ("fault_cold_then_vdd",[(0,0),(.2,0),(.201,5)],[(0,0),(.01,0),(.01005,5)],.01)]:
        case(name,1,70,80,80,"dummy27",.2,.5,vp,".tran 50u 1","fault",faults,drive("vgg",gp),t0)
    if any(row[-1]!="PASS" for row in results): raise SystemExit("Regression failed; inspect bias_corners.csv")

if __name__=="__main__":
    run()
