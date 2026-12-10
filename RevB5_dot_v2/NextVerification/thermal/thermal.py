"""B5 thermal screening: 4 sheets × concentric rings + 9 plated barrels. SI internally.
No third-party dependencies. Run from any directory: python thermal.py
"""
import argparse, csv, gzip, hashlib, io, json, math, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BOARD = 'fb6561536e099e49cdebc5f8492dd8cc07d152ebc4500e22c9c82e1adebd58f8'
RCH = 89.46
# Lateral copper occupancy is effective, not etched area; calibrated inputs still needed.
# Each tuple: wall_um, diameter_convention, kCu, kCore, kFR4, foil_eff_F/L2/L3/B,
# combined free surface h_top/bottom [W/m2/K], joint [K/W], TIM t_mm/k/contact_fraction,
# combined TIM contact resistance [K/W], base redistribution [K/W], base to air [K/W].
CASES = {
    'favorable': (35,'ID',400,.6,.45,(.85,.98,.9,.98),(12,10),.25,(.08,6,.95),.3,.3,2),
    'illustrative': (25,'ID',390,.35,.33,(.60,.95,.65,.92),(9,7),.5,(.15,3,.80),1,1,6),
    'adverse': (15,'OD',370,.2,.25,(.30,.80,.35,.70),(5,3),2,(.50,1,.50),6,3,15),
}
def verify_cad():
    pcb=next((ROOT/'KiCad').glob('*.kicad_pcb')); data=pcb.read_bytes()
    assert hashlib.sha256(data).hexdigest()==BOARD, 'PCB revision changed: re-extract geometry'
    s=data.decode()
    dims=[]
    for layer in ('B.Mask','Edge.Cuts'):
        blocks=re.findall(r'\n\t\(gr_rect\b(.*?)\n\t\)',s,re.S)
        obj=next(b for b in blocks if f'(layer "{layer}")' in b)
        xy=[float(a) for a in re.findall(r'\((?:start|end) ([\d.]+) ([\d.]+)\)',obj)[0]]
        xy2=[float(a) for a in re.findall(r'\((?:start|end) ([\d.]+) ([\d.]+)\)',obj)[1]]
        dims.append(tuple(round(abs(i-j),5) for i,j in zip(xy,xy2)))
    assert dims==[(5.2,5.2),(42.,40.)]
    vias=[b for b in re.findall(r'\n\t\(via\b(.*?)\n\t\)',s,re.S) if '(drill 0.3)' in b]
    positions=sorted(tuple(map(float,re.search(r'\(at ([\d.]+) ([\d.]+)\)',b).groups())) for b in vias)
    expected=sorted((x,y) for x in (120.136,121.,121.864) for y in (99.136,100.,100.864))
    assert positions==expected and all('(net "GND")' in b for b in vias)
    pth=json.loads((ROOT/'Verification/POFV_29_PTH_coordinates.json').read_text())['matches']
    assert sorted((p['PTH_x_mm'],-p['PTH_y_mm']) for p in pth if p['ref']=='U1_EP' and p['PTH_diameter_mm']==.30)==expected
    assert re.search(r'\(pad "25" smd roundrect\s*\(at 0 0\)\s*\(size 2.794 2.794\)',s)
    assert all(re.search(r'\(zone\s*\(net "GND"\)\s*\(layer "'+k+r'"\)',s) for k in ['F.Cu','In1.Cu','In2.Cu','B.Cu'])
    return {'sha256_pcb':BOARD,'bounds_mm':dims[1],'bottom_window_mm':dims[0],'ep_copper_side_mm':2.794,'gnd_vias_xy_mm':positions,'via_drill_mm':.30}
def via_areas(wall,convention):
    D=.00030;t=wall*1e-6
    di,do=(D,D+2*t) if convention=='ID' else (D-2*t,D)
    if not (0<di<do):raise ValueError('barrel geometry')
    return 9*math.pi*(do**2-di**2)/4,9*math.pi*di**2/4
def solve(a,b):
    a=[r[:]+[y] for r,y in zip(a,b)]
    for k in range(len(b)):
        q=max(range(k,len(b)),key=lambda i:abs(a[i][k]));a[k],a[q]=a[q],a[k]
        assert abs(a[k][k])>1e-12
        for i in range(k+1,len(b)):
            f=a[i][k]/a[k][k]
            if f:
                for j in range(k,len(b)+1):a[i][j]-=f*a[k][j]
    x=[0.]*len(b)
    for i in reversed(range(len(b))):
        x[i]=(a[i][-1]-sum(a[i][j]*x[j] for j in range(i+1,len(b))))/a[i][i]
    return x
