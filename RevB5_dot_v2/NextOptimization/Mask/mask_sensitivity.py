"""按档案截面计算校准片阻焊开窗的局部、无损准 TEM 模型。"""
import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOARD = HERE.parents[1]
sys.path.insert(0, str(BOARD.parent / "RevC_study"))
from rf_model import C0, cross


def geometry():
    with (BOARD / "Verification/RF/MainBoard_u1_taper_profile.csv").open() as src:
        last = list(csv.DictReader(src))[-1]
    def boxes(coupon):
        path = BOARD / "Coupons/CAM_ENGINEERING_HOLD" / coupon / "audit.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        # 只选穿越射频中心线的 Gerber 图元。
        return sorted((a,b) for a,b,c,d in data[
            "F_Mask_25um_opening_region_bounds_Gerber_xmin_xmax_ymin_ymax_mm"
        ] if c < -99.750 < d)
    short, long = boxes("B5_2X"), boxes("B5_VERIFY_LINE")
    if len(short) != 2 or len(long) != 2 or short[0][1] != short[1][0]:
        raise ValueError("RF 开窗拓扑与本模型不一致")
    one = short[0][1] - short[0][0]
    if not all(math.isclose(b-a,one,abs_tol=1e-8) for a,b in short+long):
        raise ValueError("每侧 RF 图元长度不一致")
    x_b = short[0][1]
    # CSV 到 X=18.6370；末段直线外推到 B，然后独立核对截短版两端顶点。
    x0,x1,w0,w1 = [float(last[k]) for k in ("x0_mm","x1_mm","w0_mm","w1_mm")]
    b_from_launch = x_b - 100.0  # 原版 J1 板边 X
    w_b = w1 + (b_from_launch-x1)*(w1-w0)/(x1-x0)
    pcb = (BOARD / "Coupons/B5_2X/B5_2X.kicad_pcb").read_text(encoding="utf-8")
    widths = []
    for poly in re.findall(r"\(gr_poly\b(.*?)\n\t\)",pcb,flags=re.S):
        if '(layer "F.Cu")' not in poly or '(net "/THRU")' not in poly:
            continue
        ys = [float(y) for x,y in re.findall(r'\(xy ([-.\d]+) ([-.\d]+)\)',poly)
              if math.isclose(float(x),x_b,abs_tol=1e-8)]
        if len(ys)==2 and min(ys) < 99.750 < max(ys):
            widths.append(max(ys)-min(ys))
    if len(widths)!=2 or max(abs(v-w_b) for v in widths)>0.000001:
        raise ValueError("归档末段与 B 面铜顶点复核失败")
    return dict(profile_end_mm=x1, B_mm=b_from_launch, profile_end_W_mm=w1,
                B_profile_W_mm=w_b, B_copper_W_mm=widths, RF_window_mm=one,
                long_inner_gap_mm=long[1][0]-long[0][1])


def section(width, er, top):
    modes = cross(width,.200,.2104,4.4,.020,mask_er=er,
                  mask_top_mm=top,mask_gap_mm=2*top)
    props = dict(W_mm=width, mask_er=er, mask_top_mm=top, mask_gap_mm=2*top)
    for state, (l,c,_,_) in zip(("bare","covered"),modes):
        props.update({state+"_L_H_per_m":l, state+"_C_F_per_m":c,
                      state+"_eps_eff":C0**2*l*c, state+"_Z_ohm":math.sqrt(l/c)})
    return props


def scenarios(g):
    win, gap = g["RF_window_mm"],g["long_inner_gap_mm"]
    # lengths 为沿传播轴的总成品裸露长度或各分离窗的成品长度。
    return [
        ("短件","原样",(2*win,)), ("短件","删除",()),
        ("短件","接缝局部合并",(2*win,)),
        ("短件","合并后扩到0.1",(0.1,)), ("短件","合并后扩到0.2",(0.2,)),
        ("短件","两侧分别扩到0.1再相接",(.2,)),
        ("短件","两侧分别扩到0.2再相接",(.4,)),
        ("长件","原样",(win,win)), ("长件","删除",()),
        ("长件","各局部横向合并且轴向长度不变",(win,win)),
        ("长件","每窗扩到0.1",(.1,.1)), ("长件","每窗扩到0.2",(.2,.2)),
        ("长件","异常跨整段纵向并窗",(2*win+gap,)),
    ]


