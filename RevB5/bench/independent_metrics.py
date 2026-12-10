"""Read-only SPICE waveform verifier. SI units; evidence is model-only, not board measurement."""
import argparse
import bisect
import csv
import gzip
import json
import math
import sys
from pathlib import Path

def read(path, tcol="time_s", ycol="tp1_V"):
    op = gzip.open if str(path).lower().endswith(".gz") else open
    t, y = [], []
    with op(path, "rt", newline="", encoding="utf-8-sig") as f:
        rr=csv.DictReader(f)
        if not rr.fieldnames or tcol not in rr.fieldnames or ycol not in rr.fieldnames:
            raise ValueError(f"Columns missing: need {tcol}, {ycol}; got {rr.fieldnames}")
        for r in rr:
            t.append(float(r[tcol])); y.append(float(r[ycol]))
    return t, y

def valid(t,y):
    if len(t)!=len(y) or len(t)<3 or not all(math.isfinite(x) for z in (t,y) for x in z):
        raise ValueError("Unusable waveform")
    if any(b<=a for a,b in zip(t,t[1:])): raise ValueError("Non-increasing time")
def interp(t,y,x):
    if not t[0]<=x<=t[-1]: raise ValueError("Missing coverage: " + str(x))
    i=bisect.bisect_left(t,x)
    if i==0 or t[i]==x: return y[i]
    return y[i-1]+(y[i]-y[i-1])*((x-t[i-1])/(t[i]-t[i-1]))
def clip(t,y,start,end):
    """Insert exact linearly interpolated window boundaries; preserve all inner knots."""
    if not start<end: raise ValueError("Invalid evidence interval")
    left,right=bisect.bisect_right(t,start),bisect.bisect_left(t,end)
    return [start,*t[left:right],end],[interp(t,y,start),*y[left:right],interp(t,y,end)]
def rising(t,y):
    """Largest recovery relative to any earlier minimum, in chronological order."""
    ymin, it, best, pair = y[0], t[0], 0., (t[0],t[0])
    for x,v in zip(t,y):
        if v<ymin: ymin,it=v,x
        if v-ymin>best: best,pair=v-ymin,(it,x)
    return best,pair
def evaluate(t,y,mode,event,end,max_gap,minhold=1e-3):
    valid(t,y)
    if mode not in {"open","brownout","startup"} or not all(math.isfinite(z) for z in (event,end,max_gap,minhold)) or max_gap<=0 or minhold<0:
        raise ValueError("Invalid mode/timing")
    st,sy=clip(t,y,event,end)
    # A clipped window alone could hide a long unobserved span across either boundary.
    relevant=[b-a for a,b in zip(t,t[1:]) if b>event and a<end]
    if max(relevant)>max_gap*(1+1e-9): raise ValueError("Source evidence has an excessive time gap")
    if end-event < minhold*(1-1e-12):
        raise ValueError("Evidence hold interval too short")
    out={"mode":mode, "event_s":event, "end_s":end, "max_solver_gap_s":max(relevant),
         "v_at_event_V":sy[0], "absolute_peak_in_window_V":max(sy), "final_V":sy[-1],
         "scope":"model samples; piecewise-linear interpolant only; not hardware acceptance"}
    if mode=="open":
        if sy[0]<4.6: raise ValueError("TP1 not high at real disconnection; a pre-inhibited board cannot demonstrate run-to-off")
        deadline=event+.001
        if end<deadline+minhold-1e-15: raise ValueError("Need post-deadline observation: rise could be truncated")
        idx=[i for i in range(1,len(st)) if sy[i]<.5 and sy[i-1]>=.5]
        ups=sum(1 for i in range(1,len(st)) if sy[i]>=.5 and sy[i-1]<.5)
        def cross(i):
            return st[i-1]+(st[i]-st[i-1])*(sy[i-1]-.5)/(sy[i-1]-sy[i])
        out.update(first_falling_delay_s=None if not idx else cross(idx[0])-event,
                   last_falling_delay_s=None if not idx else cross(idx[-1])-event,
                   rebound_crossings=ups, value_at_1ms_V=interp(t,y,deadline))
        # At exactly 1 ms a point equal to 0.500 V is not strictly below.
        tail_y=clip(t,y,deadline,end)[1]
        out["pass"]=bool(idx and not ups and max(tail_y)<.5)
    elif mode=="brownout":
        step,pair=rising(st,sy)
        out.update(rebound_V=step,rebound_from_s=pair[0],rebound_to_s=pair[1],**{"pass":step<.05-1e-12})
    else:
        out["pass"]=max(sy)<.05-1e-12
    return out
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=["open","brownout","startup"])
    ap.add_argument("trace",type=Path)
    ap.add_argument("--event-s",required=True,type=float,help="actual disconnect / start of recovery ramp / beginning of cold-start simulation")
    ap.add_argument("--end-s",required=True,type=float,help="fixed intended evidence window, NOT merely last available sample")
    ap.add_argument("--max-gap-s",required=True,type=float,help="explicit resolution bound justified by solver convergence")
    ap.add_argument("--minhold-s",type=float,default=1e-3)
    ap.add_argument("--tcol",default="time_s");ap.add_argument("--ycol",default="tp1_V")
    a=ap.parse_args()
    try:
        o=evaluate(*read(a.trace,a.tcol,a.ycol),a.mode,a.event_s,a.end_s,a.max_gap_s,a.minhold_s)
        print(json.dumps(o,ensure_ascii=False,indent=2));return 0 if o["pass"] else 1
    except (OSError,ValueError,KeyError) as e:
        print("INVALID_EVIDENCE: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
