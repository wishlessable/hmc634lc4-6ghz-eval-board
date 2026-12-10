"""Export the B4 XML, check the enable network pin-for-pin and produce a purchasing BOM."""
import csv
import re
import subprocess
from collections import defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET
import pcbnew as k
from pack_revb4_gerbers import find_kicad_cli

ROOT=Path(__file__).resolve().parents[1]
SCH=ROOT/"HMC634LC4_6GHz_RevA.kicad_sch"
XML=ROOT/"RevB4_Verification"/"netlist.xml"

def natural(ref):
    name, n = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
    return (name, int(n))

def main():
    subprocess.run([find_kicad_cli(),"sch","export","netlist","--format","kicadxml","-o",str(XML),str(SCH)],check=True)
    tree=ET.parse(XML)
    nets={n.get("name"):{(s.get("ref"),s.get("pin")) for s in n.findall("node")} for n in tree.findall("./nets/net")}
    expected={"/ARM_DRV":{("U2","1"),("D12","1"),("R27","1")},
              "/OVP_DRV":{("U2","7"),("D11","1"),("R15","1")},
              "/EN_START":{("D12","2"),("D5","2"),("R15","2"),("R16","1"),("C17","1"),("R21","1")},
              "/EN_FAST":{("D11","2"),("Q3","1"),("R21","2")}}
    for net,pins in expected.items():
        if nets.get(net)!=pins: raise ValueError((net,nets.get(net),pins))
    board=k.LoadBoard(str(SCH.with_suffix(".kicad_pcb")))
    groups=defaultdict(list)
    for c in tree.findall("./components/comp"):
        ref=c.get("ref")
        if ref.startswith(("TP","FID","#")): continue
        fields={i.get("name"):i.text or "" for i in c.findall("./fields/field")}
        key=(c.findtext("value").replace("uF","µF"),c.findtext("footprint"),fields["Manufacturer"],fields["MPN"])
        fp=board.FindFootprintByReference(ref)
        if not fp or (str(fp.GetFPID().GetLibNickname())+":"+str(fp.GetFPID().GetLibItemName()))!=key[1] or fp.GetValue().replace("uF","µF")!=key[0]:
            raise ValueError((ref,key,fp.GetValue() if fp else None))
        group=groups[key]; group.append((ref,fields.get("Datasheet") or c.findtext("datasheet") or ""))
    out=ROOT/"HMC634LC4_6GHz_RevB4_BOM.csv"
    with out.open("w",encoding="utf-8-sig",newline="") as f:
        wr=csv.writer(f); wr.writerow(["Designators","Qty","Value","Footprint","Manufacturer","MPN","Datasheet","Assembly"])
        for key,group in sorted(groups.items(),key=lambda kv:min(natural(x[0]) for x in kv[1])):
            refs=sorted([x[0] for x in group],key=natural)
            wr.writerow([", ".join(refs),len(refs),*key,group[0][1],"无片台架阶段留空 U1" if "U1" in refs else ""])
    print(len(groups),"ordering lines;",sum(len(group) for group in groups.values()),"placed items including U1")
if __name__=="__main__": main()
