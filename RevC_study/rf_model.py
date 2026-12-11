"""Uniform covered GCPW slice, derived from RevB5/rf/replay_fem.py at a7ea33c under project MIT license. Not an assembled-board simulation."""
from functools import lru_cache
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
def cross(width,gap,h,dk,df,*,mask_er=3.8,mask_top_mm=.01524,mask_gap_mm=.03048):
    """2D 静电模型，阻焊厚度分别取铜面上方、间隙内的值（mm）。"""
    if mask_er < 1 or not 0 < mask_top_mm < gap/2 or not 0 < mask_gap_mm < .30:
        raise ValueError("阻焊参数超出网格几何范围")
    half=width/2
    side=half+gap
    t,mt,ms,etch=.04064,mask_top_mm,mask_gap_mm,.01778
    x=axis([0,half,half+mt,side-mt,side,side+.30,4])
    y=axis(sorted({0,h,h+ms,h+t,h+t+mt,h+.30,4}))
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
    er=np.where(substrate,dk,1.)
    bare,pc,_=solve(er)
    covered,pcm,_=solve(np.where(mask,mask_er,er))
    return ((inductance,bare,cf,pc[substrate].sum()*df/bare),
            (inductance,covered,cf,(pcm[substrate].sum()*df+pcm[mask].sum()*.030)/covered))


def covered_line(dk,df,width=.306,gap=.200,h=.2104,f=6e9,length=11.1688):
    l,c,cf,tand=cross(width,gap,h,dk,df)[1]
    w=2*np.pi*f
    zser=1j*w*l+(1+1j)*np.sqrt(np.pi*f*4*np.pi*1e-7/5.8e7)*cf
    ypar=w*c*(1j+tand)
    gamma,zc=np.sqrt(zser*ypar),np.sqrt(zser/ypar)
    # No mismatch term: intrinsic propagation loss alone for specified covered length.
    return float(zc.real),float(gamma.real*length*1e-3*20/np.log(10))
