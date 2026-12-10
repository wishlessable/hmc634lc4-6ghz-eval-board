"""Read-only dimensional checks. Run with /usr/bin/python3 verify.py --pcb path."""
from pathlib import Path
import argparse, math
from design import *
def check(src):
 import pcbnew as pcb
 b=pcb.LoadBoard(str(src)); fps={f.GetReference():f for f in b.GetFootprints()}
 def xy(item):
  p=item.GetPosition()
  return (round(p.x/1e6-100,6), round(114-p.y/1e6,6))
 assert hashlib.sha256(src.read_bytes()).hexdigest()==SHA
 for i,pt in enumerate(HOLES,1): assert xy(fps['H'+str(i)])==pt,(i,xy(fps['H'+str(i)]),pt)
 allpads=lambda refs:set(xy(p) for ref in refs for p in fps[ref].Pads())
 assert set(J12)<=allpads(['J1','J2'])
 assert set(J3)<=allpads(['J3'])
 assert xy(fps['U1'])==BOSS[:2]
 assert stack()['fit_only'] and not stack(w=.125)['fit_only'] and not stack(xy=.61)['fit_only']
 assert 68<inlet()['R_ohm_nom']<69
 for p,(i,v) in inlet()['conditional_IV'].items(): assert abs(i*v-float(p))<1e-10
 return 'PASS: locked PCB / all four mounting locations / launch PTH and J3 pins / U1 centre / interval and negative tests / P=IV'
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--pcb',type=Path,required=True);print(check(ap.parse_args().pcb))
