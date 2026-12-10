"""5–8 GHz fixture comparison and model-only 50-ohm S2P correction; Python 3.9+."""
import argparse
import cmath
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIX = "MainBoard_MATLAB/MainBoard_W18_SinglePort_ToU1.s2p"
THRU = "THRU_SingleEnd_W18/MATLAB/THRU_SingleEnd_W18.s2p"
RF = "RevB5_dot_v2/Verification/RF/"
EXPECTED = {
    FIX: "a4362578ece989dd78f6b5957729133a3eb136bb7553116883ca8a000cd0ebf5",
    THRU: "35e98e1e6725aa95f427627d0109de6a736087d22002c6cd7403d8fd0de85509",
    RF+"replay_thru_6GHz_81.csv": "f332b0d8334272497ff161d7dda2c29549db4ff14a094f74c6294b76b4287149",
    RF+"MainBoard_u1_taper_profile.csv": "14bbe04f5a0f37e5da825a3e1059971509c63619efc023cae45d629207253302",
}

def read_s2p(path):
    """Strict Touchstone v1 two-port, one complete row per point, real 50 ohms, no noise."""
    header = None
    result = {}
    for ln, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.partition("!")[0].strip()
        if not line:
            continue
        words = line.lower().split()
        if words[0] == "#":
            if header or len(words) != 6:
                raise ValueError(f"{path}:{ln}: expected one explicit v1 option line")
            _, unit, par, rep, rr, z = words
            if (unit not in ("hz","khz","mhz","ghz") or par != "s" or
                    rep not in ("ri","db","ma") or rr != "r" or float(z) != 50.):
                raise ValueError(f"{path}:{ln}: only explicit real 50-ohm S data supported")
            header = ({"hz":1,"khz":1e3,"mhz":1e6,"ghz":1e9}[unit], rep)
            continue
        if not header or len(words) != 9:
            raise ValueError(f"{path}:{ln}: use v1, one frequency and 4 complex S pairs per line")
        row = list(map(float, words))
        if not all(map(math.isfinite,row)):
            raise ValueError(f"{path}:{ln}: non-finite input")
        f = row[0]*header[0]
        freq = round(f)
        if abs(freq-f)>1e-3 or freq <= 0 or (result and freq <= next(reversed(result))):
            raise ValueError(f"{path}:{ln}: require ascending, unique integer-Hz frequencies")
        def cv(a,b):
            if header[1] == "ri":
                return complex(a,b)
            if header[1] == "ma" and a < 0:
                raise ValueError("negative linear magnitude")
            return cmath.rect(10.**(a/20.) if header[1]=="db" else a, math.radians(b))
        result[freq] = tuple(cv(row[i],row[i+1]) for i in (1,3,5,7))
    if not result:
        raise ValueError(f"{path}: no frequency records")
    return result

def mul(x,y):
    a,b,c,d=x; e,f,g,h=y
    return a*e+b*g,a*f+b*h,c*e+d*g,c*f+d*h

def inv(x):
    a,b,c,d=x; det=a*d-b*c
    if abs(det) < 1e-12*max(1.,abs(a*d)+abs(b*c)):
        raise ValueError("singular or poorly conditioned fixture")
    return d/det,-b/det,-c/det,a/det

def chain(s):
    # [a1,b1] = T [b2,a2]; tuple order follows Touchstone v1.
    p,t,u,q=s
    if abs(t) < 1e-10: raise ValueError("near-zero S21; correction not supported")
    return 1/t,-q/t,p/t,u-p*q/t

def scat(x):
    a,b,c,d=x
    if abs(a)<1e-12: raise ValueError("singular conversion to S")
    return c/a,1/a,d-c*b/a,-b/a

def flip(s): return s[3],s[2],s[1],s[0]

def correct(meas,left,right_inward):
    # Both input fixture files point from coax into board. Right side must be flipped.
    return scat(mul(mul(inv(chain(left)),chain(meas)),inv(chain(flip(right_inward)))))

def pair(left,right_inward):
    return scat(mul(chain(left),chain(flip(right_inward))))

def db(z): return 20*math.log10(abs(z))

def checked(repo):
    for name,sha in EXPECTED.items():
        if hashlib.sha256((repo/name).read_bytes()).hexdigest()!=sha:
            raise ValueError(f"{name}: not the verified a7ea33c input; requalify before use")
    return read_s2p(repo/FIX), read_s2p(repo/THRU)

