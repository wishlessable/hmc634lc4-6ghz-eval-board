#!/usr/bin/env python3
"""Screen measured/simulated Touchstone 1.x two-port samples; no interpolation."""
import argparse, cmath, csv, hashlib, json, math, sys
from pathlib import Path

UNITS = {'HZ': 1e-9, 'KHZ': 1e-6, 'MHZ': 1e-3, 'GHZ': 1.0}

def read_s2p(path):
    mode = scale = z0 = None
    points, parts = [], []
    for lineno, raw in enumerate(path.read_bytes().decode('utf-8-sig', errors='replace').splitlines(), 1):
        line = raw.partition('!')[0].strip().upper()
        if not line: continue
        if line.startswith('['): raise ValueError('Touchstone v2 not supported; export full 2-port Touchstone v1.')
        if line.startswith('#'):
            fields = line[1:].split()
            if mode or len(fields)!=5 or fields[0] not in UNITS or fields[1]!='S' or fields[2] not in {'MA','RI','DB'} or fields[3]!='R':
                raise ValueError(f'{lineno}: need single explicit # <unit> S RI|MA|DB R 50')
            z0 = float(fields[4])
            if z0 != 50: raise ValueError('Only real common 50 ohm supported.')
            scale,mode = UNITS[fields[0]],fields[2]
            continue
        if mode is None: raise ValueError(f'{lineno}: explicit option line required')
        nums = [float(v.replace('D','E')) for v in line.split()]
        if not all(math.isfinite(v) for v in nums): raise ValueError(f'{lineno}: non-finite input')
        # TS 1.x 2-port order: frequency, S11, S21, S12, S22. Refuse noise records and v2.
        if not parts and len(nums) not in (3,5,7,9): raise ValueError(f'{lineno}: incomplete first row')
        if parts and len(nums) not in (2,4,6): raise ValueError(f'{lineno}: inconsistent continuation or noise block')
        parts += nums
        if len(parts) > 9: raise ValueError(f'{lineno}: too many columns')
        if len(parts) < 9: continue
        f = parts[0]*scale
        if f < 0 or (points and f <= points[-1][0]): raise ValueError(f'{lineno}: frequency must increase')
        ss = []
        for i in range(1,9,2):
            x,y = parts[i:i+2]
            if mode=='RI': val=complex(x,y)
            else:
                mag = x if mode=='MA' else 10**(x/20)
                if mag < 0: raise ValueError(f'{lineno}: negative magnitude')
                val=cmath.rect(mag,math.radians(y))
            ss.append(val)
        points.append((f,ss)); parts=[]
    if not points or parts: raise ValueError('Empty data or incomplete frequency row')
    return points

def safe_ratio(n,d):
    return n/d if d>0 else None

