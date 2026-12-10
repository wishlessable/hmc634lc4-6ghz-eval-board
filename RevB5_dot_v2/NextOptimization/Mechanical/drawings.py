"""Rebuild 2D/3D design previews: reportlab, ezdxf, cadquery. All dimensions in mm."""
import math
from pathlib import Path
from design import HERE,OUTLINE,HOLES,J12,J3,SLOT,BOSS
import ezdxf, cadquery as cq
from reportlab.lib.pagesizes import A4,landscape
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
OUT=HERE/'drawings';OUT.mkdir(exist_ok=True)
def doc():
 d=ezdxf.new('R2010'); d.units=4
 for l,c in [('MILL_THROUGH',7),('BOSS_PLUS_1_220',3),('M2P5_TAP_CORE',6),('FILM',3),('BOND_PADS',4),('CERAMIC',7),('REFERENCE_ONLY',8)]: d.layers.add(l,color=c)
 return d,d.modelspace()
def box(x,y,w,h):return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]
d,m=doc()
def poly(pts,layer):m.add_lwpolyline(pts,close=True,dxfattribs={'layer':layer})
poly(OUTLINE,'MILL_THROUGH');poly(box(19,12,4,4),'BOSS_PLUS_1_220')
for xy in HOLES:m.add_circle(xy,1.025,dxfattribs={'layer':'M2P5_TAP_CORE'})
x1,x2,y,r=SLOT
for yy in (y-r,y+r):m.add_line((x1,yy),(x2,yy),dxfattribs={'layer':'MILL_THROUGH'})
m.add_arc((x1,y),r,90,270,dxfattribs={'layer':'MILL_THROUGH'});m.add_arc((x2,y),r,270,90,dxfattribs={'layer':'MILL_THROUGH'})
d.saveas(OUT/'MC01_base.dxf')
part=cq.Workplane('XY').workplane(offset=-6).polyline(OUTLINE).close().extrude(6)
k=cq.Workplane('XY').workplane(offset=-7).center(21,34.5).slot2D(20,6).extrude(8);part=part.cut(k)
for x,y in HOLES:part=part.cut(cq.Workplane('XY').workplane(offset=-7).center(x,y).circle(1.025).extrude(8))
part=part.union(cq.Workplane('XY').center(21,14).rect(4,4).extrude(1.22))
assert part.val().isValid() and len(part.solids().vals())==1
cq.exporters.export(part,str(OUT/'MC01_base.step'))
# Heater centerline DXF open LWPolyline with real width and bulged semicircular turns.
d,m=doc();poly(box(0,0,2.5,2.5),'CERAMIC')
pts=[]
for i in range(7):
 yy=.47+i*.255;a,b=(.53,1.97) if i%2==0 else (1.97,.53)
 pts.append((a,yy,.10,.10,0));pts.append((b,yy,.10,.10,(1 if i%2==0 else -1) if i<6 else 0))
m.add_lwpolyline(pts,format='xyseb',dxfattribs={'layer':'FILM'})
poly(box(.12,.26,.41,.42),'BOND_PADS');poly(box(1.97,1.79,.41,.42),'BOND_PADS')
d.saveas(OUT/'HD01_heater.dxf')
# Chinese PDF, two separate legible drawing sheets. CF font display validated with Poppler.
pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
P=canvas.Canvas(str(OUT/'MC01_HD01_装配评审图.pdf'),pagesize=landscape(A4));PW,PH=landscape(A4)
def txt(x,y,s,size=10,color='#18354A'):
 s=s.replace('−','-').replace('·','/').replace('µm','um').replace('Ø','直径 ').replace('–','-');P.setFillColor(color);P.setFont('STSong-Light',size);P.drawString(x,y,s)
def line(x1,y1,x2,y2,col='#31536A',width=.8):
 P.setStrokeColor(col);P.setLineWidth(width);P.line(x1,y1,x2,y2)
def rect(x,y,w,h,fill='#E9F1F3'):
 P.setLineWidth(.8);P.setStrokeColor('#31536A');P.setFillColor(fill);P.rect(x,y,w,h,stroke=1,fill=1)
def header(title,no):
 rect(0,PH-66,PW,66,'#143648');txt(30,PH-41,title,23,'#FFFFFF');txt(635,PH-39,'Rev B5   |   '+no,14,'#BCE7DA')
 txt(30,18,'工程预研，禁止凭本图下单或带片上电。所有尺寸单位 mm；图形不得量尺。',10,'#A53C26')
def outline_pdf(points,fn):
 path=P.beginPath()
 for i,(x,y) in enumerate(points):
  if i:path.lineTo(*fn(x,y))
  else:path.moveTo(*fn(x,y))
 path.close();P.setStrokeColor('#16556A');P.setFillColor('#DEE8EB');P.drawPath(path,fill=1)
