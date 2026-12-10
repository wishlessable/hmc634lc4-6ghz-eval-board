"""Engineering HOLD package. KiCad 10.0.8 + pcbnew + Pillow; do not run with -O."""
import argparse, csv, hashlib, json, os, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,PngImagePlugin
import pcbnew as k
from generate import SHA
from profiles import compare
HERE=Path(__file__).resolve().parent
LAYERS='F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canon(p):
 data=p.read_bytes()
 if p.suffix=='.gbrjob':
  j=json.loads(data);j['Header'].pop('CreationDate',None);return json.dumps(j,sort_keys=True,separators=(',',':')).encode()
 if p.suffix=='.gbr':
  return b'\n'.join(x for x in data.splitlines() if not (x.startswith(b'%TF.CreationDate,') or (x.startswith(b'G04 Created by KiCad') and b' date ' in x)))
 return b'\n'.join(re.sub(br' date .*',b'',x) if x.startswith(b'; DRILL file') else x for x in data.splitlines() if not x.startswith(b'; #@! TF.CreationDate,'))
def holes(p):
 ds={}; active=None;out=[]
 for line in p.read_text().splitlines():
  if m:=re.fullmatch(r'T(\d+)C([.\d]+)',line):ds[m[1]]=float(m[2])
  if m:=re.fullmatch(r'T(\d+)',line):active=m[1]
  if m:=re.fullmatch(r'X(-?[.\d]+)Y(-?[.\d]+)',line):out.append((float(m[1]),float(m[2]),ds[active]))
 return out
def audit_drill(b,cam,n):
 ht=holes(cam/(n+'-PTH.drl')); hn=holes(cam/(n+'-NPTH.drl'));assert not hn
 vs=[];mt=[];cs=[]
 for t in b.GetTracks():
  if isinstance(t,k.PCB_VIA):
   assert t.GetDrillValue()==250000 and t.GetNetname()=='GND'
   x,y=t.GetPosition();vs.append((x/1e6,-y/1e6,.25))
 for f in b.GetFootprints():
  x,y=f.GetPosition();s=1 if f.GetReference()=='J1' else -1
  for dx,dy in [(0.9,1.8),(3.2,.86),(4.4,.86),(4.5,1.8),(5.6,.86)]:
   for sign in (-1,1):cs.append((x/1e6+s*dx,-y/1e6+sign*dy,.25))
  for p in f.Pads():
   if p.GetDrillSize().x:
    assert p.GetDrillSize().x==2057400 and p.GetDrillSize().y==2057400
    px,py=p.GetPosition();mt.append((px/1e6,-py/1e6,2.057))
 def nearest(pt):
  x,y,d=pt;matches=[a for a in ht if a[2]==d and abs(a[0]-x)<=0.000501 and abs(a[1]-y)<=0.000501]
  assert len(matches)==1,(pt,matches);return matches[0]
 got=[nearest(pt) for pt in vs+mt];critical=set(nearest(pt) for pt in cs)
 assert len(vs)==(85 if n=='B5_2X' else 93) and len(mt)==4 and len(critical)==20 and len(set(got))==len(got)==len(ht)
 return [(x,y,d,'OPEN_MOUNT_PTH' if d>2 else 'POFV_CRITICAL' if (x,y,d) in critical else 'POFV') for x,y,d in sorted(ht)]
def audit_mask(p,ext):
 t=p.read_text();assert '%FSLAX46Y46*%' in t and '%MOMM*%' in t and '%TF.FilePolarity,Negative*%' in t
 boxes=[]
 for part in re.findall(r'G36\*(.*?)G37\*',t,flags=re.S):
  points=[tuple(map(int,xy)) for xy in re.findall(r'X(-?\d+)Y(-?\d+)D0[12]\*',part)]
  if not points:continue
  xs,ys=zip(*points)
  if max(xs)-min(xs)==25000:boxes.append((min(xs),max(xs),min(ys),max(ys)))
 assert len(boxes)==12 and sum(b[1]==118637800 for b in boxes)==6 and sum(b[0]==118637800+ext for b in boxes)==6
 return [[v/1e6 for v in box] for box in sorted(boxes)]
