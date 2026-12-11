"""Round 3 thermal comparisons. Source of the marked Markdown tables and model CSV."""
import argparse
import csv
import io
import itertools
from pathlib import Path

import baseline_thermal as model
import design
from plate_model import deflection

HERE = Path(__file__).resolve().parent
BOARD = HERE.parents[1]
REPO = BOARD.parent
MOUNTS = {'external_sink_assumed': '外散热器', 'free_plate': '仅底座'}
CORNERS = {'mid': '中间', 'adverse': '不利'}
PAD = {'PAD30': 3.2, 'PAD60': 6.0}
FIELDS = ('design', 'corner', 'material', 'mount', 'tim_mm', 'k_W_mK',
          'window_coverage', 'sink_air_K_W', 'tim_K_W', 'theta_ext_K_W',
          'Ta_C', 'P_W', 'Tpkg_model_C', 'Tch_model_C')


def candidate_stack(warp_mm=.015, measurement_mm=.010, deflection_mm=.025,
                    spacer_mm=2., boss_mm=1.780, sheet_mm=.325, sheet_tol_mm=.015):
    """Warp ± before applying TIM load. Positive TIM force opens the gap."""
    if min(warp_mm, measurement_mm, deflection_mm, sheet_tol_mm) < 0 or sheet_mm <= sheet_tol_mm:
        raise ValueError('invalid tolerances')
    tolerance = .015 + .010 + warp_mm + measurement_mm
    low = spacer_mm - boss_mm - tolerance
    high = spacer_mm - boss_mm + tolerance + deflection_mm
    if low <= 0:
        raise ValueError('reject: nonpositive boss clearance')
    cmin = sheet_mm - sheet_tol_mm - high
    cmax = sheet_mm + sheet_tol_mm - low
    return low, high, cmin, cmax, 100*cmin/(sheet_mm-sheet_tol_mm), 100*cmax/(sheet_mm+sheet_tol_mm)


def heat_rows():
    original = design.analyze(BOARD)
    rows = []
    for corner, mount in itertools.product(CORNERS, MOUNTS):
        source = next(r for r in original['thermal_cases'] if r['board'] == corner and r['mount'] == mount)
        name = 'illustrative' if corner == 'mid' else 'adverse'
        thickness = .78 if corner == 'mid' else .83
        coverage = design.AREA / 5.2**2 * (1 if corner == 'mid' else .8)
        variants = [('MC-01', pad, thickness, k) for pad, k in PAD.items()]
        variants += [('MC-01b', 'thin', t, k) for t in (.15, .22, .30) for k in (3., 6.)]
        for variant, material, t, k in variants:
            case = list(model.CASES[name])
            case[8] = (t, k, coverage)
            case[11] = source['R_sink_ambient']
            # Existing mid/adverse interfaces and spreader resistance are retained.
            model.CASES['round3'] = tuple(case)
            try:
                result = model.network('round3', True)
            finally:
                del model.CASES['round3']
            for ta, p in itertools.product((25, 70), (.65, .9)):
                pkg = ta + p * result['theta_ext']
                rows.append(dict(zip(FIELDS, (variant, corner, material, mount, t, k, coverage, case[11],
                           result['tim_bulk'], result['theta_ext'], ta, p, pkg, pkg + p*model.RCH))))
    for old in original['thermal_cases']:
        ref = next(r for r in rows if r['design'] == 'MC-01' and
                   (r['corner'], r['material'], r['mount'], r['Ta_C'], r['P_W']) ==
                   (old['board'], old['pad'], old['mount'], old['Ta_C'], old['p_W']))
        assert abs(ref['Tch_model_C'] - old['Tchannel_model_C']) < 1e-8
    return rows


def select(rows, design_name, corner, mount, ta=25, p=.9, k=None, thickness=None):
    return next(r for r in rows if (r['design'], r['corner'], r['mount'], r['Ta_C'], r['P_W']) ==
                (design_name, corner, mount, ta, p) and (k is None or r['k_W_mK'] == k)
                and (thickness is None or r['tim_mm'] == thickness))


def table(header, data):
    return '\n'.join('| ' + ' | '.join(map(str, row)) + ' |' for row in
                     [header, ['---'] * len(header), *data])


def references(rows):
    orig = model.CASES['illustrative']
    t, k, cov = orig[8]
    ideal = 25 + .9 * (model.network('illustrative', True)['theta_ext'] + model.RCH)
    out = [['Rev C illustrative 理想薄层', f'{t:.2f}', f'{k:.1f}', f'{cov:.2%}', f'{orig[11]:.2f}', f'{ideal:.2f}']]
    for r in rows:
        if r['design'] != 'MC-01' or (r['Ta_C'],r['P_W']) != (25,.9):
            continue
        out.append([f"MC-01 {r['material']} / {CORNERS[r['corner']]} / {MOUNTS[r['mount']]}", f"{r['tim_mm']:.2f}",
                    f"{r['k_W_mK']:.1f}", f"{r['window_coverage']:.2%}", f"{r['sink_air_K_W']:.2f}",
                    f"{r['Tch_model_C']:.2f}"])
    return table(['模型工况（25 °C / 0.90 W）','压后厚度 mm','k W/(m·K)','有效面积 / 底窗面积',
                  '底座到环境 K/W','沟道 °C'], out)


