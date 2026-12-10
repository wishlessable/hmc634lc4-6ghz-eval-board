"""Unmodified BOM vs tighter R10/R11: two true full-deck DC sweeps per sign check, 0/25/70 C."""
from verify_dc import *
def run():
    b=model.initialize(); fit=b.calibrate(1.8); rows=[]
    for t,variant,s in itertools.product((0,25,70),('both_original','R10_only','R11_only','both_selected'),(-1,1)):
        std=.001+abs(t-25)*25e-6; tight=.0005+abs(t-25)*10e-6
        rt10=tight if variant in ('R10_only','both_selected') else std
        rt11=tight if variant in ('R11_only','both_selected') else std
        r10=11000*(1+s*rt10);r11=10000*(1-s*rt11);vref=2.5*(1+s*(.001+abs(t-25)*100e-6))+s*.0015;vos=s*.003;iib=s*5e-9
        ana=(vref+vos)*(1+r10/r11)+s*5e-9*r10
        d=model.make(b,'study DC','Vvdd vdd_src_raw 0 5','Vvgg vgg_src_raw 0 -2.8','.dc Vvdd 5.19 5.31 0.00025','noload',fit,temp_c=t,vref_u3=vref,zka_u3=1,r10=r10,r11=r11,u2b_vos=vos,u2_iib=iib,r_src_vdd=.01,l_wire_vdd=1e-9)
        w=b.ENGINE.run_deck(d,['v(vdd_bus)','v(v_ref)','v(v_ovs)','v(ov)']);x=w['v(vdd_bus)']
        def cross(y):
            j=next(i for i in range(1,len(y)) if y[i]<=0<y[i-1]);return x[j-1]+(x[j]-x[j-1])*y[j-1]/(y[j-1]-y[j])
        si=cross([a+vos-c for a,c in zip(w['v(v_ref)'],w['v(v_ovs)'])])
        so=cross([v-a/2 for v,a in zip(w['v(ov)'],x)])
        rows.append(dict(temp_C=t,variant=variant,corner=s,R10_ohm=r10,R11_ohm=r11,analytic_trip_V=ana,full_input_cross_V=si,output_half_cross_V=so,status=gate(min(ana,si,so)>=5.2 and max(ana,si,so)<=5.3)))
    csvout(HERE/'results'/'ovp_design_study.csv',rows)
    for r in rows:
        if r['temp_C']==70:print(*r.values())
if __name__=='__main__':run()