def row(f,s,eps=None):
    a,c,b,d=s                         # S11, S21, S12, S22
    A,B,C,D=abs(a),abs(b),abs(c),abs(d)
    delta=a*d-b*c; dm=abs(delta); q=B*C
    k=safe_ratio(1-A*A-D*D+dm*dm, 2*q)
    n1=1-A*A; n2=1-D*D
    den1=abs(d-a.conjugate()*delta)+q; den2=abs(a-d.conjugate()*delta)+q
    # Strict inequality is used on the differences, including denominator=0 (ideal unilateral).
    nominal=(n1-den1>1e-12 and n2-den2>1e-12 and dm<1-1e-12 and (k is None or k>1+1e-12))
    mu1,mu2 = safe_ratio(n1,den1),safe_ratio(n2,den2)
    cert=None
    if eps is not None:
        ea,ec,eb,ed=eps
        dt=A*ed+D*ea+ea*ed+B*ec+C*eb+eb*ec
        qp=(B+eb)*(C+ec)
        den1u=abs(d-a.conjugate()*delta)+ed+A*dt+ea*(dm+dt)+qp
        den2u=abs(a-d.conjugate()*delta)+ea+D*dt+ed*(dm+dt)+qp
        cert=nominal and (1-(A+ea)**2-den1u>1e-12) and (1-(D+ed)**2-den2u>1e-12) and dm+dt<1-1e-12
    return {'f_GHz':f,'S21_dB':20*math.log10(C) if C else None,'S12_dB':20*math.log10(B) if B else None,
            'K':k,'abs_delta':dm,'mu':mu1,'mu_prime':mu2,
            'nominal_sample':bool(nominal),'bounded_sample':cert,
            'S12_magnitude_le_error':None if eps is None else B<=eps[2]}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('s2p', type=Path);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--source', required=True, choices=['vendor','board','synthetic','passive-fixture'])
    ap.add_argument('--plane',required=True);ap.add_argument('--bias',required=True)
    ap.add_argument('--band-ghz',type=float,nargs=2,metavar=('LOW','HIGH'),required=True)
    ap.add_argument('--max-gap-ghz',type=float,default=None,help='Optional maximum permitted spacing between acquired samples spanning the requested band')
    ap.add_argument('--error', type=float,nargs=4,metavar=('S11','S21','S12','S22'),help='Absolute complex-error disk radii, linear amplitude units, upper bounds over the entire span')
    args=ap.parse_args(argv)
    lo,hi=args.band_ghz
    if not (math.isfinite(lo) and math.isfinite(hi) and 0<=lo<hi): ap.error('Invalid band')
    if args.max_gap_ghz is not None and (not math.isfinite(args.max_gap_ghz) or args.max_gap_ghz<=0): ap.error('Invalid maximum gap')
    if args.error is not None and any(not math.isfinite(x) or x<0 for x in args.error): ap.error('Invalid error bounds')
    points=read_s2p(args.s2p); rows=[row(f,s,args.error) for f,s in points]
    inband=[r for r in rows if lo<=r['f_GHz']<=hi]
    fmin=points[0][0];fmax=points[-1][0]
    # Include both ends of every interval intersecting the requested band (not just interior points).
    pairs=[(p[0],s[0]) for p,s in zip(points,points[1:]) if p[0]<hi and s[0]>lo]
    grid=max((b-a for a,b in pairs),default=None)
    span_ok=lo>=fmin and hi<=fmax and bool(inband)
    sampled_lo=min((a for a,b in pairs),default=lo); sampled_hi=max((b for a,b in pairs),default=hi)
    screen=[r for r in rows if sampled_lo<=r['f_GHz']<=sampled_hi]
    gap_ok=args.max_gap_ghz is not None and grid is not None and grid<=args.max_gap_ghz+1e-12
    def weakest(key,largest=False):
        rr=[r for r in screen if r[key] is not None]
        if not rr:return None
        v=(max if largest else min)(rr,key=lambda r:r[key])
        return {'value':v[key],'f_GHz':v['f_GHz']}
    meta={'source':args.source,'plane':args.plane,'bias_and_temperature':args.bias,
          'input_sha256':hashlib.sha256(args.s2p.read_bytes()).hexdigest(),'input_filename':args.s2p.name,
          'requested_GHz':[lo,hi],'available_GHz':[fmin,fmax],'span_covers_request':span_ok,
          'samples_total':len(points),'samples_inside_request':len(inband),'evaluated_bracketing_samples':len(screen),
          'max_spacing_GHz':grid,'max_allowed_spacing_GHz':args.max_gap_ghz,'complex_error_disks':args.error,
          'nominal_sample_failures':sum(not r['nominal_sample'] for r in screen),
          'S12_le_error_count':sum(r['S12_magnitude_le_error'] is True for r in screen),
          'bounded_not_proven':None if args.error is None else sum(not r['bounded_sample'] for r in screen),
          'K_min':weakest('K'),'abs_delta_max':weakest('abs_delta',True),'mu_min':weakest('mu'),'mu_prime_min':weakest('mu_prime'),
          'screen_only':'Not a hardware release, nor proof between points, at other biases, or against internal and out-of-band modes.'}
    meta['grid_and_bounds_screen']=('BOUNDED_SAMPLES_ONLY' if span_ok and gap_ok and args.error is not None and all(r['bounded_sample'] for r in screen) else 'INCOMPLETE_OR_NOT_PROVEN')
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/'metrics.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader();w.writerows(rows)
    j=json.dumps(meta,indent=2,ensure_ascii=False,allow_nan=False)
    (args.out/'summary.json').write_text(j+'\n',encoding='utf-8')
    print(j);return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (ValueError,OSError,OverflowError) as e: sys.exit(f'Invalid input: {e}')
