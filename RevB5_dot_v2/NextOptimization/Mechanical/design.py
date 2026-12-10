"""MC-01 / HD-01: all dimensions mm. Python standard library; no hardware control."""
import argparse, hashlib, importlib.util, json, math
from pathlib import Path
HERE=Path(__file__).resolve().parent
# Top view through board, +X right, +Y up; artwork absolute origin (100,114).
OUTLINE=[(0,0),(42,0),(42,7),(34,7),(34,22),(42,22),(42,40),(0,40),(0,22),(8,22),(8,7),(0,7)]
HOLES=[(3.6,35.4),(38.4,35.4),(38.4,4.),(3.6,4.)]
J12=[(2.794,17.171),(2.794,11.329),(39.206,17.171),(39.206,11.329)]
J3=[(26.,34.5),(20.92,34.5),(15.84,34.5)]
# J3 through racetrack: centers of R3 end caps
SLOT=(14.,28.,34.5,3.)
BOSS=(21.,14.,4.)
AREA=4**2
SHA='fb6561536e099e49cdebc5f8492dd8cc07d152ebc4500e22c9c82e1adebd58f8'
def stack(t=.040*25.4,dt=.1,g=.78,w=.025,zboss=.010,zsp=.015,xy=.30):
    if min(t,g)<=0 or not 0<=dt<1 or min(w,zboss,zsp,xy)<0:raise ValueError('bad dimensions')
    e=w+zboss+zsp
    lo=1-(g+e)/(t*(1-dt));hi=1-(g-e)/(t*(1+dt))
    return dict(gap_mm=[g-e,g+e],compression_percent=[100*lo,100*hi],xy_window_side_margin_mm=(5.2-4)/2-xy,
                fit_only=(.05<=lo<=hi<=.40 and (5.2-4)/2>xy))
def inlet():
    """Thin-film alumina heater design estimates, NOT a qualified heater."""
    n=7;pitch=.255;width=.100;thickness=.002;rho=1.10e-6
    length=n*(1.97-.53)+(n-1)*math.pi*pitch/2
    r=rho*length*.001/(width*thickness*1e-6)
    return dict(film_assumed_NiCr_resistivity_ohm_m=rho,trace_length_mm=length,R_ohm_nom=r,
                conditional_IV={str(q):[math.sqrt(q/r), math.sqrt(q*r)] for q in [.30,.65,.90]},
                reference_temperature_drop_C_at_0p9W_0p25mm_Alumina_20WmK=.9*.00025/(20*.0025**2))
def analyze(root):
    pcb=next((root/'KiCad').glob('*.kicad_pcb'))
    if hashlib.sha256(pcb.read_bytes()).hexdigest()!=SHA:raise ValueError('wrong PCB')
    thermal=HERE/'baseline_thermal.py'
    spec=importlib.util.spec_from_file_location('b5thermal',thermal);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    m.ROOT=root
    geom=m.verify_cad()
    a=42*40-2*8*15-(14*6+math.pi*3**2)-4*math.pi*(2.05/2)**2
    # Natural sink reference: one exposed plate face only. Integrated surface h=6 is a scenario, not a bound.
    rfree=1/(6*a*1e-6)
    rows=[]
    for label,board in [('mid','illustrative'),('adverse','adverse')]:
        cond,tmp=(1,.78) if label=='mid' else (.8,.83)
        for pad,k in [('PAD30',3.2),('PAD60',6.)]:
            for mount,rsa in [('free_plate',rfree),('external_sink_assumed',6. if label=='mid' else 15.)]:
                c=list(m.CASES[board])
                c[8]=(tmp,k,AREA/5.2**2*cond) # constriction/coverage approximation
                c[9]=1. if label=='mid' else 6.;c[10]=1. if label=='mid' else 3.;c[11]=rsa
                m.CASES['_trial']=tuple(c)
                case=m.network('_trial',True)
                for ta in [25,70]:
                    # design at no drive, total drain current for U1, not PSU reading
                    p=.90;tp=ta+p*case['theta_ext'];tj=tp+p*m.RCH
                    rows.append(dict(board=label,pad=pad,mount=mount,Ta_C=ta,p_W=p,R_sink_ambient=rsa,R_TIM_K_W=case['tim_bulk'],Rext=case['theta_ext'],
                                     Tpkg_model_C=tp,Tchannel_model_C=tj,screen_model_only=tp<=85 and tj<=150 and p<=1-max(0,tp-85)*.01117))
    return dict(status='MODEL ONLY / HOLD',pcb_sha=SHA,board_geometry=geom,stack=stack(),heater=inlet(),rect_area_net_mm2=a,
                conditional_example_only={'Ta_upper_C':26,'P_upper_W':.91,'theta_ext_upper_K_W':32,'theta_ch_pkg_upper_K_W':92,'Tpkg_upper_C':26+.91*32,'Tch_upper_C':26+.91*(32+92),'not_measured':True},
                ideal_passive_70C_0p90W_Tch_C=70+.90*m.RCH,
                z_stack_mm={'base_floor':0,'plinth':1.22,'board_underside_near_U1_nominal':2.,'base_bottom':-6},
                min_screw_hole_to_side_cut_mm=min(min(x if x<20 else 42-x, 8-x if x<20 else x-34,y-7,22-y)-2.0574/2 for x,y in J12),
                j3_pad_to_slot_y_mm=3.-1.30/2,thermal_cases=rows)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--root',type=Path,default=HERE.parents[1]);opts=a.parse_args();print(json.dumps(analyze(opts.root.resolve()),ensure_ascii=False,indent=2))
