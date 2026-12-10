"""KiCad 10.0.8 pcbnew (run with KiCad Python). Outputs NEW passive projects only."""
import argparse, hashlib, json, shutil
from pathlib import Path
import pcbnew as k

HERE=Path(__file__).resolve().parent
SHA="fb6561536e099e49cdebc5f8492dd8cc07d152ebc4500e22c9c82e1adebd58f8"
def vec(x,y):return k.VECTOR2I(int(x),int(y))
def rect(x0,y0,x1,y1):
 p=k.SHAPE_POLY_SET();p.NewOutline()
 for x,y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1)):p.Append(int(x),int(y))
 return p
def gen(src,out,extension):
 assert hashlib.sha256(src.read_bytes()).hexdigest()==SHA
 project=out.name;out.mkdir(parents=True,exist_ok=True)
 if (out/(project+'.kicad_pcb')).exists():raise ValueError('Refusing to overwrite board; choose an empty output directory.')
 for ext in ['sch','pro','dru']:
  t=(HERE/'seed'/('simple.kicad_'+ext+'.in')).read_text()
  t=t.replace('THRU_SingleEnd_W18',project).replace('Two Samtec compression launches, 42 mm between routed edges','Passive metrology coupon; engineering review, not for production').replace('6 GHz GCPW through test coupon',project).replace('Samtec 50 ohm edge-launch compression jack','Samtec compression mount. PCB edge datum and mounting holes per Rev C drawing.').replace('(rev "S18")','(rev "P0-DRAFT")')
  (out/(project+'.kicad_'+ext)).write_text(t)
 for typ,name,suffix in [('fp','HMC634_RevA','HMC634_RevA.pretty'),('sym','RevA','RevA.kicad_sym')]:
  (out/(typ+'-lib-table')).write_text('('+typ+'_lib_table (version 7)\n  (lib (name "'+name+'")(type "KiCad")(uri "${KIPRJMOD}/../../KiCad/'+suffix+'")(options "")(descr "Locked main-board library")))\n')
 b=k.LoadBoard(str(src));u=b.FindFootprintByReference('U1')
 left=u.FindPadByNumber('3').GetEffectivePolygon(k.F_Cu).BBox().GetLeft()
 right=u.FindPadByNumber('16').GetEffectivePolygon(k.F_Cu).BBox().GetRight()
 j1=b.FindFootprintByReference('J1');j2=b.FindFootprintByReference('J2')
 x0=j1.GetPosition().x;x1=j2.GetPosition().x;axis=j1.GetPosition().y
 shift=left-right+extension
 dx=vec(shift,0)
 top=axis-10000000;bottom=axis+10000000;end=x1+shift
 assert (left,right)==(118637800,123362200)
 net=k.NETINFO_ITEM(b,'/THRU');b.Add(net)
 masks=[]
 for pad in u.Pads():
  if not pad.IsOnLayer(k.F_Mask):continue
  # Actual opening, not pad copper: include local mask expansion.
  poly=k.SHAPE_POLY_SET();pad.TransformShapeToPolygon(poly,k.F_Cu,pad.GetSolderMaskExpansion(k.F_Mask),100,k.ERROR_INSIDE)
  for xa,xb,move in ((x0,left,0),(right,x1,shift)):
   crop=k.SHAPE_POLY_SET(poly);crop.BooleanIntersection(rect(xa,top,xb,bottom))
   if crop.OutlineCount():
    crop.Move(vec(move,0)); masks.append((k.F_Mask,crop))
 # The thermal opening on the opposite face overlaps both measurement halves.
 for s in b.GetDrawings():
  if isinstance(s,k.PCB_SHAPE) and s.GetLayer()==k.B_Mask:
   poly=k.SHAPE_POLY_SET();s.TransformShapeToPolygon(poly,k.B_Mask,0,100,k.ERROR_INSIDE)
   for xa,xb,move in ((x0,left,0),(right,x1,shift)):
    crop=k.SHAPE_POLY_SET(poly);crop.BooleanIntersection(rect(xa,top,xb,bottom))
    if crop.OutlineCount():crop.Move(vec(move,0));masks.append((k.B_Mask,crop))
 assert [l for l,p in masks].count(k.F_Mask)==12 and [l for l,p in masks].count(k.B_Mask)==2
 for f in list(b.GetFootprints()):
  if f.GetReference() not in ('J1','J2'):b.Remove(f);f.thisown=False;continue
  isright=f.GetReference()=='J2'
  f.SetPath(k.KIID_PATH('/'+('d708f84d-fcdb-535c-a36c-5f28a89f5bbc' if isright else '5497d1e2-4166-5448-b26c-8a267710e88d')))
  f.FindPadByNumber('1').SetNet(net)
  if isright:f.Move(dx)
 for t in list(b.GetTracks()):
  if isinstance(t,k.PCB_VIA):
   x,y=t.GetPosition()
   if t.GetNetname()!='GND' or left<=x<=right or not top+500000<y<bottom-500000:b.Remove(t);t.thisown=False;continue
   if x>right:t.Move(dx)
  elif t.GetNetname() in ('/RF_IN','/RF_OUT'):
   isright=t.GetNetname()=='/RF_OUT'
   a,e=t.GetStart(),t.GetEnd()
   a=vec(max(a.x,right) if isright else min(a.x,left),a.y)
   e=vec(max(e.x,right) if isright else min(e.x,left),e.y)
   if a==e:b.Remove(t);t.thisown=False;continue
   t.SetStart(a);t.SetEnd(e);t.SetNet(net)
   if isright:t.Move(dx)
  else:b.Remove(t);t.thisown=False
 for s in list(b.GetDrawings()):
  if s.GetLayer()==k.Edge_Cuts:
   s.SetStart(vec(x0,top));s.SetEnd(vec(end,bottom))
  elif isinstance(s,k.PCB_SHAPE) and s.GetNetname() in ('/RF_IN','/RF_OUT') and s.GetLayer()==k.F_Cu:
   isright=s.GetNetname()=='/RF_OUT';poly=k.SHAPE_POLY_SET(s.GetPolyShape())
   poly.BooleanIntersection(rect(right if isright else x0,top,x1 if isright else left,bottom))
   s.SetPolyShape(poly);s.SetNet(net)
   if isright:s.Move(dx)
  else:b.Remove(s);s.thisown=False
 for layer,poly in masks:
  s=k.PCB_SHAPE(b);s.SetShape(k.SHAPE_T_POLY);s.SetLayer(layer);s.SetPolyShape(poly);s.SetFilled(True);s.SetWidth(0);b.Add(s)
 if extension:
  a=k.PCB_TRACK(b);a.SetLayer(k.F_Cu);a.SetStart(vec(left,axis));a.SetEnd(vec(left+extension,axis));a.SetWidth(254000);a.SetNet(net);b.Add(a)
  donor=next(t for t in b.GetTracks() if isinstance(t,k.PCB_VIA) and t.GetPosition()==vec(118000000,axis+860000))
  for i in range(extension//1250000):
   for sign in (-1,1):
    t=donor.Duplicate();t.SetPosition(vec(118000000+(i+1)*1250000,axis+sign*860000));b.Add(t)
 for z in b.Zones():
  if z.GetIsRuleArea():
   if 'J2' in z.GetZoneName():z.Move(dx)
  else:
   poly=rect(x0,top,end,bottom);z.SetOutline(poly);poly.thisown=False
 # Minimal identification away from both connector edges. No extra GND copper drawn by hand.
 for layer,label,y in [(k.F_SilkS,project,top+2500000),(k.F_SilkS,'ENGINEERING ONLY',bottom-2500000)]:
  t=k.PCB_TEXT(b);t.SetLayer(layer);t.SetText(label);t.SetTextSize(vec(850000,850000));t.SetTextThickness(120000);t.SetPosition(vec((x0+end)//2,y));b.Add(t)
 t=b.GetTitleBlock();t.SetTitle(project);t.SetRevision('P0-DRAFT');t.SetComment(0,'Raw B5 pad-edge metrology geometry; not a released standard')
 # Source is read-only. The two projects inherit B5 layer stack and fills are recomputed.
 dst=out/(project+'.kicad_pcb');b.SetFileName(str(dst));k.SaveBoard(str(dst),b)
 b=k.LoadBoard(str(dst));k.ZONE_FILLER(b).Fill(b.Zones());k.SaveBoard(str(dst),b)
 return {'main_sha256':SHA,'physical_B_from_J1_mm':(left-x0)/1e6,'physical_B_from_J2_mm':(x1-right)/1e6,'extra_line_mm':extension/1e6,'board_width_mm':(end-x0)/1e6,'vias':len([t for t in b.GetTracks() if isinstance(t,k.PCB_VIA)]),'U1_FMask_slivers':12,'U1_BMask_thermal_window_sections':2}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--main',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 for name,ext in [('B5_2X',0),('B5_VERIFY_LINE',5000000)]:
  print(name,gen(a.main,a.out/name,ext))
