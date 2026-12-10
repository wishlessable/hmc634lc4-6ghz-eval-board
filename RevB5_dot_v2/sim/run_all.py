#!/usr/bin/env python3
"""Recreate the evidence from any cwd; every gate has its own exit code. No third-party Python packages."""
import argparse,subprocess,sys,json,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,default=HERE/'evidence-rebuilt');ap.add_argument('--workers',type=int,default=3);args=ap.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    stages=[(suite,['qualification.py',suite,'--workers',str(args.workers),'--out',str(out)]) for suite in ('core','normal','warm','cold','asym','warm_tight','cold_tight','asym_tight','ripple_lowtrip','grayzone','bounded_grayzone','forced_bus')]
    stages += [('B4_33',['history.py','b4',str(out)]),('B3_21',['history.py','b3',str(out)]),('fault_1s',['fault_settle.py',str(out)]),('dc',['dc/verify_dc.py','--out',str(out/'dc')]),('dc_analytic',['dc/power_envelope.py','--out',str(out/'dc')]),('actual_rail',['rail_min.py',str(out)]),('open_no_recross',['open_edges.py',str(out)]),('transient_inventory',['audit_evidence.py',str(out)])]
    status={}
    for name,cmd in stages:
        # Preserve all other results when a design counterexample occurs; never mask a mandatory failure.
        t=time.monotonic();p=subprocess.run([sys.executable,'-B',str(HERE/cmd[0]),*cmd[1:]],check=False)
        status[name]={'code':p.returncode,'seconds':round(time.monotonic()-t,2),'classification':('OUTSIDE_SPEC_DIAGNOSTIC' if name in ('grayzone','bounded_grayzone') else 'RELEASE_GATE')}
        (out/'run_status.json').write_text(json.dumps(status,indent=2),encoding='utf8')
    return 1 if any(s['code']!=0 and s['classification']=='RELEASE_GATE' for s in status.values()) else 0
if __name__=='__main__':raise SystemExit(main())
