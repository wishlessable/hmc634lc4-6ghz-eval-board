"""Model-only Rev C sensitivity, derived from RevB5/NextVerification/thermal/thermal.py at a7ea33c under project MIT license. No CAD output. SI internally."""
import math
def via_areas(wall,convention,n,d):
    D=d*.001;t=wall*1e-6
    di,do=(D,D+2*t) if convention=='ID' else (D-2*t,D)
    if not (0<di<do):raise ValueError('barrel geometry')
    return n*math.pi*(do**2-di**2)/4,n*math.pi*di**2/4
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
def network(mounted, *, nvia=9, d=.30, kfill=.35, kfr=(.33,.33,.33),
            outer_um=35, rsa=6, wall=25, side=12, tim=.15, contact_frac=.80):
    conv,kcu,occ,h,rjoint='ID',390,(.60,.95,.65,.92),(9,7),.5
    tim_mm,ktim,frac,rcontact,ral=tim,3,contact_frac,1,1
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
    ac,af=via_areas(wall,conv,nvia,d)
    layers=[outer_um*1e-6,.0000152,.0000152,outer_um*1e-6]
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
                g=kfr[j]*(acell-(ac+af if i==0 else 0))/ds[j]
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
