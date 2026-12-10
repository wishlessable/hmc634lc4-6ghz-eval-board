"""Independently verify all mandatory raw core waveforms; report any missing, don't skip."""
from pathlib import Path
import argparse,csv,sys,hashlib
from independent_metrics import evaluate,read,clip

def cases():
    for low in ("0","1","2.35"):
        for dt in (20,100,200,1000):
            yield f"dip_{low}V_{dt}us","brownout",.008+.00002+dt*1e-6,.013,.36e-6
        yield f"dip_hiPOR_{low}V_20us","brownout",.00804,.013,.36e-6
    for vp in ("1.9","2.7"):
        for q in ("0.88","1"):
            yield f"race_{vp}_{q}","startup",.003,.0045,.11e-6
    for q in ("0.88","1"):
        yield f"race_phase140_{q}","startup",.003,.0045,.11e-6
    for temp in (0,25,70):
        for q in ("0.88","1","2.5"):
            yield f"open_{temp}C_{q}","open",.080,.086,3.1e-6
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("raw",type=Path);a=ap.parse_args()
    ff=["case","mode","status","raw_sha256","event_s","end_s","absolute_peak_V","TP1_at_deadline_V","first_cross_ms","stable_cross_ms","rebound_count","rebound_V","reason"]
    wr=csv.DictWriter(sys.stdout,ff);wr.writeheader();ok=True
    for name,mode,a0,end,gap in cases():
        r=dict(case=name,mode=mode,event_s=a0,end_s=end)
        try:
            raw=a.raw/(name+".csv.gz");r["raw_sha256"]=hashlib.sha256(raw.read_bytes()).hexdigest()
            t,y=read(raw,"time","v(tp1)")
            o=evaluate(t,y,mode,a0,end,gap)
            r.update(status="PASS" if o["pass"] else "FAIL",absolute_peak_V=o["absolute_peak_in_window_V"],TP1_at_deadline_V=o.get("value_at_1ms_V"),rebound_count=o.get("rebound_crossings"),rebound_V=o.get("rebound_V"))
            if mode=='open':
                for key,src in [('first_cross_ms','first_falling_delay_s'),('stable_cross_ms','last_falling_delay_s')]:
                    r[key]=None if o[src] is None else 1000*o[src]
            if mode=='brownout':
                # Also check stricter cumulative reference including the entire voltage dip.
                # If a trough occurs before recovery (and isn't repeated later), this detects it.
                t0=.008
                pre_y=clip(t,y,t0,a0)[1]; st,sy=clip(t,y,a0,end); bottom=min(pre_y); b=0.
                for val in sy:
                    bottom=min(bottom,val);b=max(b,val-bottom)
                r['rebound_V']=b
                if b>=.05-1e-12:r['status']='FAIL'
        except (ValueError,OSError) as err:
            r.update(status="INVALID_EVIDENCE",reason=str(err))
        ok &= r["status"]=="PASS";wr.writerow(r)
    return 0 if ok else 1
if __name__=="__main__":sys.exit(main())
