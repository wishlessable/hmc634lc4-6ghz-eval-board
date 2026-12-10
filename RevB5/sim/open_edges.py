#!/usr/bin/env python3
"""Recover first below-0.5 crossing and subsequent re-crossings without erasing small rebounds."""
import gzip,csv,sys
from pathlib import Path
def run(d):
 d=Path(d);rows=list(csv.DictReader((d/'core.csv').open(encoding='utf8')));ans=[]
 for row in rows:
  if row['kind']!='open':continue
  with gzip.open(d/'raw'/(row['case']+'.csv.gz'),'rt') as fh: a=[(float(r['time']),float(r['v(tp1)'])) for r in csv.DictReader(fh) if float(r['time'])>=float(row['t0_s'])]
  i=next(i for i,(t,v) in enumerate(a) if v<.5);lo=a[i][1];bump=0
  for _,v in a[i:]:lo=min(lo,v);bump=max(bump,v-lo)
  recross=sum(v>=.5 and a[k-1][1]<.5 for k,(t,v) in enumerate(a) if k>i)
  ans.append(dict(case=row['case'],first_sub0p5_ms=(a[i][0]-float(row['t0_s']))*1e3,recrosses_0p5=recross,full_postfault_max_rise_mV=float(row['rebound_V'])*1e3,after_first_sub0p5_max_rise_mV=bump*1000,verdict='PASS' if not recross and a[i][0]-float(row['t0_s'])<=.001 else 'FAIL'))
 with (d/'open_first_crossing.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=ans[0]);w.writeheader();w.writerows(ans)
 return int(len(ans)!=9 or any(x['verdict']!='PASS' for x in ans))
if __name__=='__main__':sys.exit(run(sys.argv[1]))
