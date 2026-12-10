"""Independent waveform criteria for Rev B5. Python stdlib only. Absolute t in s, voltages in V.
For each case reconstructs full deck from frozen B4 sources through model_b5.make."""
import csv,gzip,sys,bisect,itertools,traceback,argparse
from functools import lru_cache
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from model_b5 import initialize,make,HERE
@lru_cache(None)
def fit(temp,target):
    b=initialize(); vto=target
    for _ in range(4):
        d=f"Q3 calibration at actual case temperature\n{b.q3model(vto)}\n.temp {temp}\nItest 0 d 250u\nMq d d 0 Q3_B4\n.op\n.end"
        vto+=target-b.ENGINE.run_deck(d,['v(d)'])['v(d)'][0]
    return vto
def div(temp):
    e=.01+abs(temp-25)*.0001
    return dict(r19=20000*(1+e),r20=30000*(1-e),r8=1e5*(1-e),r9=1e5*(1+e))
def run_case(job):
    cfg,outdir=job;out=Path(outdir)
    b=initialize()
    typ=cfg['kind']; T=cfg.get('T',70); target=cfg.get('q',.88);pa=cfg.get('pa',80);pb=cfg.get('pb',80);pu=cfg.get('pu',80)
    va=cfg.get('va',5.);rot=cfg.get('ro',100);vp=cfg.get('porv',1.9);ag=dict(temp_c=T);load=cfg.get('load','dummy27')
    def drv(node,*pts):return b.drive(node,pts)
    def breaker(when):
        return f"Vbreak br 0 PWL(0 5 {when-5e-8:.12g} 5 {when+5e-8:.12g} 0)\nS_vgg vgg_in_pre vgg_in br 0 SWOPEN\n.model SWOPEN SW(Ron=.1 Roff=100Meg Vt=2.5 Vh=.1)"
    t0=.008;rc=t0;d=drv('vdd',(0,0),(.0002,va))
    g=drv('vgg',(0,0),(.0001,-2.8),(.005,-2.8),(.006,-1.35))
    tr='.tran 2u 16m 7.7m 2u';leak=cfg.get('leak',0.);gate0=None
    hot=dict(mos_model='AO3407A_VDMOS_WC',vref_u3=2.5*1.0055+.0015,zka_u3=1.,
             r10=11e3*1.002125,r11=10e3*.997875,u2b_vos=.003,u2_iib=-5e-9,u2_tpd=130e-9,u2_isink=.015,c_bulk_each=1.7e-6,c23_val=1.7e-6)
    if cfg.get('tight'):
        e=.0005+abs(T-25)*1e-5
        hot.update(r10=11000*(1+e),r11=10000*(1-e))
    if typ=='dip':
        dt=cfg['dt']*1e-6;vlow=cfg['low'];rc=t0+.00002+dt;g0=t0
        d=drv('vdd',(0,0),(.0002,5),(t0,5),(t0+.00002,vlow),(rc,vlow),(rc+.00002,5));tr='.tran .35u 13m 7.8m .35u'
        ag.update(div(T),extra_lines=breaker(t0),c_bulk_each=1.9e-6 if cfg['dt']==20 else 2.64e-6)
    elif typ=='race':
        t0=.003+cfg.get('open_phase_us',90)*1e-6;rc=t0
        d=drv('vdd',(0,0),(.003,0),(.00305,va));g=drv('vgg',(0,0),(.0001,-2.8));tr='.tran .1u 4.5m 2.95m .1u'
        ag.update(div(T),extra_lines=breaker(t0))
    elif typ=='open':
        t0=.080;rc=t0;ag.update(div(T),extra_lines=breaker(t0),c_bulk_each=2.64e-6)
        tr='.tran 2u 86m 79.7m 3u'
    elif typ in ('cold12','insuff','normal'):
        t0=.003;rc=t0;rise=cfg.get('rise',50)*1e-6
        g=drv('vgg',(0,0),(.0001,cfg.get('bias',-2.8)))
        d=drv('vdd',(0,0),(t0,0),(t0+rise,va));end=t0+rise+(.0025 if typ=='normal' else .00045)
        # TMAX <=0.2 us in the slow envelope; small step near very fast edge.
        stepu=.07 if rise<=100e-6 else .18
        tr=f'.tran {stepu}u {end:g} 2.98m {stepu}u'
        ag.update(hot,r_src_vdd=.1,l_wire_vdd=.1e-6)
        if typ=='normal':
            # Normal operation must not miscompare with the high/late OVP-tripping corner.
            # Here use nominal reference/divider and reproduce most-unfavourable output resistance.
            ag=dict(temp_c=T,r_src_vdd=.1,l_wire_vdd=.1e-6,u2_tpd=130e-9,u2_isink=.015)
    elif typ=='warm':
        t0=.004;rc=t0
        g=drv('vgg',(0,0),(.0001,-2.8));d=drv('vdd',(0,0),(.0002,5),(t0,5),(t0+.000002,7))
        tr='.tran .02u 5m 3.8m'
        ag.update(hot,r_src_vdd=cfg['r'],l_wire_vdd=cfg['l']*1e-6)
    elif typ=='ripple':
        t0=.004;rc=t0;g=drv('vgg',(0,0),(.0001,-2.8))
        points=[(0,0),(.0002,4.85),(t0,4.85),(t0+2e-6,5.15)]
        for i in range(1,9):points.append((t0+2e-6+i*.00005,5.11 if i%2 else 5.15))
        d=drv('vdd',*points);tr='.tran .05u 5.5m 3.8m .05u'
        ag.update(r_src_vdd=.1,l_wire_vdd=.1e-6,u2_tpd=130e-9)
    else:raise ValueError(typ)
    if cfg.get('lowtrip'):
        e=.0005+abs(T-25)*1e-5; er=.001+abs(T-25)*100e-6
        ag.update(vref_u3=2.5*(1-er)-.0015,zka_u3=1,r10=11000*(1-e),r11=10000*(1+e),u2b_vos=-.003,u2_iib=-5e-9)
    # Keep ground-truth comparator offsets modelled independently from the operating detector's Iib.
    deck=make(b,cfg['id'],d,g,tr,load,fit(T,target),pa,pb,pu,ro=rot,por_v=vp,leak=leak,**ag)
    if cfg.get('force_bus'):
        # Inject an explicitly stiff local IC-supply rail with the same commanded
        # PWL. This is a different fixture, not a claim that J3 can sink Q1.
        deck=deck.replace('.options reltol',d.replace('Vvdd vdd_src_raw','VforceBUS vdd_bus')+'\n.options reltol')
    if cfg.get('retained'):
        # Adversarial out-of-recommended-zone diagnosis ONLY. Assume U7 actively
        # sources a remembered HIGH while unqualified (supply above 1.9V and
        # POR timer as yet unexpired). Does NOT claim TI behaves like this.
        p=deck.index('.subckt TLV1832_B4 ');e=deck.index('.ends',p)+len('.ends')
        pp=deck[p:e].replace('TLV1832_B4','U7_HIGH_MEMORY')
        k2='Rin inp inm 100Meg'
        pp=pp.replace(k2,'Bretain vcc out I={(1-V(ready))*(.5+.5*tanh((V(vcc,vee)-1.9)/.005))*ISINK*tanh(max(V(vcc,out),0)/RO/ISINK)}\n'+k2)
        if cfg.get('bounded'):
            # No active-HIGH extrapolation after the rail has risen above 2.7V.
            # Optional 130ns command lag, explicitly separated from the standard POR.
            sec='Bwindow window 0 V={.5+.5*tanh((2.7-V(vcc,vee))/.005)}\n'
            grace=cfg.get('grace_ns',0)
            sec+=('Rmem window delayed 1k\nCmem delayed 0 '+str(float(grace)/.693147)+'p\n') if grace else 'Emem delayed 0 window 0 1\n'
            pp=pp.replace('Bretain vcc out I={(1-V(ready))','Bretain vcc out I={V(delayed)*(1-V(ready))').replace('Rin inp inm 100Meg',sec+'Rin inp inm 100Meg')
        deck=deck.replace('Xu7 v_mid_ref v_msns vdd_bus 0 u7_out TLV1832_B4','Xu7 v_mid_ref v_msns vdd_bus 0 u7_out U7_HIGH_MEMORY')
        deck=deck.replace('.options reltol',pp+'\n.options reltol')
    keys=['time','v(tp1)','v(tp3)','v(vdd_bus)','v(vgate_q2)','v(u7_out)','v(en_fast)','v(en_start)','v(v_msns)','v(v_mid_ref)','v(arm)','v(ov)','i(vq2sense)','v(xu7.ready)']
    if cfg.get('force_bus'):keys.append('i(vforcebus)')
    mode='initial'
    try:w=b.ENGINE.run_deck(deck,keys)
    except RuntimeError as e:
        if 'timestep too small' not in str(e).lower():raise
        # SPICE can skip the abrupt 0.1us gate-switch edge on first grid; halve
        # max transient step, leave every circuit parameter + criterion unchanged.
        ts=tr.split();step=float(ts[1][:-1]);ts[1]=f'{step/2:g}u'
        if len(ts)==5:ts[-1]=f'{float(ts[-1][:-1])/2:g}u'
        alt=deck.replace(tr,' '.join(ts));w=b.ENGINE.run_deck(alt,keys);mode='half_step_after_aborted_initial'
    t=w['time'];v=w['v(tp1)'];dd=w['v(vdd_bus)'];ov=w['v(ov)']; gate=w['v(vgate_q2)'];qgs=[x-y for x,y in zip(gate,dd)]
    k=bisect.bisect_left(t,t0);j=bisect.bisect_left(t,rc); i1=bisect.bisect_left(t,t0+.001)
    def valat(ts,vec):
        if ts<t[0] or ts>t[-1]:return None
        n=bisect.bisect_left(t,ts)
        if n==0:return vec[0]
        return vec[n-1]+(vec[n]-vec[n-1])*(ts-t[n-1])/(t[n]-t[n-1])
    stable=next((n+1 for n in range(len(t)-1,k-1,-1) if v[n]>=.5),k)
    ms=(t[stable]-t0)*1000 if stable<len(t) else None
    # Rebound measured from running minimum, never final minus VDD or fixed initial voltage.
    mn=v[k];bump=0.;bi=k;mi=k;mnix=k
    for i in range(k,len(t)):
        if v[i]<mn:mn=v[i];mnix=i
        if i>=j and v[i]-mn>bump:bump=v[i]-mn;bi=i;mi=mnix
    peak=max(v);pre=min(v[max(0,bisect.bisect_left(t,t0-.00015)):k],default=float('nan'))
    offpulse=any(ov[i]<.5*dd[i] for i in range(k,len(t))) if typ=='ripple' else None
    if typ=='dip':ok=pre>4.8 and ms is not None and ms<=1 and bump<.050
    elif typ=='race' or typ=='insuff':ok=peak<.050
    elif typ=='open':ok=pre>4.8 and ms is not None and ms<=1 and bump<.05
    elif typ=='warm':ok=pre>4.8 and peak<=5.4 and abs(qgs[-1])<.2 and w['v(en_fast)'][-1]<.5 and (load!='dummy27' or v[-1]<.2)
    elif typ=='cold12':ok=peak<=5.4 and (cfg.get('rise',50)>50 or peak<.05)
    elif typ=='normal':ok=abs(v[-1]-va)<.1 and peak<=5.4
    elif typ=='ripple':ok=pre>4.70 and min(v[k:])>4.70 and not offpulse
    # Independent cause/effect diagnostics, including high-impedance interval and replenishing current.
    res=dict(case=cfg['id'],kind=typ,temp_C=T,Q3_target_at_T_250uA_V=target,Rout_ohm=rot,pa_us=pa,pb_us=pb,pu_us=pu,Vpor_V=vp,divider_PN_envelope=('0.05pct_10ppm' if cfg.get('tight') else 'legacy_wider_or_nominal'),
        Vdd_cmd_V=va if typ not in ('warm','ripple') else (7 if typ=='warm' else 5.15),Vgg_static_cmd_V=cfg.get('bias',''),rise_us=cfg.get('rise',''),load=load,wire_R_ohm=ag.get('r_src_vdd',.2),wire_L_uH=ag.get('l_wire_vdd',.5e-6)*1e6,
        dip_V=cfg.get('low',''),dwell_us=cfg.get('dt',''),added_D7_uA=leak,t0_s=t0,t_recovery_start_s=rc,TP1_pre_V=pre,TP1_peak_V=peak,TP1_end_V=v[-1],
        TP1_at1ms_V=valat(t0+.001,v),TP1_settled_toff_ms=ms,rebound_V=bump,TP1_low_before_rebound_V=v[mi],TP1_rebound_peak_V=v[bi],rebound_time_s=t[bi],
        Vdd_bus_min_during_dip_V=min(dd[k:j+1]) if typ=='dip' else None,U7_min_ready_during_dip=min(w['v(xu7.ready)'][k:j+1]) if typ=='dip' else None,supply_fixture='FORCED_IC_RAIL' if cfg.get('force_bus') else 'J3_PROTECTED',ideal_driver_peak_sink_A=max(w['i(vforcebus)'][k:j+1]) if cfg.get('force_bus') else None,ideal_driver_peak_source_A=-min(w['i(vforcebus)'][j:]) if cfg.get('force_bus') else None,Q2_Vgs_at_rebound_V=qgs[bi],Q2_branch_peak_A=max(w['i(vq2sense)'][j:]),U7_ready_at_rebound=w['v(xu7.ready)'][bi],EN_FAST_peak_V=max(w['v(en_fast)'][k:]),Vdd_bus_peak_V=max(dd),
        ripple_OV_driver_low=offpulse,solver=mode,passed=bool(ok))
    if cfg.get('raw'):
        rd=out/'raw';rd.mkdir(exist_ok=True)
        with gzip.open(rd/(cfg['id']+'.csv.gz'),'wt',encoding='utf8',newline='') as fh:
            wr=csv.writer(fh);wr.writerow(['time','v(tp1)','v(vdd_bus)','v(en_fast)','v(en_start)','v(u7_out)','Q2_Vgs_V','i(vq2sense)','sense_diff_V','U7_ready'])
            wr.writerows([[format(x,'.17g' if ix==0 else '.12g') for ix,x in enumerate((t[i],v[i],dd[i],w['v(en_fast)'][i],w['v(en_start)'][i],w['v(u7_out)'][i],qgs[i],w['i(vq2sense)'][i],w['v(v_msns)'][i]-w['v(v_mid_ref)'][i],w['v(xu7.ready)'][i]))] for i in range(len(t))])
    if cfg.get('trace') or (not ok and cfg.get('onfail_trace')):
        path=out/(cfg['id']+'.csv')
        ix=set(range(0,len(t),max(1,len(t)//1400)))|{k,j,mi,bi,len(t)-1,v.index(peak)}
        if stable<len(t):ix.add(stable)
        with path.open('w',newline='',encoding='utf8') as f:
            wr=csv.writer(f);wr.writerow(keys+['Q2_Vgs_V','sense_diff_V'])
            wr.writerows([[format(w[key][i],'.9g') for key in keys]+[qgs[i],w['v(v_msns)'][i]-w['v(v_mid_ref)'][i]] for i in sorted(ix)])
    return res
def jobs(suite):
    C=[]
    def add(kind,**kw):C.append(dict(kind=kind,**kw))
    if suite=='core':
        for lo,dt in itertools.product([1.,2.35,0.],[20,100,200,1000]):
            add('dip',id=f'dip_{lo:g}V_{dt}us',low=lo,dt=dt,pa=0,pb=0,pu=200,leak=10,trace=(dt==20))
        # Check elevated power-valid boundary (TI guarantees specified operation only from 2.7V).
        for lo in (1.,2.35,0.):
            add('dip',id=f'dip_hiPOR_{lo:g}V_20us',low=lo,dt=20,pa=0,pb=0,pu=200,leak=10,porv=2.7,trace=True)
        for p,q in itertools.product((1.9,2.7),(.88,1.0)):
            add('race',id=f'race_{p:g}_{q:g}',pa=0,pb=0,pu=200,leak=10,porv=p,q=q,trace=True)
        for T,q in itertools.product((0,25,70),(.88,1.,2.5)):
            add('open',id=f'open_{T}C_{q:g}',q=q,T=T,leak=10,trace=q==.88)
        for q in (.88,1.0):add('race',id=f'race_phase140_{q:g}',pa=0,pb=0,pu=200,leak=10,q=q,open_phase_us=140,trace=True)
    if suite=='normal':
        for T,q,vi in itertools.product((0,25), (1.,2.5), (4.85,5,5.15)):
            add('normal',id=f'start_{T}_{q:g}_{vi:g}',T=T,q=q,va=vi,rise=200)
        for T,q in [(0,2.57),(70,.88)]:
            for vi in (4.85,5.15):add('normal',id=f'start_Tedge_{T}_{q:g}_{vi:g}',T=T,q=q,va=vi,rise=200)
        for T,q in itertools.product((0,25,70),(.88,2.57)):
            add('ripple',id=f'ripple_{T}_{q:g}',T=T,q=q,onfail_trace=(T==70))
    if suite=='warm':
        for (r,l),q,load in itertools.product(((.1,.1),(.2,.5)),(.88,1.,2.5),('dummy27','noload')):
            add('warm',id=f'warm_{r:g}_{q:g}_{load}',r=r,l=l,q=q,load=load,onfail_trace=True)
    if suite=='cold':
        for rise,(pa,pb,pu),load in itertools.product((20,50,100,250,500,1000,2000,5000),itertools.product((80,200),repeat=3),('dummy27','noload')):
            add('cold12',id=f'cold_{rise}_{pa}_{pb}_{pu}_{load}',va=12,rise=rise,pa=pa,pb=pb,pu=pu,load=load)
    if suite=='asym':
        for vi,bias,(pa,pb,pu) in itertools.product((5.15,12),(0,-1.35),itertools.product((0,80,200),repeat=3)):
            add('insuff',id=f'insuff_{vi:g}_{bias:g}_{pa}_{pb}_{pu}',va=vi,bias=bias,pa=pa,pb=pb,pu=pu,rise=50)
    if suite=='core':
        for c in C:c['raw']=True
    if suite=='ripple_lowtrip':
        for T,q in itertools.product((0,25,70),(.88,2.57)):
            for typ in ('normal','ripple'):
                add(typ,id=f'lowtrip_{typ}_{T}_{q:g}',T=T,q=q,va=5.15,rise=200,lowtrip=True,onfail_trace=True)
    if suite=='grayzone':
        for lo,dt in itertools.product((0.,1.,2.35),(20,100,200,1000)):
            add('dip',id=f'diag_high_{lo:g}V_{dt}us',low=lo,dt=dt,pa=0,pb=0,pu=200,leak=10,porv=2.7,retained=True,trace=dt==20)
    if suite=='forced_bus':
        for p,lo,dt in itertools.product((1.9,2.7),(0.,1.,2.35),(20,100,200,1000)):
            add('dip',id=f'forced_{p:g}_{lo:g}V_{dt}us',low=lo,dt=dt,pa=0,pb=0,pu=200,leak=10,porv=p,force_bus=True,trace=(dt==20),raw=True)
    if suite=='bounded_grayzone':
        for lo,dt in itertools.product((0.,1.,2.35),(20,100,200,1000)):
            add('dip',id=f'diag_bounded_{lo:g}V_{dt}us',low=lo,dt=dt,pa=0,pb=0,pu=200,leak=10,porv=2.7,retained=True,bounded=True,trace=dt==20)
        add('dip',id='diag_bounded_2.35V_20us_130ns',low=2.35,dt=20,pa=0,pb=0,pu=200,leak=10,porv=2.7,retained=True,bounded=True,grace_ns=130,trace=True)
    if suite.endswith('_tight'):
        C=jobs(suite[:-6]);
        for c in C:c['tight']=True;c['id']+='_tight'
    return C
def wrapped(job):
    try:return run_case(job)
    except Exception:return dict(case=job[0]['id'],kind=job[0]['kind'],passed=False,error=traceback.format_exc())
def main():
    ap=argparse.ArgumentParser();ap.add_argument('suite',choices=['core','normal','warm','cold','asym','warm_tight','cold_tight','asym_tight','ripple_lowtrip','grayzone','bounded_grayzone','forced_bus']);ap.add_argument('--out',type=Path,default=HERE/'evidence');ap.add_argument('--workers',type=int,default=3);args=ap.parse_args()
    C=jobs(args.suite);args.out.mkdir(exist_ok=True,parents=True)
    jobsargs=[(c,str(args.out.resolve())) for c in C]; rows=[]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for row in ex.map(wrapped,jobsargs):
            rows.append(row)
            with (args.out/(args.suite+'.csv')).open('w',newline='',encoding='utf8') as f:
                fields=list(dict.fromkeys(k for r in rows for k in r));w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
            print(row['case'],row['passed'],row.get('TP1_peak_V'),row.get('rebound_V'),row.get('error',''),flush=True)
    return 0 if all(r['passed'] for r in rows) else 1
if __name__=='__main__':sys.exit(main())
