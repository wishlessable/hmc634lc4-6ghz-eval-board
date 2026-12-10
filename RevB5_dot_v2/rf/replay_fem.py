"""Independent SciPy replay of B4's quasi-TEM FEM; not a MATLAB run or VNA result.
Derived from THRU/MATLAB/{thru_cross_section.m,launch/*.m} and
MainBoard_MATLAB/verify_revb4_full_copper.m at Git cb654ad (repository license applies).
"""
import argparse
import csv
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

EPS=8.8541878128e-12
C0=299792458
Z0=50
TAPS=(.37,0.,.74)
MODES=("matched","seriesL","shuntC")

def axis(breaks):
    vec=[breaks[0]]
    for a,b in zip(breaks,breaks[1:]):
        if b<=a: raise ValueError(f"Invalid geometry axis: {breaks}")
        half=(b-a)/2
        ds=[.0012]
        while sum(ds)<half:
            ds.append(min(ds[-1]*1.18,.07))
        ds=np.array(ds)*(half/sum(ds))
        local=a+np.cumsum(np.r_[ds,ds[::-1]])
        local[-1]=b
        vec.extend(local.tolist())
    return np.array(vec)

@lru_cache(maxsize=None)
def cross(width,gap,h):
    half=width/2
    side=half+gap
    t,mt,ms,etch=.04064,.01524,.03048,.01778
    x=axis([0,half,half+mt,side-mt,side,side+.30,4])
    y=axis([0,h,h+ms,h+t,h+t+mt,h+.30,4])
    xr,yr=np.meshgrid(x,y)
    offset=np.interp(x,[0,half,side,side+.30,4],[0,-etch/2,etch/2,0,0])
    vx=((xr+offset*np.clip((yr-h)/t,0,1))*1e-3).ravel(order='F')
    vy=(yr*1e-3).ravel(order='F')
    xr=xr.ravel(order='F'); yr=yr.ravel(order='F')
    ident=np.arange(vx.size).reshape((y.size,x.size),order='F')
    sw,se,nw,ne=(q.ravel(order='F') for q in (ident[:-1,:-1],ident[:-1,1:],ident[1:,:-1],ident[1:,1:]))
    tri=np.vstack((np.column_stack((sw,se,ne)),np.column_stack((sw,ne,nw))))
    tx,ty=vx[tri],vy[tri]
    da=(tx[:,1]-tx[:,0])*(ty[:,2]-ty[:,0])-(tx[:,2]-tx[:,0])*(ty[:,1]-ty[:,0])
    assert np.all(da>0)
    bx=ty[:,[1,2,0]]-ty[:,[2,0,1]]
    by=tx[:,[2,0,1]]-tx[:,[1,2,0]]
    i=np.tile(np.arange(3),3);j=np.repeat(np.arange(3),3)
    stiffness=(bx[:,i]*bx[:,j]+by[:,i]*by[:,j])/(2*da[:,None])
    xc=xr[tri].mean(axis=1);yc=yr[tri].mean(axis=1)
    substrate=yc<h
    metal=(yc>h)&(yc<h+t)&((xc<half)|(xc>side))
    mh=np.where((xc<half+mt)|(xc>side-mt),t+mt,ms)
    mask=(yc>h)&(yc<h+mh)&(~metal)
    level=(yr>=h-1e-10)&(yr<=h+t+1e-10)
    sig=level&(xr<=half+1e-10)
    gnd=(level&(xr>=side-1e-10))|(yr==0)
    free=~(sig|gnd|(xr==x[-1])|(yr==y[-1]))
    def solve(er):
        m=coo_matrix(((er[:,None]*stiffness).ravel(),(tri[:,i].ravel(),tri[:,j].ravel())),shape=(vx.size,vx.size)).tocsc()
        v=sig.astype(float); rhs=-m@v
        v[free]=spsolve(m[free,:][:,free],rhs[free])
        gt=(np.sum(bx*v[tri],axis=1)/da)**2+(np.sum(by*v[tri],axis=1)/da)**2
        pc=EPS*er*da*gt
        return pc.sum(),pc,gt
    vacuum,_,g2=solve(np.ones(xc.size))
    surf=np.zeros(xc.size)
    for u,v in ((0,1),(1,2),(2,0)):
        a,b=tri[:,u],tri[:,v]
        physical=(~metal)&((sig[a]&sig[b])|(gnd[a]&gnd[b]))
        surf+=physical*np.hypot(tx[:,u]-tx[:,v],ty[:,u]-ty[:,v])
    cf=2*(EPS/vacuum)**2*sum(surf*g2)
    inductance=1/(C0**2*vacuum)
    er=np.where(substrate,4.4,1.)
    bare,pc,_=solve(er)
    covered,pcm,_=solve(np.where(mask,3.8,er))
    return ((inductance,bare,cf,pc[substrate].sum()*.020/bare),
            (inductance,covered,cf,(pcm[substrate].sum()*.020+pcm[mask].sum()*.030)/covered))

