"""Check both left/right fixture halves and L2, not just a sparse nominal sweep."""
import csv,sys,tempfile
from pathlib import Path
import pcbnew as k
PROFILES=(('MainBoard_launch_profile.csv',0,6.480),('MainBoard_maskstep_profile.csv',6.480,6.700),('MainBoard_u1_taper_profile.csv',17.8688,18.637))
def geom(pcb,ref,*,separate_edges=False):
 b=k.LoadBoard(str(pcb)); fp=b.FindFootprintByReference(ref); x0,y0=fp.GetPosition(); direction=1 if ref=='J1' else -1
 net=fp.FindPadByNumber('1').GetNetname(); p,g,l=k.SHAPE_POLY_SET(),k.SHAPE_POLY_SET(),k.SHAPE_POLY_SET()
 for z in b.Zones():
  if z.GetNetname()=='GND' and z.GetLayer() in (k.F_Cu,k.In1_Cu):
   (g if z.GetLayer()==k.F_Cu else l).BooleanAdd(z.GetFilledPolysList(z.GetLayer()))
 for f in b.GetFootprints():
  for q in f.Pads():
   if q.IsOnLayer(k.F_Cu) and q.GetNetname() in (net,'GND'):
    (p if q.GetNetname()==net else g).BooleanAdd(q.GetEffectivePolygon(k.F_Cu))
 for s in list(b.GetTracks())+list(b.GetDrawings()):
  if not isinstance(s,(k.PCB_SHAPE,k.PCB_TRACK)) or (not isinstance(s,k.PCB_VIA) and s.GetLayer()!=k.F_Cu):continue
  if s.GetNetname() not in (net,'GND'):continue
  t=k.SHAPE_POLY_SET();s.TransformShapeToPolygon(t,k.F_Cu,0,100,k.ERROR_INSIDE)
  (g if s.GetNetname()=='GND' else p).BooleanAdd(t)
 def edges(t):
  e=[]
  for i in range(t.OutlineCount()):
   for c in [t.COutline(i)]+[t.CHole(i,j) for j in range(t.HoleCount(i))]:
    vs=[((c.CPoint(j).x-x0)*direction*1e-6,(c.CPoint(j).y-y0)*1e-6) for j in range(c.PointCount())]
    e.extend((a,b) for a,b in zip(vs,vs[1:]+vs[:1]) if min(a[1],b[1])<=2 and max(a[1],b[1])>=-2 and min(a[0],b[0])<19 and max(a[0],b[0])>=0)
  return e
 sig,ground,inner=edges(p),edges(g),edges(l)
 cuts=set(round(x,6) for edge in sig+ground+inner for x,y in edge)
 def sample(x):
  def h(e):
   a=[y1+(x-x1)*(y2-y1)/(x2-x1) for (x1,y1),(x2,y2) in e if min(x1,x2)<=x<max(x1,x2)]
   return min(v for v in a if v>0),-max(v for v in a if v<0)
  s1,s2=h(sig); g1,g2=h(ground)
  back=bool(l.Contains(k.VECTOR2I(round(x0+direction*x*1e6),y0)))
  if separate_edges:return s1,s2,g1-s1,g2-s2,back
  return s1+s2,(g1+g2-s1-s2)/2,back
 return cuts,sample
def compare(main,pcb,gold):
 report={}
 for ref in ['J1','J2']:
  c0,s0=geom(main,ref);c1,s1=geom(pcb,ref)
  for name,lo,hi in list(PROFILES)+[('uniform',6.700,17.8688),('tip_remainder',18.637,18.6378)]:
   if name.endswith('csv'):
    rows=[[float(x) for x in row] for row in list(csv.reader((gold/name).open()))[1:]]
   else:rows=[]
   cuts=sorted({lo,hi}|{x for x in c0|c1|set(r[i] for r in rows for i in (0,1)) if lo<x<hi})
   dm=dg=0.; mismatch=0
   for a,b in zip(cuts,cuts[1:]):
    xs=[a+(b-a)*t for t in (0.25,0.75)];e0=[];e1=[]
    for x in xs:
     w,g,back=s1(x);w0,g0,b0=s0(x);mismatch+=back!=b0;e0.append((w-w0,g-g0))
     if rows:
      r=next(r for r in rows if r[0]<=x<=r[1]);h=(x-r[0])/(r[1]-r[0]);e1.append((w-(r[2]+h*(r[3]-r[2])),g-(r[4]+h*(r[5]-r[4]))));mismatch+=back!=bool(r[6])
    def upper(es):return max(abs(1.5*es[i][k]-.5*es[1-i][k]) for i in (0,1) for k in (0,1))
    dm=max(dm,upper(e0))
    if e1:dg=max(dg,upper(e1))
   report[ref+'_'+name]={'source_max_width_or_mean_gap_delta_mm':dm,'archived_profile_delta_mm':dg if rows else None,'L2_errors':mismatch,'intervals':len(cuts)-1}
 return report
def separate_edge_check(main,pcb):
 """Compare both copper edges and both one-sided gaps without averaging."""
 report={}
 for ref in ('J1','J2'):
  c0,s0=geom(main,ref,separate_edges=True)
  c1,s1=geom(pcb,ref,separate_edges=True)
  lo,hi=0.,18.6378
  cuts=sorted({lo,hi}|{x for x in c0|c1 if lo<x<hi})
  peaks=[0.]*4
  mismatch=0
  for a,b in zip(cuts,cuts[1:]):
   errors=[]
   for f in (.25,.75):
    x=a+(b-a)*f
    v,w=s0(x),s1(x)
    mismatch+=v[-1]!=w[-1]
    errors.append([i-j for i,j in zip(v[:4],w[:4])])
   for i,(e0,e1) in enumerate(zip(*errors)):
    peaks[i]=max(peaks[i],abs(1.5*e0-.5*e1),abs(1.5*e1-.5*e0))
  report[ref]=dict(zip(('positive_copper_edge_mm','negative_copper_edge_mm',
                        'positive_gap_mm','negative_gap_mm'),peaks),L2_errors=mismatch)
 return report

if __name__=='__main__':
 import argparse,json
 q=argparse.ArgumentParser();q.add_argument('main',type=Path);q.add_argument('coupon',type=Path);q.add_argument('gold',type=Path);a=q.parse_args()
 result=compare(a.main,a.coupon,a.gold)
 edges=separate_edge_check(a.main,a.coupon)
 print(json.dumps({"archived_profile_comparison":result,"separate_edges":edges},indent=2))
 assert all(not v["L2_errors"] and max(v.values())<=.001 for v in edges.values())
 assert all(v['source_max_width_or_mean_gap_delta_mm']<=.001 and (v['archived_profile_delta_mm'] or 0)<=.001 and not v['L2_errors'] for v in result.values())
