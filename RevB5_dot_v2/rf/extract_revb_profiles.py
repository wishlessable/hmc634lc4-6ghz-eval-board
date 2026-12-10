import argparse, csv, hashlib, json
from pathlib import Path
import pcbnew as k


def contours(poly, axis_y):
    res = []
    for i in range(poly.OutlineCount()):
        for loop in [poly.COutline(i), *(poly.CHole(i, j) for j in range(poly.HoleCount(i)))]:
            verts = [(k.ToMM(loop.CPoint(j).x), k.ToMM(loop.CPoint(j).y) - axis_y) for j in range(loop.PointCount())]
            res.extend(zip(verts, verts[1:] + verts[:1]))
    return res

def near_edges(edges, x):
    hits = [ya + (x - xa) * (yb - ya) / (xb - xa) for (xa, ya), (xb, yb) in edges if min(xa, xb) <= x < max(xa, xb)]
    return min(v for v in hits if v > 0), -max(v for v in hits if v < 0)

def extract_board(pcb_path, is_thru=False):
    board = k.LoadBoard(str(pcb_path))
    j1 = board.FindFootprintByReference("J1")
    j2 = board.FindFootprintByReference("J2")
    x0 = k.ToMM(j1.GetPosition().x)
    x1 = k.ToMM(j2.GetPosition().x)
    axis_y = k.ToMM(j1.GetPosition().y)
    net_in  = j1.FindPadByNumber("1").GetNetname()
    net_out = j2.FindPadByNumber("1").GetNetname()

    sig_in, sig_out, ground, inner = (k.SHAPE_POLY_SET() for _ in range(4))
    for z in board.Zones():
        if z.GetNetname() == "GND" and z.GetLayer() in (k.F_Cu, k.In1_Cu):
            (ground if z.GetLayer() == k.F_Cu else inner).BooleanAdd(z.GetFilledPolysList(z.GetLayer()))
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if not pad.IsOnLayer(k.F_Cu): continue
            nn = pad.GetNetname()
            if nn == "GND": ground.BooleanAdd(pad.GetEffectivePolygon(k.F_Cu))
            elif nn == net_in: sig_in.BooleanAdd(pad.GetEffectivePolygon(k.F_Cu))
            if not is_thru and nn == net_out: sig_out.BooleanAdd(pad.GetEffectivePolygon(k.F_Cu))
    if is_thru:
        sig_out = sig_in
    for item in [*board.GetTracks(), *board.GetDrawings()]:
        if isinstance(item, k.PCB_VIA):
            if item.GetNetname() != "GND": continue
        elif item.GetLayer() != k.F_Cu or not isinstance(item, (k.PCB_TRACK, k.PCB_SHAPE)):
            continue
        nn = item.GetNetname()
        if nn not in ("GND", net_in, net_out): continue
        poly = k.SHAPE_POLY_SET()
        item.TransformShapeToPolygon(poly, k.F_Cu, 0, 100, k.ERROR_INSIDE)
        if nn == "GND": ground.BooleanAdd(poly)
        elif nn == net_in: sig_in.BooleanAdd(poly)
        if not is_thru and nn == net_out: sig_out.BooleanAdd(poly)

    e_in = contours(sig_in, axis_y)
    e_out = contours(sig_out, axis_y)
    e_gnd = contours(ground, axis_y)
    e_l2 = contours(inner, axis_y)

    def xsec(sig_edges, x_abs):
        st, sb = near_edges(sig_edges, x_abs)
        gt, gb = near_edges(e_gnd, x_abs)
        assert abs(st - sb) < 0.0015 and abs(gt - gb) < 0.025, (x_abs - x0, st, sb, gt, gb)
        backed = inner.Contains(k.VECTOR2I(k.FromMM(x_abs), k.FromMM(axis_y)))
        return st + sb, (gt + gb - st - sb) / 2, int(backed)

    def dump(a_rel, b_rel, out_csv):
        cuts = {round(a_rel, 6), round(b_rel, 6)}
        for (xa, ya), (xb, yb) in e_in + e_gnd + e_l2:
            if min(ya, yb) <= 1.48 and max(ya, yb) >= -1.48:
                for x in (xa, xb):
                    xr = round(x - x0, 6)
                    if a_rel < xr < b_rel:
                        cuts.add(xr)
        cuts_raw = sorted(cuts)
        cuts = [cuts_raw[0]]
        for c in cuts_raw[1:]:
            if c - cuts[-1] >= 1e-5:
                cuts.append(c)
        if abs(cuts[-1] - round(b_rel, 6)) > 1e-9:
            cuts[-1] = round(b_rel, 6)
        rows = []
        max_lr = 0.0
        for a, b in zip(cuts, cuts[1:]):
            xq, xr = a + (b - a) * 0.25, a + (b - a) * 0.75
            wq, gq, lq = xsec(e_in, x0 + xq)
            wr, gr, lr = xsec(e_in, x0 + xr)
            assert lq == lr
            mx = 0.5 * (a + b)
            wl, gl, pl = xsec(e_in, x0 + mx)
            wrev, grev, prev = xsec(e_out, x1 - mx)
            max_lr = max(max_lr, abs(wl - wrev), abs(gl - grev))
            assert max_lr < 0.015 and pl == prev, (mx, wl, wrev, gl, grev)
            vals = [a, b, 1.5*wq - 0.5*wr, 0.5*(3*wr - wq), 1.5*gq - 0.5*gr, 0.5*(3*gr - gq)]
            rows.append([*(round(v, 7) for v in vals), lq])
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        with out_csv.open("w", encoding="ascii", newline="") as f:
            w = csv.writer(f)
            w.writerow(["x0_mm", "x1_mm", "w0_mm", "w1_mm", "gap0_mm", "gap1_mm", "has_L2"])
            w.writerows(rows)
        print(f"  {out_csv.name:36s}: {len(rows):3d} intervals [{a_rel:.4f}..{b_rel:.4f}], max L/R diff={max_lr:.7f} mm")
        return rows

    return dump


