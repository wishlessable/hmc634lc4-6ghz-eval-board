"""Independent read-only checks for an actual exported fabrication archive. No fabrication or extraction."""
import argparse, hashlib, json, math, re, sys, zipfile
from pathlib import Path
THRU_SHA="b48eb232a25e89f44362de8b403523cf0f38a2e0928982a8228e25035133606d"
LAYERS=['-'+s+'.gbr' for s in ('F_Cu','In1_Cu','In2_Cu','B_Cu','F_Mask','B_Mask','F_Silkscreen','B_Silkscreen','F_Paste','B_Paste','Edge_Cuts')]+['-PTH.drl','-NPTH.drl','-job.gbrjob']
GROUPS={'J1J2_LAUNCH':20,'U1_EP':9}
def sha(data):return hashlib.sha256(data).hexdigest()
def get(mapping,suffix):
    g=[v for n,v in mapping.items() if n.endswith(suffix)]
    if len(g)!=1:raise ValueError("Missing/ambiguous "+suffix)
    return g[0]
def readzip(p):
    with zipfile.ZipFile(p) as z:
        nn=z.namelist()
        if len(nn)!=len(set(nn)) or any('/' in n or chr(92) in n or n in {'.','..'} for n in nn): raise ValueError("Non-flat or duplicate zip member")
        return {n:z.read(n) for n in nn}
def pofv(notes):
    rows=[(float(x),float(y),float(d),rg) for x,y,d,rg in re.findall(r'^\s*(-?[\d.]+)\s+(-?[\d.]+)\s+([\d.]+)\s+(U1_EP|J1J2_LAUNCH)\s*$',notes,re.M)]
    if len(set(rows))!=29 or len(rows)!=29 or any(sum(1 for row in rows if row[3]==g)!=count for g,count in GROUPS.items()):raise ValueError("29 POFV coordinates/regions not identified")
    return set(rows)
def drill(pth):
    txt=pth.decode("ascii")
    if "METRIC" not in txt or 'G90' not in txt:raise ValueError("Expected metric absolute Excellon")
    tools={m[1]:float(m[2]) for m in re.finditer(r'^T(\d+)C([.\d]+)\s*$',txt,re.M)};out=[];n=None
    for raw in txt.splitlines():
        s=raw.strip()
        m=re.fullmatch(r'T(\d+)',s)
        if m:n=m[1];continue
        m=re.fullmatch(r'X(-?[.\d]+)Y(-?[.\d]+)',s)
        if m:
            if n not in tools: raise ValueError('No drill tool selected')
            out.append((float(m[1]),float(m[2]),tools[n]))
    return out
def validate_pofv(target,hits):
    errors=[]
    for x,y,d,g in target:
        matches=[math.hypot(x-px,y-py) for px,py,pd in hits if abs(pd-d)<1e-6 and math.hypot(x-px,y-py)<.002-1e-12]
        if len(matches)!=1:raise ValueError(f'Expected one plated hole <0.002 mm at {(x,y,d,g)}; got {len(matches)}')
        errors.append(matches[0])
    return max(errors)
def inspect(actual,baseline,thru,fresh):
    z=readzip(actual); b=readzip(baseline);issues=[]
    if len(z)!=16: issues.append(f'{len(z)} archive members, expected 16')
    rasters=get(z,'IMPEDANCE_AND_FAB_TABLE.png')
    if not rasters.startswith(bytes.fromhex('89504e470d0a1a0a')):issues.append("Missing real fabrication PNG")
    if rasters==get(b,'IMPEDANCE_AND_FAB_TABLE.png'):issues.append("Fabrication PNG identical to old baseline")
    for i in LAYERS:get(z,i)
    notes=get(z,'FAB_NOTES.txt').decode('utf-8-sig')
    if not re.search(r'Rev\s*B5',notes,re.I) or re.search(r'Rev\s*B[34](?!\d)',notes,re.I):issues.append("Wrong or stale FAB_NOTES revision")
    source=pofv(get(b,'FAB_NOTES.txt').decode('utf-8-sig')); target=pofv(notes)
    if source!=target:issues.append('Changed mandatory coordinates, tool size or region')
    worst=validate_pofv(target,drill(get(z,'-PTH.drl')))
    if sha(thru.read_bytes())!=THRU_SHA:issues.append('Original THRU SHA mismatch')
    freshver={}
    if fresh:
        ff={p.name:p.read_bytes() for p in fresh.iterdir() if p.is_file()}
        for s in LAYERS:
            eq=get(ff,s)==get(z,s)
            freshver[s]='byte-identical' if eq else 'different: inspect timestamp/metadata vs actual geometry'
            if not eq:issues.append("Fresh export differs "+s)
    else:issues.append("Independent fresh export not supplied")
    return dict(status='NUMERIC_PASS_REQUIRES_VISUAL_QA' if not issues else 'NOT_VERIFIED',issues=issues,archive_SHA=sha(actual.read_bytes()),THRU_SHA=sha(thru.read_bytes()),POFV_max_error_mm=worst,independent_layers=freshver,manual_required=['Visually read PNG & assembly PDF title Rev B5; compare geometry and fabrication stackup instructions.', 'PCB courtyard/edge, DRC/ERC, BOM, RF, Windows and board checks are separate.'])
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ('actual','baseline','thru'):ap.add_argument(k,type=Path)
    ap.add_argument('--fresh-layer-directory',type=Path)
    a=ap.parse_args()
    try: result=inspect(a.actual,a.baseline,a.thru,a.fresh_layer_directory)
    except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:print('INVALID_EVIDENCE:',e,file=sys.stderr);return 2
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if not result['issues'] else 1
if __name__=='__main__':sys.exit(main())