def network(case,mounted,side=12):
    wall,conv,kcu,kfill,kfr,occ,h,rjoint,(tim_mm,ktim,frac),rcontact,ral,rsa=CASES[case]
    # radius boundaries from equal areas. Node 0 is a lumped near-isothermal pad,
    # not the entire board. Outer disk has the same area as the rectangular PCB.
    rp=math.sqrt((.002794**2*(1-.18**2/2))/math.pi)
    rw=math.sqrt(.0052**2/math.pi);rb=math.sqrt(.042*.040/math.pi)
    def rings(a,b,n):return [a*(b/a)**(j/n) for j in range(1,n+1)]
    e=[0,rp]+rings(rp,rw,max(2,side//3))+rings(rw,rb,side)
    area=[math.pi*(b*b-a*a) for a,b in zip(e,e[1:])]
    r=[rp*math.exp(-.25)]+[math.sqrt(a*b) for a,b in zip(e[1:-1],e[2:])]
    n=len(r);m=4*n+1
    A=[[0.]*m for i in range(m)];rhs=[0.]*m;rhs[0]=1.
    def link(i,j,g):
        A[i][i]+=g
        if j is not None:
            A[j][j]+=g;A[i][j]-=g;A[j][i]-=g
    top_loss=[];bot_loss=[]
    ac,af=via_areas(wall,conv)
    layers=[.000035,.0000152,.0000152,.000035]
    ds=[.0002104,.001065,.0002104]
    hv=1/(rcontact+tim_mm*.001/(ktim*.0052**2*frac)) if mounted else 0.
    for j in range(4):
        for i in range(n):
            z=j*n+i
            if i+1<n:
                link(z,z+1,2*math.pi*kcu*layers[j]*occ[j]/math.log(r[i+1]/r[i]))
            if j<3:
                acell=area[i]
                L=ds[j]+(layers[j]+layers[j+1])/2
                g=kfr*(acell-(ac+af if i==0 else 0))/ds[j]
                if i==0:g+=(kcu*ac+kfill*af)/L
                link(z,z+n,g)
            if j==0:link(z,None,h[0]*area[i]);top_loss.append((z,h[0]*area[i]))
            if j==3:
                if mounted and e[i+1]<=rw*(1+1e-12):
                    link(z,m-1,hv*area[i]/(.0052**2))
                else:
                    link(z,None,h[1]*area[i]);bot_loss.append((z,h[1]*area[i]))
    link(m-1,None,1/(ral+rsa) if mounted else 1.) # unit anchors unused dummy node
    t=solve(A,rhs);balance=sum(t[z]*g for z,g in top_loss+bot_loss)+(t[-1]/(ral+rsa) if mounted else 0)
    assert abs(balance-1.)<2e-10
    theta=t[0]+rjoint
    return dict(theta_ext=theta, theta_barrel_only=.0016/(kcu*ac), tboardbottom_per_W=t[3*n],
                tim_bulk=tim_mm*.001/(ktim*.0052**2*frac) if mounted else None,
                base_heat_fraction=t[-1]/(ral+rsa) if mounted else 0.,energy_balance=balance)
def results():
    rows=[]
    for c in CASES:
        for mount in (False,True):
            res=network(c,mount)
            for ta in (0,25,70):
                for p in (.65,.9,1.0):
                    tb=ta+p*res['theta_ext'];tch=tb+p*RCH
                    pder=1-max(0,tb-85)*.01117
                    rows.append(dict(case=c,mount='base' if mount else 'air',Ta_C=ta,Pdiss_W=p,
                        **{k:(round(v,6) if v is not None else '') for k,v in res.items()},
                        Tpkg_bottom_C=round(tb,4),Tchannel_C=round(tch,4),
                        P_at_derating_W=round(max(0,pder),5),
                        abs_limits_exceeded=(p>pder or tch>=175),
                        project_screen_only=('HOLD' if tch>150 or tb>85 or p>pder else 'within_model_only')))
    return rows
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check-cad',action='store_true',help='also require original RevB5 PCB and verification JSON')
    a=ap.parse_args()
    if a.check_cad:print(json.dumps(verify_cad(),ensure_ascii=False),file=sys.stderr)
    rows=results(); w=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
if __name__=='__main__':main()