def load(path):
    return np.loadtxt(path,skiprows=1,delimiter=',',ndmin=2)

def line(gl,z):
    gl,z=np.broadcast_arrays(gl,z)
    d=np.cosh(gl); b=np.sinh(gl)
    return np.stack((d,z*b,b/z,d),axis=-1).reshape((-1,2,2))

def prop(p,f,length):
    l,c,cf,loss=p
    w=2*np.pi*f
    rs=np.sqrt(np.pi*f*4*np.pi*1e-7/5.8e7)
    zs=1j*w*l+(1+1j)*rs*cf
    yp=w*c*(1j+loss)
    return line(np.sqrt(zs*yp)*length*.001,np.sqrt(zs/yp))

def identity(f):
    return np.broadcast_to(np.eye(2,dtype=complex),(len(f),2,2)).copy()

def reverse(t):
    v=t.copy()
    v[:,0,0],v[:,1,1]=t[:,1,1],t[:,0,0]
    return v

def db(t):
    a,b,c,d=t.reshape((-1,4)).T
    b=b/Z0;c=c*Z0
    den=a+b+c+d
    with np.errstate(divide="ignore"):
        return 20*np.log10(np.abs((a+b-c-d)/den)),20*np.log10(np.abs(2/den))

def profile_at(rows,x):
    row=rows[np.searchsorted(rows[:,0],x,side='right')-1]
    a,b,w0,w1,g0,g1,l2=row
    q=(x-a)/(b-a)
    return w0+q*(w1-w0),g0+q*(g1-g0),.2104 if l2 else 1.59

def ends(rows,f):
    breaks=np.unique(np.r_[rows[:,:2].ravel(),TAPS])
    spans=[]
    for a,b in zip(breaks,breaks[1:]):
        q=np.linspace(a,b,1+int(np.ceil((b-a)/.07)))
        spans.extend(zip(q[:-1],q[1:]))
    parts=[prop(cross(*profile_at(rows,(a+b)/2))[0],f,b-a) for a,b in spans]
    il=.035*np.sqrt(f/1e9)
    rho=.1/2.1; xn=2*rho/np.sqrt(1-rho**2)*f/6e9
    out=[]
    for tap in TAPS:
        inward,outward=identity(f),identity(f)
        for (a,b),p in zip(spans,parts):
            if b<=tap+1e-10: outward=outward@p
            else:
                assert a>=tap-1e-10
                inward=inward@p
        rev=reverse(outward)
        stub=identity(f);stub[:,1,0]=rev[:,1,0]/rev[:,0,0]
        for mode in MODES:
            react=identity(f)
            mismatch=0
            if mode=="seriesL": react[:,0,1]=1j*Z0*xn
            if mode=="shuntC": react[:,1,0]=1j*xn/Z0
            if mode!="matched": mismatch=10*np.log10(1+(xn/2)**2)
            con=line(np.log(10)/20*(il-mismatch)+1j*2*np.pi*f*(9.66+tap)*1e-3/C0,Z0)@react
            assert np.max(np.abs(db(con)[1]+il))<1e-9
            out.append(con@stub@inward)
    return out

def covered(rows,n,f):
    cuts=np.linspace(rows[0,0],rows[-1,1],n+1)
    # MATLAB masked builds interpolate continuous node values using first interval.
    nodes=np.r_[rows[:,0],rows[-1,1]]
    widths=np.r_[rows[:,2],rows[-1,3]]
    gaps=np.r_[rows[:,4],rows[-1,5]]
    out=identity(f)
    for a,b in zip(cuts,cuts[1:]):
        x=(a+b)/2
        w=np.interp(x,nodes,widths);g=np.interp(x,nodes,gaps)
        out=out@prop(cross(w,g,.2104)[1],f,b-a)
    return out