def check_bottom(p,ext):
 t=p.read_text();assert '%FSLAX46Y46*%' in t and '%TF.FileFunction,Soldermask,Bot*%' in t and '%TF.FilePolarity,Negative*%' in t
 boxes=[]
 for r in re.findall(r'G36\*(.*?)G37\*',t,flags=re.S):
  ps=[tuple(map(int,xy)) for xy in re.findall(r'X(-?\d+)Y(-?\d+)D0[12]\*',r)];xs,ys=zip(*ps)
  if max(xs)-min(xs)==237800: boxes.append((min(xs),max(xs),min(ys),max(ys)))
 assert sorted(boxes)==[(118400000,118637800,-102600000,-97400000),(118637800+ext,118875600+ext,-102600000,-97400000)],boxes
 return [[v/1e6 for v in b] for b in sorted(boxes)]
def table_png(p,n,w):
 lines=['Rev B5 passive coupon | ENGINEERING REVIEW ONLY - DO NOT FABRICATE',n+'   route centerline %.4f x 20.0000 mm'%w,'4L / JLC04161H-7628 / 1.6 mm class / L1,L4 1 oz / L2,L3 0.5 oz','Green solder mask, ENIG 1 microinch; single routed edges (no V-cut)','L1 GCPW referenced to L2. Covered uniform feed: W0.306 / S0.200 mm; 50 ohm +/-10%.','No generic compensation on launch or taper; never imply the 0.254 mm insert is 50 ohm.','Retain 2-sided Samtec mask/open edge. No tabs, serial mark or finish damage in contacts.','All 0.250 mm vias: resin fill / planarize / copper cap both sides. 4 screw PTH OPEN.','HOLD: 25 um mask strips at B, matched CAM, dielectric and reference-line uncertainty.','Return compensated dimensions and actual lot TDR. No authorization to change CAM.']
 im=Image.new('RGB',(1260,60+42*len(lines)),'white');dr=ImageDraw.Draw(im);font=ImageFont.load_default(size=19)
 for i,l in enumerate(lines):dr.text((24,22+42*i),l,fill='#9b1010' if i in (0,8) else '#183044',font=font)
 m=PngImagePlugin.PngInfo();m.add_text('Description','Rev B5 HOLD '+n);im.save(p,pnginfo=m)
