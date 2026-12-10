"""Write or verify a deterministic UTF-8 SHA256SUMS inventory."""
import argparse,hashlib
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args();root=a.root.resolve()
    dest=root/"SHA256SUMS"
    rows=[]
    for f in sorted(root.rglob("*"),key=lambda x:x.relative_to(root).as_posix()):
        if f.is_symlink():raise ValueError("No symlink allowed in handoff: "+str(f))
        if not f.is_file() or f==dest:continue
        rel=f.relative_to(root).as_posix()
        if any(c in rel for c in "\r\n"):raise ValueError("Unsafe manifest name")
        if f.name.endswith((".lck",".kicad_prl",".pyc")) or "__pycache__" in f.parts:
            raise ValueError("Transient or local preferences should not be packaged: "+rel)
        hh=hashlib.sha256()
        with f.open("rb") as stream:
            for block in iter(lambda: stream.read(1048576), b""):
                hh.update(block)
        h=hh.hexdigest()
        rows.append(h+"  "+rel)
    content="\n".join(rows)+"\n"
    if a.verify:
        if content!=dest.read_text(encoding="utf-8"):raise ValueError("SHA256SUMS mismatch")
    else:dest.write_text(content,encoding="utf-8",newline="\n")
    print(f"SHA256SUMS: {len(rows)} files {'verified' if a.verify else 'indexed'}")
if __name__=="__main__":main()
