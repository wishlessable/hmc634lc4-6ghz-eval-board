#!/usr/bin/env python3
"""Recover measured IC rail and model readiness from the recorded J3-injected waveforms."""
import csv,gzip,sys
from pathlib import Path
def run(out):
    out=Path(out);a=list(csv.DictReader((out/'core.csv').open(encoding='utf8')));tot=[]
    for r in a:
        if r['kind']!='dip':continue
        k=float(r['t0_s']);j=float(r['t_recovery_start_s'])
        with gzip.open(out/'raw'/(r['case']+'.csv.gz'),'rt') as f:w=[t for t in csv.DictReader(f) if k<=float(t['time'])<=j]
        if not w:raise ValueError('missing dip-window points')
        v=[float(x['v(vdd_bus)']) for x in w];q=[float(x['U7_ready']) for x in w]
        tot.append(dict(case=r['case'],source_dip_command_V=r['dip_V'],dwell_us=r['dwell_us'],nominal_or_sensitivity_VPOR_V=r['Vpor_V'],observed_VDD_BUS_min_V=min(v),U7_min_ready_in_dip=min(q),U7_HiZ_mode_reached=min(q)<.01,observed_rebound_V=r['rebound_V']))
    with (out/'protected_source_rail.csv').open('w',newline='') as fh:
        wr=csv.DictWriter(fh,fieldnames=tot[0]);wr.writeheader();wr.writerows(tot)
    if len(tot)!=15:raise ValueError('wrong count')
if __name__=='__main__':run(sys.argv[1])
