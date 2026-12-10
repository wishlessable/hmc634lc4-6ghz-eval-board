"""Thermal gate ONLY, using separately established conservative bounds. NO hardware control."""
import argparse, math, sys
def assess(t,p,r):
    if not all(map(math.isfinite,(t,p,r))) or t < -273.15 or p<=0 or r<89.46:
        raise ValueError('Require finite Tpkg upper bound, positive Pdiss upper, theta upper >= datasheet 89.46.')
    tc=t+p*r; plim=max(0,1-max(0,t-85)*.01117)
    return t<=85 and tc<=150 and tc<175 and p<=plim,tc,plim
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__,epilog='Tpkg is package-bottom metal slug, NOT board backside, sink, lid or ambient.')
    a.add_argument('--tpkg-upper',type=float,required=True,help='bounded slug temperature including calibration uncertainty, degC')
    a.add_argument('--p-upper',type=float,required=True,help='bounded actual heat dissipated in U1, watt')
    a.add_argument('--theta-upper',type=float,required=True,help='justified upper channel-to-slug K/W; nominal alone is not a certified upper bound')
    x=a.parse_args()
    try:ok,t,p=assess(x.tpkg_upper,x.p_upper,x.theta_upper)
    except ValueError as ex:a.error(str(ex))
    print(f'{"WITHIN_THERMAL_SCREEN_ONLY" if ok else "HOLD"}: Tch_upper={t:.3f} C, Pderating_max={p:.3f} W; not permission to energize.')
    sys.exit(0 if ok else 1)
