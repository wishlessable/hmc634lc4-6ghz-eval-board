"""Read-only Rev B5 BOM, RF net and model audit. Python 3.9+, no dependencies."""
import argparse, csv, hashlib, json, math, re
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))
def need(ok, message):
    if not ok:
        raise ValueError(message)
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def unique(items, label):
    values = list(items)
    need(len(values) == len(set(values)), f"duplicate {label}")
    return set(values)
def population(bom):
    refs, dnp = [], []
    for row in bom:
        group = [r.strip() for r in row["Designators"].split(",")]
        need(len(group) == int(row["Qty"]) and all(re.fullmatch(r"[A-Z]+[0-9]+",r) for r in group), "invalid BOM grouping")
        refs.extend(group)
        if row["Assembly"].strip():
            need("留空" in row["Assembly"], "unexpected assembly note")
            dnp.extend(group)
    return unique(refs, "BOM ref"), unique(dnp, "DNP")
def loss_breakdown(s11_db,s21_db):
    reflected, transmitted = 10**(s11_db/10), 10**(s21_db/10)
    need(0 <= reflected < 1 and 0 < transmitted <= 1-reflected+1e-12, "invalid passive example")
    mismatch = -10*math.log10(1-reflected)
    return dict(reflected=reflected,transmitted=transmitted,unreturned_untransmitted=1-reflected-transmitted,
                input_mismatch_dB=mismatch,accepted_to_matched_output_loss_dB=-s21_db-mismatch)
def topology(netroot):
    result = {}
    for name,jn,pin in (("/RF_IN","J1","3"),("/RF_OUT","J2","16")):
        nets = [n for n in netroot.findall("./nets/net") if n.get("name")==name]
        need(len(nets)==1,"missing or duplicate RF net "+name)
        nodes = sorted((i.get("ref"),i.get("pin")) for i in nets[0].findall("node"))
        need(nodes==sorted([(jn,"1"),("U1",pin)]),"review changed RF topology "+name)
        result[name] = [".".join(x) for x in nodes]
    return result
def audit(root):
    boardpath,= (root/"KiCad").glob("*.kicad_pcb")
    bompath,= (root/"KiCad").glob("*_BOM.csv")
    xmlpath = root/"Verification/RevB5_Netlist.xml"
    xml=ET.parse(xmlpath)
    parts,dnp=population(rows(bompath))
    sch=unique((c.get("ref") for c in xml.findall("./components/comp")),"netlist ref")
    pcb=unique(re.findall(r'^\s*\(property "Reference" "([^"]+)"',boardpath.read_text(encoding="utf-8"),re.M),"PCB reference")
    bare={"TP1","TP2","TP3"}; graphic={"H1","H2","H3","H4","FID1","FID2","FID3"}
    need((sch==parts|bare) and not parts&bare and (pcb==sch|graphic) and not sch&graphic,"footprints, schematic and procurement mismatch")
    need(dnp=={"U1"},"unexpected DNP population")
    rfbase={"U1","J1","J2","J3"}|{f"C{i}" for i in range(1,16)}
    need(rfbase<=parts, "review changed RF/DC core")
    rfpath=root/"Verification/RF/replay_main_6GHz.csv"
    rf=rows(rfpath); need(len(rf)==9, "wrong RF case count")
    expected={(c,m) for c in (0,.37,.74) for m in ("matched","seriesL","shuntC")}
    need({(float(x["Contact_mm"]),x["Reactance"]) for x in rf}==expected, "missing or duplicate cases")
    nom,=[x for x in rf if float(x["Contact_mm"])==.37 and x["Reactance"]=="matched"]
    s11,s21=float(nom["ToU1_S11_dB"]),float(nom["ToU1_S21_dB"])
    il=[-float(x["ToU1_S21_dB"]) for x in rf]
    sweep=root/"Verification/RF/replay_5to8GHz.csv"
    f6,=[x for x in rows(sweep) if float(x["Frequency_GHz"])==6]
    need(math.isclose(float(f6["Main_nominal_S21_dB"]),s21,abs_tol=1e-9),"inconsistent nominal")
    geom=json.loads((root/"Verification/RF/rf_geometry.json").read_text())
    need(geom["board_sha256"]==digest(boardpath), "model geometry does not match PCB")
    return {"source_sha256":{p.relative_to(root).as_posix():digest(p) for p in (boardpath,bompath,xmlpath,rfpath,sweep)},
            "population":{"pcb_footprints":len(pcb),"schematic_refs":len(sch),"purchased_refs":len(parts),"purchase_groups":len(rows(bompath)),
            "U1_empty_population":len(parts-dnp),"bare_pads":sorted(bare),"pcb_only":sorted(graphic),"RF_core_with_DCconnector_and_15_bypass":len(rfbase),
            "remaining_bias_supply_protection_and_support_not_pure_safety":len(parts-rfbase),
            "purchase_ref_prefix_counts":dict(sorted(Counter(re.match(r"[A-Z]+",r)[0] for r in parts).items()))},
            "RF_nets":topology(xml),"model_6GHz_50ohm":{"S11_nominal_dB":s11,"S21_nominal_dB":s21,
            "min_max_single_end_IL_dB":[min(il),max(il)],"two_identical_ends_scalar_IL_dB_not_deembedding":-2*s21,
            "THRU_nominal_S21_dB":float(f6["THRU_nominal_S21_dB"]),"nominal_fractional_power_and_loss":loss_breakdown(s11,s21)}}
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--root",type=Path,default=HERE.parents[1],help="RevB5 directory")
    ap.add_argument("--check",action="store_true");a=ap.parse_args()
    report=audit(a.root)
    if a.check:
        need(report==json.loads((HERE/"audit.json").read_text()), "audit snapshot changed: review inputs and regenerate deliberately")
        print("PASS: B5 BOM/PCB/netlist/RF evidence matches snapshot")
    else:
        print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
