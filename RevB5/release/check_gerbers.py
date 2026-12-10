"""Independent re-export verification for the Rev B5 PCB vs its staged manufacturing ZIP."""
import argparse,hashlib,json,os,re,subprocess,tempfile,zipfile
from pathlib import Path

LAYERS="F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"
def key(content,suffix):
    """Strip only generation timestamps, never geometry, apertures, net attrs or bounds."""
    if suffix==".gbrjob":
        data=json.loads(content)
        data["Header"].pop("CreationDate",None)
        return json.dumps(data,sort_keys=True,separators=(",",":")).encode()
    lines=content.splitlines()
    if suffix==".gbr":
        return b"\n".join(line for line in lines
            if not (line.startswith(b"%TF.CreationDate,") or
                    (line.startswith(b"G04 Created by KiCad") and b" date " in line)))
    if suffix==".drl":
        return b"\n".join(re.sub(br" date .*",b"",line) if line.startswith(b"; DRILL file") else line
            for line in lines if not line.startswith(b"; #@! TF.CreationDate,"))
    return content
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cli",required=True)
    for name in ("pcb","zip","table","out"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    def run(*args):subprocess.run([a.cli,*map(str,args)],check=True)
    summary={"pcb_sha256":hashlib.sha256(a.pcb.read_bytes()).hexdigest(),
             "zip_sha256":hashlib.sha256(a.zip.read_bytes()).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="revb5_gerber_check_") as tmp,zipfile.ZipFile(a.zip) as z:
        out=tmp+os.sep
        run("pcb","export","gerbers","--layers",LAYERS,"--board-plot-params","--check-zones","-o",out,a.pcb)
        run("pcb","export","drill","--format","excellon","--drill-origin","absolute",
            "--excellon-units","mm","--excellon-separate-th","-o",out,a.pcb)
        fresh={f.name:f for f in Path(tmp).iterdir() if f.suffix in {".gbr",".gbrjob",".drl"}}
        entries=z.namelist()
        expected=set(fresh)|{"FAB_NOTES.txt","IMPEDANCE_AND_FAB_TABLE.png"}
        summary["membership_pass"]=len(entries)==16 and set(entries)==expected
        summary["files"]={n:n in entries and key(z.read(n),v.suffix)==key(v.read_bytes(),v.suffix)
                          for n,v in sorted(fresh.items())}
        notes=z.read("FAB_NOTES.txt").decode("utf-8-sig")
        table=z.read("IMPEDANCE_AND_FAB_TABLE.png")
        summary["version_pass"]=("Rev B5" in notes.splitlines()[0] and not re.search(r"\bRev B[34]\b",notes)
                         and b"Rev B5" in table and table==a.table.read_bytes())
        summary["crc_pass"]=z.testzip() is None
    summary["pass"]=all(summary[k] for k in ("membership_pass","version_pass","crc_pass")) and all(summary["files"].values())
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))
    return 0 if summary["pass"] else 1
if __name__=="__main__":
    raise SystemExit(main())
