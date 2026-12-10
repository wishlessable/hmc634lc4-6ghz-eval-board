"""Match materialized schematic XML, PCB footprint attributes, and grouped BOM."""
import argparse,csv,json,re
from pathlib import Path
import xml.etree.ElementTree as ET
import pcbnew as k

def valnorm(x):
    return x.strip().replace("µ","u").replace("μ","u")

def main():
    ap=argparse.ArgumentParser()
    for f in ("xml","pcb","bom","out"):
        ap.add_argument("--"+f,type=Path,required=True)
    a=ap.parse_args();errors=[]
    x=ET.parse(a.xml);b=k.LoadBoard(str(a.pcb))
    refs={};fpmap={}
    for c in x.findall("./components/comp"):
        r=c.get("ref")
        refs[r]=(valnorm(c.findtext("value","")),c.findtext("footprint",""),
                 c.findtext("fields/field[@name='Manufacturer']") or "",
                 c.findtext("fields/field[@name='MPN']") or "")
    for f in b.GetFootprints():
        n=f.GetReference(); attrs={i.GetName():i.GetText() for i in f.GetFields()}
        lib=f.GetFPID()
        parts=(valnorm(f.GetValue()),str(lib.GetLibNickname())+":"+str(lib.GetLibItemName()),attrs.get("Manufacturer",""),attrs.get("MPN",""))
        if n in fpmap:errors.append("Duplicate PCB ref: "+n)
        fpmap[n]=parts
    required={r for r in refs if not re.fullmatch(r'TP[1-3]',r)}
    want_ref={"H1","H2","H3","H4","FID1","FID2","FID3"}
    if set(fpmap)-set(refs) != want_ref:
        errors.append("Unexpected PCB-only refs: "+str(sorted(set(fpmap)-set(refs))))
    for r in sorted(refs):
        if r not in fpmap:
            errors.append("No footprint: "+r)
        elif fpmap[r]!=refs[r]:
            errors.append(f"{r}: footprint fields {fpmap[r]} differ from schematic {refs[r]}")
    seen=set();groups=0
    with a.bom.open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            rr=[r.strip() for r in row["Designators"].split(",")]
            groups+=1
            if int(row["Qty"])!=len(rr) or len(rr)!=len(set(rr)):
                errors.append("Bad quantity: "+row["Designators"])
            for r in rr:
                if r in seen: errors.append("Duplicate BOM ref: "+r)
                seen.add(r)
                fields=(valnorm(row["Value"]),*(row[n].strip() for n in ("Footprint","Manufacturer","MPN")))
                if not all(fields):
                    errors.append("Missing BOM value/footprint/vendor/MPN: "+r)
                if fields!=refs.get(r):
                    errors.append(f"{r}: BOM fields {fields} differ from schematic {refs.get(r)}")
                if r=="U1" and not any(phrase in row.get("Assembly","").upper() for phrase in ("DNP","DO NOT FIT","留空")):
                    errors.append("U1 missing explicit first-build DNP instruction")
    if seen!=required:
        errors.append(f"Missing BOM: {sorted(required-seen)}; extra BOM: {sorted(seen-required)}")
    report=dict(schematic_refs=len(refs),board_refs=len(fpmap),purchase_refs=len(seen),
                purchase_groups=groups,pcb_only=sorted(want_ref),bare_pads=["TP1","TP2","TP3"],errors=errors,passed=not errors)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return int(bool(errors))
if __name__=="__main__":
    raise SystemExit(main())