def bounds(p,lengths,f_ghz):
    """相同 covered-Z 参考下的无损间断上界。频率从零至 f_ghz 全覆盖。"""
    n0,n1 = (math.sqrt(p[k+"_eps_eff"]) for k in ("bare","covered"))
    ratio = p["bare_Z_ohm"]/p["covered_Z_ohm"]
    a = (ratio+1/ratio)/2
    u = abs(ratio-1/ratio)/2
    rho, lo, hi, interaction = 0.,0.,0.,0.
    for d in lengths:
        vacuum_phase = 2*math.pi*f_ghz*1e6*d/C0  # GHz × mm
        b,c = vacuum_phase*n0,vacuum_phase*n1
        # 单段相位导数在 [1/a,a]；首个四分之一波长内更紧，arg>=b。
        lo += c - a*b
        hi += c - (b if b<=math.pi/2 else b/a)
        v = u*min(b,1.)
        r = v/math.hypot(1,v)
        interaction += math.asin(rho*r)
        # 互连任意长度无损盖油线，不依赖两窗反射相消。
        rho = min(1.,rho+r/(1-rho*r))
    return lo,hi,interaction,rho


def limits(p,processed,cad,f_ghz,*,transverse_change=False):
    lo,hi,m,r = bounds(p,processed,f_ghz)
    old_lo,old_hi,old_m,old_r = bounds(p,cad,f_ghz)
    if transverse_change:
        # 横向开窗覆盖的边缘场份额未知。两个状态在全盖与全裸之间独立取包络。
        dphi = max(hi,old_hi) - min(0.,lo,old_lo) + m + old_m
        dr = r + old_r
    elif processed==cad:
        dphi,dr=0.,0.
    else:
        # 线性部分按频带上端求两差的最大值；多反射项取全带包络。
        dphi = max(hi-old_lo,old_hi-lo) + m + old_m
        dr = r + old_r
    return (math.degrees(hi+m),r,math.degrees(dphi),dr)


def exact_local(p,lengths,gap,f):
    """两固定物理参考面间的复比值，供名义点及独立边界检验。"""
    import cmath
    import numpy as np
    n0,n1 = (math.sqrt(p[k+"_eps_eff"]) for k in ("bare","covered"))
    ratio = p["bare_Z_ohm"]/p["covered_Z_ohm"]
    k=2*math.pi*f*1e6/C0
    # 短件窗/长件两外侧 RF 窗以外各留 1 mm 盖油段作为共同端面。
    span=gap+2.
    end=(span-sum(lengths)-(gap if len(lengths)==2 else 0))/2
    if end < -1e-9: raise ValueError("参考面长度不足")
    parts=[(end,n1,1.)]
    for i,d in enumerate(lengths):
        if i: parts.append((gap,n1,1.))
        parts.append((d,n0,ratio))
    parts.append((end,n1,1.))
    m=np.eye(2,dtype=complex)
    for d,n,z in parts:
        ct,st=math.cos(k*n*d),1j*math.sin(k*n*d)
        m=m@np.array([[ct,st*z],[st/z,ct]])
    a,b,c,d=m.ravel()
    return (2/(a+b+c+d))*cmath.exp(1j*k*n1*span), (a+b-c-d)/(a+b+c+d)


def db(mag):
    return 20*math.log10(mag) if mag>0 else None