header('导热底座  /  加工几何与检验基准','MC-01  ·  1 / 2')
fn=lambda x,y:(60+x*7.3,97+y*7.3)
outline_pdf(OUTLINE,fn)
for i,(x,y) in enumerate(HOLES,1):
 X,Y=fn(x,y);P.circle(X,Y,7.48,stroke=1,fill=0);txt(X-7,Y+10,'H'+str(i),8)
X,Y=fn(11,31.5);P.setFillColor('#FFFFFF');P.roundRect(X,Y,20*7.3,6*7.3,3*7.3,stroke=1,fill=1)
X,Y=fn(19,12);rect(X,Y,4*7.3,4*7.3,'#93D0C4')
txt(61,413,'俯视：从 PCB 顶面看穿至底座，非镜像',12);txt(61,435,'XY 原点见外轮廓左下角；全长 42.00 × 40.00',11)
X,Y=fn(0,0);txt(X-12,Y-19,'O',10);txt(60,64,'X = KiCad X − 100；Y = 114 − KiCad Y',11)
for i,s in enumerate(['A　外形与特征（基准：左 / 下外边）','铝合金 6061-T6；底面 Z = −6.00，板下大面 Z = 0。','边缺口：左右各深 8.00，高 15.00，Y = 7.00 至 22.00。','J3 通槽：两端 R3，圆心 (14,34.5)、(28,34.5)。','H1–H4：X = 3.60 / 38.40，Y = 4.00 / 35.40。','4 × M2.5 × 0.45 通牙；STEP/DXF 只画底孔 Ø2.05。','凸台：4.00 × 4.00，中心 (21.00,14.00)，Z = +1.220 ±0.010。','非关键轮廓设计公差 ±0.10，孔位设计公差 ±0.05。','B　剖面与限位（示意，Z 向不按比例）']):
 txt(405,460-23*i,s,13 if i in (0,8) else 10.5)
rect(435,137,335,37,'#C7D7DB');rect(589,174,31,27,'#C7D7DB');rect(589,201,31,11,'#8ED1BF')
rect(455,174,24,38,'#E2C89C');rect(731,174,24,38,'#E2C89C');rect(430,212,345,9,'#497D64')
txt(437,225,'PCB 背面标称 +2.000，绝缘限位垫支撑',11)
txt(405,109,'凸台与板底名义间隙 0.780；TIM 自由厚 1.016。底面及凸台去毛刺。',10.5)
txt(405,87,'安装前必须量板翘、压夹、突出脚和垫片；未经量测不得出加工签核。',10.5)
txt(405,65,'独立外部散热器接底面。不得把这块裸铝板等同指定热阻散热器。',10.5)
P.showPage();header('热替身试验件  /  四线加热与测温','HD-01  ·  2 / 2')
fn=lambda x,y:(64+x*100,120+y*100)
rect(*fn(0,0),250,250,'#EDF2ED')
for i in range(7):
 yy=.47+i*.255
 line(*fn(.53,yy),*fn(1.97,yy),'#006B7D',9)
 if i!=6:
  xx=1.97 if i%2==0 else .53;r=.255/2
  X,Y=fn(xx-r,yy);P.setStrokeColor('#006B7D');P.setLineWidth(9);P.arc(X,Y,X+2*r*100,Y+2*r*100, startAng=-90 if i%2==0 else 90, extent=180)
rect(*fn(.12,.26),41,42,'#D2B177');rect(*fn(1.97,1.79),41,42,'#D2B177');txt(78,153,'I+  V+',9);txt(261,317,'V−  I−',9)
txt(64,404,'绝缘陶瓷顶面：薄膜发热区与 Kelvin 双焊点',13)
txt(64,90,'陶瓷 2.50 × 2.50 × 0.25；背面无金属。',11)
for i,s in enumerate(['C　顶层掩膜与装配定义','NiCr 膜：厚 2 µm、线宽 0.100、节距 0.255，7 段直线。','两端各 1 个独立大焊盘，每个各接电流线、取样线。','背面中心对齐 EP，以薄、绝缘、已表征的界面层接触。','热电偶位于陶瓷顶面非走线区；细线走向、位置拍照存档。','D　先标定，再注热','仅用牺牲板，U1 留空，板本身不加偏置；独立低压限流电源。','记录线端 I 与焊盘 V，P = IV；不能拿面板显示作芯片功率。','用标定载体先界定旁路漏热、结温代理误差与接触热阻。','先试 0.30 W，再试 0.65 / 0.90 W；未证明额定不得升档。','热替身通过不等于已验证真实封装焊接、U1 温度或电气保护。','加工前须确认薄膜供应商的功率密度、贴装及绝缘工艺。']):
 txt(357,456-i*28,s,13 if i in (0,5) else 10.5)
P.showPage();P.save()
