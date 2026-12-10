import csv, os
from pathlib import Path
import pcbnew as k

root = Path(__file__).resolve().parents[1]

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

mb_dump = extract_board(root / "HMC634LC4_6GHz_RevA.kicad_pcb", False)
mb_bare = mb_dump(0.0, 6.480, root / "MainBoard_MATLAB" / "MainBoard_launch_profile.csv")
mb_step = mb_dump(6.480, 6.700, root / "MainBoard_MATLAB" / "MainBoard_maskstep_profile.csv")
mb_u1   = mb_dump(17.8688, 18.6370, root / "MainBoard_MATLAB" / "MainBoard_u1_taper_profile.csv")

th_dump = extract_board(root / "THRU_SingleEnd_W18" / "THRU_SingleEnd_W18.kicad_pcb", True)
th_bare = th_dump(0.0, 6.480, root / "THRU_SingleEnd_W18" / "MATLAB" / "THRU_SingleEnd_W18_profile.csv")
th_step = th_dump(6.480, 6.700, root / "THRU_SingleEnd_W18" / "MATLAB" / "THRU_SingleEnd_W18_maskstep_profile.csv")

def eval_profile(rows, x):
    for r in rows:
        if r[0] - 1e-9 <= x <= r[1] + 1e-9:
            t = 0.0 if r[1] <= r[0] else (x - r[0]) / (r[1] - r[0])
            return r[2] + t*(r[3]-r[2]), r[4] + t*(r[5]-r[4])
    raise ValueError(x)

max_diff = 0.0
for i in range(1, 648):
    x = i * 0.01
    w1, g1 = eval_profile(mb_bare, x)
    w2, g2 = eval_profile(th_bare, x)
    max_diff = max(max_diff, abs(w1 - w2), abs(g1 - g2))
max_diff_s = 0.0
for i in range(1, 22):
    x = 6.480 + i * 0.01
    w1, g1 = eval_profile(mb_step, x)
    w2, g2 = eval_profile(th_step, x)
    max_diff_s = max(max_diff_s, abs(w1 - w2), abs(g1 - g2))
print(f"\nEXACT COPPER PARITY CHECK (Main Board vs THRU, 0.01 mm grid):")
print(f"  Bare [0..6.480 mm]   max diff = {max_diff:.7f} mm")
print(f"  Step [6.480..6.700]  max diff = {max_diff_s:.7f} mm")
assert max_diff < 1e-4 and max_diff_s < 1e-4