def comparison(rows):
    out = []
    for c, mount, ta, p in itertools.product(CORNERS, MOUNTS, (25,70), (.65,.9)):
        values = [CORNERS[c], MOUNTS[mount], ta, f'{p:.2f}']
        for variant, k, t in [('MC-01', 3.2, None), ('MC-01', 6., None),
                              ('MC-01b', 3., .22 if c=='mid' else .30), ('MC-01b', 6., .22 if c=='mid' else .30)]:
            r = select(rows, variant, c, mount, ta, p, k, t)
            values.append(f"{r['Tpkg_model_C']:.1f} / {r['Tch_model_C']:.1f}")
        out.append(values)
    return table(['板/接触', '散热', '环境 °C', '功耗 W', 'MC-01 PAD30', 'MC-01 PAD60', 'MC-01b k=3', 'MC-01b k=6'], out)


def startup(rows):
    out = []
    for mount, corner in itertools.product(MOUNTS, CORNERS):
        line = [MOUNTS[mount], CORNERS[corner]]
        for p in (.65,.90):
            r = select(rows, 'MC-01', corner, mount, p=p, k=3.2)
            line.append(f"{r['Tpkg_model_C']:.1f} / {r['Tch_model_C']:.1f}")
        out.append(line)
    return table(['MC-01 PAD30 / 25 °C','板/接触','0.65 W 封装底 / 沟道 °C','0.90 W 封装底 / 沟道 °C'],out)


def mechanical():
    out = []
    for pressure, modulus in itertools.product((34, 69), (16000, 24000)):
        s = deflection(pressure, modulus)
        out.append([pressure, modulus/1000, f"{s['载荷_N']:.3f}"] +
                   [f'{1000*s[key]:.2f}' for key in ('U1中心挠度_mm','U1垫区采样最大挠度_mm','J1采样点高差_mm','J2采样点高差_mm')])
    return table(['压力 kPa', '等效 E GPa', '合力 N','U1 中心 µm','垫区采样最大 µm','J1 高差 µm','J2 高差 µm'],out)


def stack_table():
    data = []
    for warp in (.015, .040):
        low, high, cmin, cmax, pctmin, pctmax = candidate_stack(warp_mm=warp)
        data.append([f'{warp:.3f}', f'{low:.3f}–{high:.3f}', f'{cmin:.3f} 至 {cmax:.3f}',
                     f'{pctmin:.1f} 至 {pctmax:.1f}', '有失触风险' if cmin <= 0 else '待材料曲线核验'])
    return table(['未受载板翘 ±mm', '受载间隙 mm', '压缩量 mm', '压缩率 %', '判断'], data)


def sync(path, key, replacement, check):
    old = path.read_text(encoding='utf-8')
    begin, end = f'<!-- BEGIN {key} -->', f'<!-- END {key} -->'
    before, rest = old.split(begin)
    _, after = rest.split(end)
    new = before + begin + '\n' + replacement + '\n' + end + after
    if check and new != old:
        raise ValueError(f'stale {path.name}: {key}')
    if not check and new != old:
        path.write_bytes(new.encode('utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='verify existing generated tables and CSV')
    parser.add_argument('--warp-mm', type=float, help='report only stack with this ± unloaded local warp budget')
    args = parser.parse_args()
    if args.warp_mm is not None:
        print(candidate_stack(warp_mm=args.warp_mm))
        return
    rows = heat_rows()
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: f'{v:.8f}' if isinstance(v, float) else v for k,v in row.items()})
    path = HERE/'round3_thermal_models.csv'
    if args.check:
        assert path.read_text(encoding='utf-8') == stream.getvalue(), 'stale model CSV'
    else:
        path.write_bytes(stream.getvalue().encode('utf-8'))
    for path in (HERE/'README.md', REPO/'RevC_study'/'README.md'):
        sync(path, 'round3-reference', references(rows), args.check)
    sync(HERE/'README.md','round3-comparison',comparison(rows),args.check)
    sync(HERE/'README.md','round3-stack',stack_table(),args.check)
    sync(HERE/'README.md','round3-force',mechanical(),args.check)
    sync(BOARD/'bench'/'RevB5_带片首次上电限流卡.md','round3-startup',startup(rows),args.check)
    print(f'{len(rows)} thermal scenarios; tables and CSV {"verified" if args.check else "written"}')


if __name__ == '__main__':
    main()
