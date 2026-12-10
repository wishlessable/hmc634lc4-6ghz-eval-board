#!/usr/bin/env python3
"""Check complete distinct-case inventories, separate diagnostics, and make machine-readable summaries."""
import argparse,csv,gzip,json
from pathlib import Path
from qualification import jobs
FAMILIES=('core','normal','warm','cold','asym','warm_tight','cold_tight','asym_tight','ripple_lowtrip','grayzone','bounded_grayzone','forced_bus')
def audit(out):
    out=Path(out);report=[];bad=[]
    for s in FAMILIES:
        p=out/(s+'.csv')
        if not p.exists():bad.append('missing '+s);continue
        with p.open(encoding='utf-8-sig',newline='') as f:r=list(csv.DictReader(f))
        got=[row['case'] for row in r]; expected=[c['id'] for c in jobs(s)]
        if len(got)!=len(expected) or set(got)!=set(expected):bad.append(s+': incomplete or duplicate')
        err=[x['case'] for x in r if x.get('error')];fails=[x['case'] for x in r if x['passed']!='True']
        if err:bad.append(s+': errors in '+str(err))
        diag=s in ('grayzone','bounded_grayzone')
        if fails and not diag:bad.append(s+': fails in '+str(fails))
        report.append(dict(family=s,expected=len(expected),actual=len(r),pass_count=len(r)-len(fails),fail_count=len(fails),solver_errors=len(err),class_='EXTRA_SPEC_DIAGNOSTIC' if diag else 'MANDATORY_OR_EXTRA_REGRESSION',failed_cases=fails))
    for s,n in [('historical_b4',33),('historical_b3',21)]:
        fn=out/(s+'.csv')
        if not fn.exists():bad.append('missing '+s);continue
        with fn.open(encoding='utf-8-sig',newline='') as f:r=list(csv.reader(f))[1:]
        fail=sum(row[-1]!='PASS' for row in r)
        if len(r)!=n or fail:bad.append(s+': count/failure')
        report.append(dict(family=s,expected=n,actual=len(r),pass_count=len(r)-fail,fail_count=fail,class_='MANDATORY'))
    if (out/'fault_settle.csv').exists():
        r=list(csv.DictReader((out/'fault_settle.csv').open(encoding='utf-8-sig')))
        fault_fail=[x for x in r if x['TP3_strict_steady']!='PASS' or x['load_ohm']=='27' and x['TP1_rounds_to_0p000_at_1s'] not in ('True','N/A')]
        if len(r)!=30 or fault_fail:bad.append('fault_settle count/failure')
        report.append(dict(family='fault_settle',expected=30,actual=len(r),pass_count=len(r)-len(fault_fail),fail_count=len(fault_fail),class_='27OHM_AND_100K_DIAGNOSTIC'))
    else:bad.append('missing fault_settle')
    for c in jobs('core'):
        if not (out/'raw'/(c['id']+'.csv.gz')).is_file():bad.append('missing raw '+c['id'])
    # DC worker records additional all-parts checks, not counted twice in transient totals.
    default_dc=out/'dc'/'checks.csv'
    if not default_dc.exists():default_dc=Path(__file__).parent/'dc'/'results'/'checks.csv'
    if not default_dc.is_file():bad.append('DC file missing')
    (out/'transient_audit.json').write_text(json.dumps(dict(results=report,hard_discrepancies=bad),indent=2),encoding='utf8')
    print('Hard discrepancies:',bad);return int(bool(bad))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('out',type=Path);a=p.parse_args();raise SystemExit(audit(a.out))
