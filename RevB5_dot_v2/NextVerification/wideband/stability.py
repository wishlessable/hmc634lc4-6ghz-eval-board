#!/usr/bin/env python3
"""按偏置文件分别筛查二端口 S 参数频点。"""
import argparse, csv, hashlib, json, math, sys
from pathlib import Path

from touchstone import parse_s2p, read_s2p

FIXTURE_MODEL = (Path(__file__).resolve().parents[3] / 'MainBoard_MATLAB'
                 / 'MainBoard_W18_SinglePort_ToU1.s2p')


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
    ap.add_argument('s2p', type=Path, nargs='+');ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--source', required=True, choices=['vendor','board','synthetic','passive-fixture'])
    ap.add_argument('--plane',required=True);ap.add_argument('--bias', action='append', required=True, help='按文件顺序填写每份文件的偏置与温度')
    ap.add_argument('--band-ghz',type=float,nargs=2,metavar=('LOW','HIGH'),required=True)
    ap.add_argument('--max-gap-ghz',type=float,default=None,help='Optional maximum permitted spacing between acquired samples spanning the requested band')
    ap.add_argument('--error', type=float,nargs=4,metavar=('S11','S21','S12','S22'),help='Absolute complex-error disk radii, linear amplitude units, upper bounds over the entire span')
    args=ap.parse_args(argv)
    lo,hi=args.band_ghz
    if not (math.isfinite(lo) and math.isfinite(hi) and 0<=lo<hi): ap.error('Invalid band')
    if args.max_gap_ghz is not None and (not math.isfinite(args.max_gap_ghz) or args.max_gap_ghz<=0): ap.error('Invalid maximum gap')
    if args.error is not None and any(not math.isfinite(x) or x<0 for x in args.error): ap.error('Invalid error bounds')
    if len(args.s2p) != len(args.bias):
        ap.error('每份 S2P 对应一个 --bias，按传入顺序配对')
    fixture_span = None
    if FIXTURE_MODEL.is_file():
        fixture_data = read_s2p(FIXTURE_MODEL)
        fixture_span = [fixture_data[0][0], fixture_data[-1][0]]

    # 校验完全部输入后再写结果，避免输入文件损坏导致半批结果被当作完整批次。
    reports = []
    for index, (path, bias) in enumerate(zip(args.s2p, args.bias), 1):
        destination = args.out if len(args.s2p) == 1 else args.out / f'{index:02d}_{path.stem}'
        try:
            rows, meta = analyze(path, bias, args, fixture_span)
        except (ValueError, OSError, OverflowError) as exc:
            raise ValueError(f'{path}: {exc}') from exc
        reports.append((destination, rows, meta))
    for destination, rows, meta in reports:
        write_result(destination, rows, meta)
    return 0


def analyze(path, bias, args, fixture_span):
    lo, hi = args.band_ghz
    raw = path.read_bytes()
    points, format_info = parse_s2p(raw)
    rows = [row(f, s, args.error) for f, s in points]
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
    meta={'source':args.source,'plane':args.plane,'bias_and_temperature':bias,
          'input_sha256':hashlib.sha256(raw).hexdigest(),'input_filename':path.name, **format_info,
          'requested_GHz':[lo,hi],'available_GHz':[fmin,fmax],'span_covers_request':span_ok,
          'samples_total':len(points),'samples_inside_request':len(inband),'evaluated_bracketing_samples':len(screen),
          'max_spacing_GHz':grid,'max_allowed_spacing_GHz':args.max_gap_ghz,'complex_error_disks':args.error,
          'nominal_sample_failures':sum(not r['nominal_sample'] for r in screen),
          'S12_le_error_count':sum(r['S12_magnitude_le_error'] is True for r in screen),
          'bounded_not_proven':None if args.error is None else sum(not r['bounded_sample'] for r in screen),
          'K_min':weakest('K'),'abs_delta_max':weakest('abs_delta',True),'mu_min':weakest('mu'),'mu_prime_min':weakest('mu_prime'),
          'screen_only':'Not a hardware release, nor proof between points, at other biases, or against internal and out-of-band modes.'}
    meta['grid_and_bounds_screen']=('BOUNDED_SAMPLES_ONLY' if span_ok and gap_ok and args.error is not None and all(r['bounded_sample'] for r in screen) else 'INCOMPLETE_OR_NOT_PROVEN')
    failures = [r['f_GHz'] for r in screen if not r['nominal_sample']]
    meta['fixture_model_available_GHz'] = fixture_span
    meta['nominal_failure_frequencies_GHz'] = failures
    meta['nominal_failures_outside_fixture_model_GHz'] = (
        [f for f in failures if not fixture_span[0] <= f <= fixture_span[1]]
        if fixture_span is not None else None
    )
    # 器件文件可能比请求频段宽。单列整份文件中任一 μ 判据未满足的可计算样点。
    mu_failures = [
        r['f_GHz'] for r in rows
        if any(r[key] is not None and r[key] <= 1 for key in ('mu', 'mu_prime'))
    ]
    meta['mu_or_mu_prime_le_one_all_samples_GHz'] = mu_failures
    meta['mu_or_mu_prime_le_one_outside_fixture_GHz'] = (
        [f for f in mu_failures if not fixture_span[0] <= f <= fixture_span[1]]
        if fixture_span is not None else None
    )
    return rows, meta


def write_result(destination, rows, meta):
    destination.mkdir(parents=True,exist_ok=True)
    with (destination/'metrics.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader();w.writerows(rows)
    j=json.dumps(meta,indent=2,ensure_ascii=False,allow_nan=False)
    (destination/'summary.json').write_text(j+'\n',encoding='utf-8')
    print(j)

if __name__=='__main__':
    try: sys.exit(main())
    except (ValueError,OSError,OverflowError) as e: sys.exit(f'Invalid input: {e}')