def write(path,names,rows):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f);w.writerow(names);w.writerows(rows)

def main():
    p=argparse.ArgumentParser()
    for flag in ("profiles","baseline","out"):
        p.add_argument("--"+flag,type=Path,required=True)
    o=p.parse_args();o.out.mkdir(parents=True,exist_ok=True)
    geom=json.loads((o.profiles/"rf_geometry.json").read_text(encoding="utf-8"))
    f=np.arange(5000,8001,10)*1e6;i6=100
    assert f[i6]==6e9
    mat=loadmat(o.baseline/"THRU_TaperB/MATLAB/taper_materials_cache.mat",simplify_cells=True)["mat"]["main"]
    mat=(mat["externalL"],mat["C"][1],mat["currentFactor"],mat["lossTangent"][1])
    mb=ends(load(o.profiles/"MainBoard_launch_profile.csv"),f)
    th=ends(load(o.profiles/"THRU_SingleEnd_W18_profile.csv"),f)
    step=covered(load(o.profiles/"MainBoard_maskstep_profile.csv"),10,f)
    taper=covered(load(o.profiles/"MainBoard_u1_taper_profile.csv"),14,f)
    feed=step@prop(mat,f,17.8688-6.700)
    s=[db(e@feed@taper) for e in mb]
    rows=[(tap,mode,s[i][0][i6],s[i][1][i6]) for i,(tap,mode) in enumerate((t,m) for t in TAPS for m in MODES)]
    write(o.out/"replay_main_6GHz.csv",("Contact_mm","Reactance","ToU1_S11_dB","ToU1_S21_dB"),rows)
    thstep=covered(load(o.profiles/"THRU_SingleEnd_W18_maskstep_profile.csv"),10,f)
    thmid=prop(mat,f,42.-2*6.700)
    t=[e@thstep for e in th]
    ths=db(t[0]@thmid@reverse(t[0]))
    variants=list((x,m) for x in TAPS for m in MODES)
    th_cases=[(*variants[a],*variants[b],*(x[0] for x in db(t[a][i6:i6+1]@thmid[i6:i6+1]@reverse(t[b][i6:i6+1]))))
              for a in range(9) for b in range(9)]
    write(o.out/"replay_thru_6GHz_81.csv",("J1_contact_mm","J1_reactance","J2_contact_mm","J2_reactance","S11_dB","S21_dB"),th_cases)
    write(o.out/"replay_5to8GHz.csv",("Frequency_GHz","Main_nominal_S11_dB","Main_nominal_S21_dB","Main_worst9_S11_dB","THRU_nominal_S11_dB","THRU_nominal_S21_dB"),
          zip(f/1e9,s[0][0],s[0][1],np.max([a for a,b in s],axis=0),*ths))
    with (o.baseline/"MainBoard_MATLAB/mainboard_9cases_6GHz.csv").open(encoding="utf-8-sig") as rf:
        ref=list(csv.DictReader(rf))
    delta=max(abs(a-float(r["RevB_ToU1_S11_dB"])) for (_,_,a,_),r in zip(rows,ref,strict=True))
    dct=dict(tool="SciPy sparse independent FEM, not required MATLAB execution",worst_6GHz_S11_dB=max(r[2] for r in rows),
             pass_6GHz_count=int(sum(r[2]< -20 for r in rows)),max_abs_delta_vs_published_9_S11_dB=delta,
             thru_nominal_6GHz_S11_dB=float(ths[0][i6]),thru_nominal_6GHz_S21_dB=float(ths[1][i6]),
             thru_worst_81_6GHz_S11_dB=float(max(r[-2] for r in th_cases)),
             thru_pass_81_6GHz_count=int(sum(r[-2]< -20 for r in th_cases)),board_sha256=geom["board_sha256"])
    print(json.dumps(dct,indent=2))
    (o.out/"replay_fem.json").write_text(json.dumps(dct,indent=2)+"\n",encoding="utf-8")
    return 0 if delta<0.0005 and dct["pass_6GHz_count"]==9 else 1

if __name__=="__main__":
    raise SystemExit(main())
