"""1s AFTER the physical event (not after simulation start); U1 unpopulated. Report exact values, not a hard-coded zero."""
import csv,sys,bisect
from pathlib import Path
from model_b5 import initialize,make,HERE
def run(out):
    import itertools
    b=initialize();out=Path(out);out.mkdir(exist_ok=True,parents=True); rows=[]
    for T,case,ld in itertools.product((0,25,70),('plus_after_run','plus_pre_supply','plus_no_supply','open_after_run','minus10'),('dummy27','noload')):
        t0=.062
        def v(n,*pts):return b.drive(n,pts)
        d=v('vdd',(0,0),(.0002,5));g0=[(0,0),(.0001,-2.8),(.005,-2.8),(.006,-1.35)]
        kw=dict(temp_c=T,u2_tpd=130e-9)
        if T==70:kw.update(d2_model='D_BAV116W_HOT',d2_ir_leak=20e-9,u5a_vos=.004,u5_iib=-35e-9,u2a_vos=.003,u2b_vos=.003)
        if case=='open_after_run':
            g=v('vgg',*g0);kw['extra_lines']='Vbr br 0 PWL(0 5 61.99995m 5 62.00005m 0)\nS_vgg vgg_in_pre vgg_in br 0 SWOPEN\n.model SWOPEN SW(Ron=.1 Roff=100Meg Vt=2.5 Vh=.1)'
        elif case in ('plus_pre_supply','plus_no_supply'):
            g=v('vgg',(0,0),(.010,0),(.01005,5))
            d=v('vdd',(0,0),(.0618,0),(t0,5 if case=='plus_pre_supply' else 0))
            if case=='plus_no_supply':t0=.01005
        else:g=v('vgg',*g0,(t0-.00005,-1.35),(t0,5 if case=='plus_after_run' else -10))
        w=b.ENGINE.run_deck(make(b,case,d,g,f'.tran 50u {t0+1:g} 0 100u',ld,b.calibrate(1.),**kw),
                            ['time','v(tp1)','v(tp3)','v(vgate_q2)','v(vdd_bus)','i(vq2sense)'])
        ix=bisect.bisect_left(w['time'],t0);ss=bisect.bisect_left(w['time'],t0+.90)
        tp=w['v(tp1)'];gg=w['v(tp3)'];vgs=w['v(vgate_q2)'][-1]-w['v(vdd_bus)'][-1]
        gain=min(gg[ix:]);hi=max(gg[ix:]);lows=min(gg[ss:]);his=max(gg[ss:]);minus=case=='minus10'
        r=dict(case=case,T_C=T,load_ohm=27 if ld=='dummy27' else 100000,t_event_s=t0,t_end_s=w['time'][-1],TP1_1s_V=tp[-1],TP3_1s_V=gg[-1],TP3_edge_min_V=gain,TP3_edge_max_V=hi,TP3_steady_min_V=lows,TP3_steady_max_V=his,Q2_Vgs_1s_V=vgs,Q2_to_TP1_1s_A=w['i(vq2sense)'][-1],TP1_last100ms_drift_V=tp[-1]-tp[ss],TP3_strict_steady=('PASS' if ((lows>=-2.9) if minus else (-3<=lows<=his<=0)) else 'FAIL'),TP1_rounds_to_0p000_at_1s=('N/A' if minus else (abs(tp[-1])<.0005)),TP1_exact_zero=('N/A' if minus else tp[-1]==0),engineering_context=('100k residual charge control' if ld=='noload' else '27ohm discharge fixture'))
        rows.append(r)
        with (out/'fault_settle.csv').open('w',newline='') as f:
            wr=csv.DictWriter(f,fieldnames=r);wr.writeheader();wr.writerows(rows)
    return 0 if all(r['TP3_strict_steady']=='PASS' and (r['load_ohm']!=27 or r['TP1_rounds_to_0p000_at_1s'] in (True,'N/A')) for r in rows) else 1
if __name__=='__main__':sys.exit(run(sys.argv[1] if len(sys.argv)>1 else HERE/'evidence'))