def write_csv(path,rows):
    with path.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def generate(out, repeat_phase=.5, repeat_r=.01):
    if repeat_phase<=0 or not 0<repeat_r<=1: raise ValueError("重装包络必须为正")
    g=geometry()
    sections=[section(w,er,t) for w in (.306,g["B_profile_W_mm"])
              for er in (3.3,3.5,3.8,4.0,4.2) for t in (.010,.01524,.020)]
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"sections.csv",[{k:float(f"{v:.10g}") for k,v in p.items()} for p in sections])
    rows=[]
    win=g["RF_window_mm"]
    for name,case,lengths in scenarios(g):
        cad=(2*win,) if name=="短件" else (win,win)
        for f in (8,20):
            values=[limits(p,lengths,cad,f,transverse_change="横向" in case) for p in sections]
            idx=[max(range(len(values)),key=lambda j:values[j][i]) for i in range(4)]
            ph,r,dph,dr=(values[j][i] for i,j in enumerate(idx))
            phcase=sections[idx[2]]
            rows.append(dict(coupon=name,cam=case,opened_mm='+'.join(f"{d:.4f}" for d in lengths) or "0",
                             band_GHz=f"5-{f}",covered_phase_bound_deg=round(ph,6),
                             covered_S11_bound=round(r,9),covered_S11_dB=None if not r else round(db(r),3),
                             CAD_phase_bound_deg=round(dph,6),CAD_deltaS11_bound=round(dr,9),
                             CAD_deltaS11_dB=None if not dr else round(db(dr),3),
                             CAD_phase_over_assumed_repeat=round(dph/repeat_phase,6),
                             CAD_deltaS11_over_assumed_repeat=round(dr/repeat_r,6),
                             CAD_phase_peak_W_mm=round(phcase["W_mm"],7),
                             CAD_phase_peak_mask_er=phcase["mask_er"],CAD_phase_peak_top_mm=phcase["mask_top_mm"]))
    write_csv(out/"cam_bounds.csv",rows)
    nominal=section(.306,3.8,.01524)
    examples=[]
    for f in (6,8,20):
        for length in (.05,.2):
            phase, r, _,_=limits(nominal,(length,),(),f)
            examples.append(dict(f_GHz=f,opened_mm=length,phase_bound_deg=round(phase,6),S11_bound_dB=round(db(r),3)))
    # 直接见证 CAD→每窗扩至 0.2 的实际模型误差，避免把保守包络越限解读为确切失效。
    import cmath
    local=section(g["B_profile_W_mm"],3.8,.01524)
    cad=exact_local(local,(win,win),g["long_inner_gap_mm"],8)
    wide=exact_local(local,(.2,.2),g["long_inner_gap_mm"],8)
    regular=[row for row in rows if row["band_GHz"]=="5-8" and "异常" not in row["cam"]]
    summary={"模型":"局部无损准TEM截面；未采集实测数据","几何":g,
             "假设_重装相位包络_deg":repeat_phase,"假设_重装复反射差幅度":repeat_r,
             "举例_W0.306_名义材料":examples,
             "长件_WB_名义材料_8GHz_每窗0.2_相对原图":{
                 "phase_deg":round(abs(math.degrees(cmath.phase(wide[0]/cad[0]))),6),
                 "deltaS11_mag":round(abs(wide[1]-cad[1]),9)},
             "5至8GHz_通常处理最大相位上界相对原图_deg":max(row["CAD_phase_bound_deg"] for row in regular),
             "5至8GHz_通常处理最大复反射差上界相对原图":max(row["CAD_deltaS11_bound"] for row in regular),
             "全部通常处理满足门槛":all(max(row["CAD_phase_bound_deg"],row["covered_phase_bound_deg"])<=.2
                                       and max(row["CAD_deltaS11_bound"],row["covered_S11_bound"])<=.01 for row in regular)}
    (out/"summary.json").write_bytes((json.dumps(summary, indent=2, ensure_ascii=False)+"\n").encode("utf8"))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",default=HERE,type=Path)
    ap.add_argument("--repeat-phase-deg",default=.5,type=float)
    ap.add_argument("--repeat-delta-s11",default=.01,type=float)
    opts=ap.parse_args()
    generate(opts.out,opts.repeat_phase_deg,opts.repeat_delta_s11)