def audit(repo):
    feed,coupon=checked(repo)
    if list(feed)!=list(coupon) or min(feed)!=5_000_000_000 or max(feed)!=8_000_000_000:
        raise ValueError("model frequency grids do not match 5–8 GHz")
    at=6_000_000_000
    ratios={f:pair(feed[f],feed[f])[1]/coupon[f][1] for f in feed}
    angle=lambda z: math.degrees(cmath.phase(z))
    taper=list(csv.DictReader((repo/(RF+"MainBoard_u1_taper_profile.csv")).read_text().splitlines()))
    a,b=float(taper[0]["x0_mm"]),float(taper[-1]["x1_mm"])
    rows=list(csv.DictReader((repo/(RF+"replay_thru_6GHz_81.csv")).read_text().splitlines()))
    unique={(r["J1_contact_mm"],r["J1_reactance"],r["J2_contact_mm"],r["J2_reactance"]) for r in rows}
    if len(rows)!=len(unique) or len(unique)!=81: raise ValueError("invalid corner set")
    worst=max(rows,key=lambda r:float(r["S11_dB"]))
    fwd=pair(feed[at],feed[at])[1]
    delta=42-2*b # Board outline (42 mm) is independent of the ~42.05 mm plot stroke box.
    return {"data_kind":"Archived nominal, passive quasi-TEM models; not VNA data",
            "main_edge_to_pad_mm":b, "side_taper_length_mm":round(b-a,6),
            "THRU_outline_length_mm":42.0,"geometric_delta_mm":round(delta,6),
            "points":len(feed),"single_feed_S21_6GHz_dB":db(feed[at][1]),
            "ideal_DUT_with_feeds_S21_6GHz_dB":db(fwd),
            "ideal_DUT_with_feeds_S21_6GHz_deg":angle(fwd),
            "THRU_S21_6GHz_dB":db(coupon[at][1]),"THRU_S21_6GHz_deg":angle(coupon[at][1]),
            "scalar_divide_residual_6GHz_deg":angle(ratios[at]),
            "scalar_divide_residual_6GHz_dB":db(ratios[at]),
            "scalar_divide_residual_5to8GHz_deg_range":[min(map(angle,ratios.values())),max(map(angle,ratios.values()))],
            "scalar_divide_residual_5to8GHz_dB_range":[min(map(db,ratios.values())),max(map(db,ratios.values()))],
            "scalar_divide_excess_phase_slope_ps_at_6GHz":cmath.phase(ratios[at+10_000_000]/ratios[at-10_000_000])/(2*math.pi*20_000_000)*1e12,
            "THRU_6GHz_S11_below_minus20_count":sum(float(r["S11_dB"]) < -20 for r in rows),
            "THRU_connector_combinations":len(rows),"THRU_6GHz_worst_case":worst}

def correct_file(repo,measured,out):
    fix,_=checked(repo)
    m=read_s2p(measured)
    if not set(m).issubset(fix):
        raise ValueError("model only supports exact points on 5–8 GHz, 10 MHz grid; no interpolation/extrapolation")
    result={f:correct(s,fix[f],fix[f]) for f,s in m.items()}
    lines=["! MODEL_ESTIMATE, NOT A MEASURED U1-PAD CALIBRATION",
           "! 50-ohm U1 RF pad edges (not package interiors); mirrored nominal a7ea33c fixtures",
           "! Source connector-plane SHA256: "+hashlib.sha256(Path(measured).read_bytes()).hexdigest(),
           "! Fixture model SHA256: "+EXPECTED[FIX],"# GHz S RI R 50"]
    for f,s in result.items():
        v=[f"{f/1e9:.12g}"]+[f"{n:.16g}" for z in s for n in (z.real,z.imag)]
        lines.append(" ".join(v))
    with Path(out).open("x", encoding="utf-8") as h:
        h.write("\n".join(lines)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,default=ROOT)
    p.add_argument("--measured",type=Path,help="connector-plane small-signal v1 .s2p")
    p.add_argument("--out",type=Path,help="new model-estimated pad-plane v1 .s2p")
    args=p.parse_args()
    if bool(args.measured)!=bool(args.out): p.error("--measured and --out must be supplied together")
    try:
        if args.measured: correct_file(args.repo,args.measured,args.out)
        else: print(json.dumps(audit(args.repo),ensure_ascii=False,indent=2))
    except (ValueError,OSError,OverflowError) as e: p.exit(2,f"error: {e}\n")