def main():
 if not __debug__:raise RuntimeError('Python -O disables safety assertions')
 q=argparse.ArgumentParser();q.add_argument('--main',required=True,type=Path);q.add_argument('--profiles',required=True,type=Path);q.add_argument('--out',required=True,type=Path);q.add_argument('--cli',default='kicad-cli');q.add_argument('--against',type=Path,help='Existing HOLD report tree with delivered ZIPs; compare all 16 members');a=q.parse_args()
 assert h(a.main)==SHA
 a.out.mkdir(parents=True,exist_ok=False)
 def run(*ss):
  r=subprocess.run([a.cli,*map(str,ss)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
  if r.returncode:raise RuntimeError(r.stdout)
  return r.stdout.strip()
 assert run('version')=='10.0.8'
 with tempfile.TemporaryDirectory() as tt:
  tmp=Path(tt); adr=tmp/'Tree'; lib=adr/'KiCad';lib.mkdir(parents=True);shutil.copytree(a.main.parent/'HMC634_RevA.pretty',lib/'HMC634_RevA.pretty');shutil.copy2(a.main.parent/'RevA.kicad_sym',lib)
  for n,ext in [('B5_2X',0),('B5_VERIFY_LINE',5000000)]:
   dest=adr/'Coupons'/n;shutil.copytree(HERE/n,dest);pcb=dest/(n+'.kicad_pcb');sch=dest/(n+'.kicad_sch');qa=a.out/n;qa.mkdir()
   er=qa/'erc.json';drc=qa/'drc.json'
   run('sch','erc','--format','json','--exit-code-violations','-o',er,sch);run('pcb','drc','--schematic-parity','--format','json','--exit-code-violations','-o',drc,pcb)
   erc=json.loads(er.read_text());d=json.loads(drc.read_text());assert not any(sh['violations'] for sh in erc['sheets']) and not any(d[x] for x in ['violations','unconnected_items','schematic_parity'])
   profile=compare(a.main,pcb,a.profiles)
   assert all(max(v['source_max_width_or_mean_gap_delta_mm'],v['archived_profile_delta_mm'] or 0)<=.001 and not v['L2_errors'] for v in profile.values())
   for ix in (0,1):
    cam=tmp/(n+str(ix));cam.mkdir();out=str(cam)+os.sep
    run('pcb','export','gerbers','--layers',LAYERS,'--board-plot-params','--check-zones','-o',out,pcb)
    run('pcb','export','drill','--format','excellon','--drill-origin','absolute','--excellon-units','mm','--excellon-separate-th','-o',out,pcb)
   cam0=tmp/(n+'0'); ff={p.name:p for p in cam0.iterdir()}; assert len(ff)==14 and {p.name for p in cam.iterdir()}==set(ff)
   assert all(canon(p)==canon(cam/k) for k,p in ff.items())
   b=k.LoadBoard(str(pcb));rows=audit_drill(b,cam0,n); boxes=audit_mask(cam0/(n+'-F_Mask.gbr'),ext);bottom=check_bottom(cam0/(n+'-B_Mask.gbr'),ext)
   with (qa/'孔位全表.csv').open('w',newline='') as f:
    wr=csv.writer(f);wr.writerow(['Excellon_X_mm','Excellon_Y_mm','emitted_drill_mm','treatment']);wr.writerows(rows)
   w=37.2756+ext/1e6; msg=f'''Rev B5 {n} | ENGINEERING HOLD / 非放行；禁止投板
成品直铣刀路径中心尺寸 {w:.4f} × 20.0000 mm；不要用 gbrjob 的外框墨线包络推算尺寸。不是原版 THRU。
四层 JLC04161H-7628、1.6 mm 档、外 1 oz / 内 0.5 oz、绿油 ENIG 1 µin。请供同叠层同批 TDR。
仅盖绿油均匀馈线 W0.306 / S0.200 mm 请求 L1–L2 GCPW 50 Ω ±10%；同主板、两券一致补偿并回传。不可对压接铜、渐变、中心 0.254 mm 段统一改线。
J1/J2 直铣压接板边、双面开窗、金面平整，无 V-cut/邮票孔/拼接点/厂号侵入。所有 Ø0.250 过孔：树脂填平、双面电镀盖铜；4 个固定金属化孔不填（CAD Ø2.0574，钻带 Ø2.057 mm）。
B 参考面处每侧有六个 25 µm 宽阻焊开窗图元；短券接缝合计约 50 µm，长券两端分开。必须回传 CAM 开窗及补偿建议；不能实现则暂停/经设计变更重审，不可自行删窗或挪参考面。
坐标为本券所附 PTH.drl 的绝对 X/Y (mm)，非板厂坐标、非主板坐标。POFV_CRITICAL 为 20 个压接区必填盖孔。
X_mm Y_mm Drill_mm Treatment
'''+''.join(f'{x:.3f} {y:.3f} {dd:.3f} {mode}\n' for x,y,dd,mode in rows)
   (cam0/'FAB_NOTES.txt').write_text(msg,encoding='utf-8-sig');table_png(cam0/'IMPEDANCE_AND_FAB_TABLE.png',n,w)
   zf=qa/(n+'_ENGINEERING_HOLD.zip')
   with zipfile.ZipFile(zf,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(cam0.iterdir()):z.write(p,p.name)
   with zipfile.ZipFile(zf) as z:
    assert len(z.namelist())==16 and z.testzip() is None and all(z.read(k)==v.read_bytes() for k,v in ff.items())
   verified_delivery=None
   if a.against:
    archive=a.against/n/zf.name
    with zipfile.ZipFile(archive) as old:
     assert set(old.namelist())=={p.name for p in cam0.iterdir()} and len(old.namelist())==16 and old.testzip() is None
     saved=tmp/(n+'_saved');saved.mkdir()
     for p in cam0.iterdir():
      f=saved/p.name;f.write_bytes(old.read(p.name))
      assert (canon(p)==canon(f)) if p.name in ff else (p.read_bytes()==f.read_bytes()),p.name
     verified_delivery=h(archive)
   result={'verified_existing_zip_sha256':verified_delivery,'status':'ENGINEERING_HOLD_NOT_FOR_FAB','main_board_sha256':SHA,'pcb_sha256':h(pcb),'zip_sha256':h(zf),'kicad_cli':'10.0.8','pcb_reexport_14_members_equal_except_creation_time':True,'B_Mask_thermal_rectangle_bounds_Gerber_mm':bottom,'F_Mask_25um_opening_region_bounds_Gerber_xmin_xmax_ymin_ymax_mm':boxes,'POFV_count':len(rows)-4,'critical_launch_POFV_count':20,'open_PTH_count':4,'NPTH_count':0,'profile_limits_mm':profile}
   (qa/'audit.json').write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
