"""Clone a paired B5 work copy under explicit Rev B5 filenames. No electrical edits."""
import argparse,json,shutil
from pathlib import Path
def main():
    a=argparse.ArgumentParser()
    for n in ("source","schematic","bom","out"):a.add_argument("--"+n,type=Path,required=True)
    o=a.parse_args()
    if o.out.exists() or o.out.resolve().is_relative_to(o.source.resolve()):
        raise ValueError("Output must be a new separate directory")
    o.out.mkdir(parents=True)
    old="HMC634LC4_6GHz_RevA";new="HMC634LC4_6GHz_RevB5"
    for ext in (".kicad_pcb",".kicad_pro",".kicad_dru"):
        shutil.copyfile(o.source/(old+ext),o.out/(new+ext))
    s=o.schematic.read_text(encoding="utf-8")
    marker='(project "'+old+'"'
    n=s.count(marker)
    if '(rev "B5")' not in s or not n:
        raise ValueError("Expected paired work schematic with B5 title block")
    s=s.replace(marker,'(project "'+new+'"')
    (o.out/(new+".kicad_sch")).write_text(s,encoding="utf-8",newline="\n")
    for f in ("fp-lib-table","sym-lib-table","RevA.kicad_sym"):
        shutil.copyfile(o.source/f,o.out/f)
    shutil.copytree(o.source/"HMC634_RevA.pretty",o.out/"HMC634_RevA.pretty",
                    ignore=shutil.ignore_patterns("*.lck","*.bak"))
    shutil.copyfile(o.bom,o.out/o.bom.name)
    print(json.dumps({"schematic_project_instance_renames":n,"board_bytes_unchanged":True},indent=2))
if __name__=="__main__":main()