PROFILES = (
    ("MainBoard_launch_profile.csv", 0.0, 6.480, False),
    ("MainBoard_maskstep_profile.csv", 6.480, 6.700, False),
    ("MainBoard_u1_taper_profile.csv", 17.8688, 18.6370, False),
    ("THRU_SingleEnd_W18_profile.csv", 0.0, 6.480, True),
    ("THRU_SingleEnd_W18_maskstep_profile.csv", 6.480, 6.700, True),
)
THRU_SHA = "b48eb232a25e89f44362de8b403523cf0f38a2e0928982a8228e25035133606d"

def at(row, x):
    t = (x-row[0])/(row[1]-row[0])
    return (row[2]+t*(row[3]-row[2]), row[4]+t*(row[5]-row[4]))

def exact_profile_delta(a, b):
    """Max over interval endpoints using both one-sided limits at breaks."""
    if abs(a[0][0]-b[0][0])>1e-9 or abs(a[-1][1]-b[-1][1])>1e-9:
        raise ValueError("Profile domains differ")
    i=j=0
    largest=0.0
    l2_mismatch=False
    while i<len(a) and j<len(b):
        r,s=a[i],b[j]
        low,high=max(r[0],s[0]),min(r[1],s[1])
        if high>low:
            l2_mismatch |= r[6]!=s[6]
            largest=max(largest,*(abs(v-w) for x in (low,high)
                                      for v,w in zip(at(r,x),at(s,x))))
        if r[1]<=s[1]: i+=1
        if s[1]<=r[1]: j+=1
    return largest,l2_mismatch

def grid_delta(a,b,xs):
    def get(rows,x):
        return next(at(r,x) for r in rows if r[0]-1e-9<=x<=r[1]+1e-9)
    return max(abs(v-w) for x in xs for v,w in zip(get(a,x),get(b,x)))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser()
    for name in ("board","baseline","thru","thru-zip","out"):
        p.add_argument("--"+name, type=Path, required=True)
    o=p.parse_args()
    out=o.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    m,t=extract_board(o.board),extract_board(o.thru,True)
    rs={}
    for name,start,end,thru in PROFILES:
        rs[name]=(t if thru else m)(start,end,out/name)
    mb=[name for name,_,_,thru in PROFILES if not thru]
    tb=[name for name,_,_,thru in PROFILES if thru]
    left=exact_profile_delta(rs[mb[0]],rs[tb[0]])
    step=exact_profile_delta(rs[mb[1]],rs[tb[1]])
    ga=grid_delta(rs[mb[0]],rs[tb[0]],(i*.01 for i in range(1,648)))
    gb=grid_delta(rs[mb[1]],rs[tb[1]],(6.48+i*.01 for i in range(1,22)))
    baseline_bytes_equal={}
    for n in mb:
        baseline_bytes_equal[n]=(o.baseline/"MainBoard_MATLAB"/n).read_bytes()==(out/n).read_bytes()
    for n in tb:
        baseline_bytes_equal[n]=(o.baseline/"THRU_SingleEnd_W18"/"MATLAB"/n).read_bytes()==(out/n).read_bytes()
    with (o.baseline/"MainBoard_MATLAB"/"mainboard_9cases_6GHz.csv").open(encoding="utf-8-sig",newline="") as f:
        published=[float(row["RevB_ToU1_S11_dB"]) for row in csv.DictReader(f)]
    evidence={"board_sha256":sha(o.board),"thru_pcb_sha256":sha(o.thru),
              "thru_zip_sha256":sha(o.thru_zip),"thru_zip_matches":sha(o.thru_zip)==THRU_SHA,
              "profile_bytes_equal_to_tagged_B4":baseline_bytes_equal,
              "main_vs_thru_bare_10um_grid_max_mm":ga,"main_vs_thru_step_10um_grid_max_mm":gb,
              "main_vs_thru_bare_all_segments_max_mm":left[0],
              "main_vs_thru_step_all_segments_max_mm":step[0],
              "main_vs_thru_l2_mismatch_count":int(left[1])+int(step[1]),
              "published_B4_6GHz_pass_count":sum(x< -20 for x in published),
              "published_B4_6GHz_worst_dB":max(published),
              "published_table_is_not_a_B5_MATLAB_run":True}
    evidence["historical_grid_geometry_gate"]=(max(ga,gb)<=1e-6 and not(left[1] or step[1]))
    evidence["continuous_geometry_gate"]=(max(left[0],step[0])<=1e-6 and not(left[1] or step[1]))
    print(json.dumps(evidence,indent=2))
    (out/"rf_geometry.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")
    return 0 if (evidence["thru_zip_matches"] and all(baseline_bytes_equal.values())
                 and evidence["historical_grid_geometry_gate"] and
                 evidence["continuous_geometry_gate"]) else 1

if __name__=="__main__":
    raise SystemExit(main())
