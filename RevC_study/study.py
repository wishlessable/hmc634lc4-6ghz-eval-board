"""Run python -B study.py [--check]; no measurement, download or PCB file I/O."""
import argparse,csv,hashlib,io,math
from pathlib import Path
from thermal_model import network
from rf_model import covered_line
HERE=Path(__file__).resolve().parent
VARIANTS={
 'B5-reference': {},
 '16x0.25_ID_p0.64': {'nvia':16,'d':.25},
 '9x0.35_ID_p0.864': {'d':.35},
 'paste_k8': {'kfill':8.},
 'outer_70um': {'outer_um':70},
 'base_sink_2KperW': {'rsa':2},
 'all_dielectrics_k0.69': {'kfr':(.69,.69,.69)},
 'hybrid_top_k0.69_only': {'kfr':(.69,.33,.33)},
}

def thermal():
 rows=[]
 for mount in False,True:
  for label,kw in VARIANTS.items():
   if label=='base_sink_2KperW' and not mount:continue
   r=network(mount,**kw)
   assert .999999<r['energy_balance']<1.000001
   for ta in 25.,70.:
    p=.9
    theta=r['theta_ext']
    rows.append([label,'base' if mount else 'air',ta,p,theta,ta+p*theta,ta+p*(theta+89.46)])
 return rows

def rf():
 rows=[]
 for material,dk,df,span in [('FR4_assumed',4.4,.020,.10),('RO4350B_surrogate',3.66,.0037,.05)]:
  for offset in [-span,0,span]:
   z,il=covered_line(dk+offset,df)
   rows.append([material,dk+offset,df,.306,.200,11.1688,z,il])
 return rows

def encode(head,rows):
 s=io.StringIO(newline='');w=csv.writer(s,lineterminator='\n')
 w.writerow(head)
 for row in rows:w.writerow([format(i,'.6f') if isinstance(i,float) else i for i in row])
 return s.getvalue()

def main():
 a=argparse.ArgumentParser();a.add_argument('--check',action='store_true');opt=a.parse_args()
 data={'thermal_sensitivity.csv':encode(['case','mount','ambient_C','power_W','Rext_K_W','Tcase_C','Tchannel_C'],thermal()),'rf_material.csv':encode(['material','dk','df','W_mm','gap_mm','covered_length_mm','ReZc_ohm','propagation_loss_dB'],rf())}
 for name,body in data.items():
  p=HERE/name
  if opt.check:
   got=list(csv.reader(io.StringIO(body)));old=list(csv.reader(io.StringIO(p.read_text(encoding='utf-8-sig'))))
   assert len(old)==len(got) and got[0]==old[0],name
   for oldrow,row in zip(old,got):
    assert len(oldrow)==len(row),name
    for ref,val in zip(oldrow,row):
     if ref==val:continue
     assert math.isclose(float(ref),float(val),rel_tol=1e-7,abs_tol=2e-6),(name,ref,val)
  else: p.write_text(body,encoding='utf-8')
  print(name,len(body.splitlines())-1,'MODEL ONLY')
 assert 70+.90*89.46>150
 print(f'Ideal passive-case floor 70C x 0.90 W: {70+.9*89.46:.3f} C; no release.')
if __name__=='__main__':main()
