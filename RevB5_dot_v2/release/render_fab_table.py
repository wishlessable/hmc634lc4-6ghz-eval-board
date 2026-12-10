"""Render the new Rev B5 manufacturing table from source text (Pillow)."""
import argparse
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,PngImagePlugin

TITLE="HMC634LC4 6 GHz 评估板  |  Rev B5"
ROWS=[
("01  控阻范围与板边锁定",[
"单端 GCPW：50 Ω ±10%，L1 (F.Cu) 信号，L2 (In1.Cu) 参考。",
"盖绿油均匀段 W = 0.306 mm，S = 0.200 mm；只允许补偿均匀段并回传 W/S 与 TDR。",
"主板：从左成品边定义 X，均匀段 X = 6.700–17.8688 / 24.1312–35.300 mm；",
"THRU：中心均匀段 X = 6.700–35.300 mm；配套 THRU 包保持原版字节不变。",
"锁定窄颈 W = 0.180 / flat = 0.720，裸铜 W = 0.325 mm；两端对称、均禁改。",
"J1/J2：Samtec 292-J-P-EP-ST-EL-01，压接铜有意到直铣边，不得削铜或移开窗。"]),
("02  嘉立创叠层与成品",[
"42.00 × 40.00 mm（按铣边线中心）；JLC04161H-7628 (Standard)，四层 FR-4。",
"1.6 mm 档（标称 1.59 mm ±10%）；外层 1 oz、内层 0.5 oz；绿油、白字、沉金 ENIG。",
"L1–L2 与 L3–L4：7628 ×1 (RC 49%)，0.2104 mm，Dk 4.4；芯板：1.0650 mm，Dk 4.6。",
"保持 L2 地和 L4 平整散热面；U1 底部保留 5.2 × 5.2 mm B.Mask 沉金开窗。",
"RF 压接区禁止 V 割、邮票孔、拼板连接点、字符或板号；直铣去毛刺不得伤金面。"]),
("03  POFV / 必须保持开通的孔",[
"主板 29 必填 POFV：U1 下 9 × Ø0.30 mm，J1/J2 压接窗口内 20 × Ø0.25 mm。",
"其余 Ø0.25 mm 过孔全板一并非导电树脂填孔，双面磨平并电镀盖铜。",
"保持开通：J1/J2 固定孔 4 × Ø2.0574 mm、J3 端子孔 3 × Ø1.30 mm、",
"H1–H4 Ø2.70 mm NPTH；准确钻孔表见同包 FAB_NOTES.txt / PTH.drl / NPTH.drl。",
"J1/J2 原结构为唯一板边特例；其他 courtyard ≥0.30 mm，信号/控制铜边净空 ≥0.35 mm。"])]
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--font",type=Path,required=True,help="CJK-capable font; e.g. NotoSansCJK-Regular.ttc")
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    img=Image.new("RGB",(1850,1190),"#edf3f7")
    d=ImageDraw.Draw(img)
    fonts={n:ImageFont.truetype(str(a.font),n) for n in (23,26,30,49)}
    def put(x,y,s,n=26,c="#192d3b"):
        if d.textlength(s,font=fonts[n])>img.width-x-50:
            raise ValueError("Text exceeds page width: "+s)
        d.text((x,y),s,font=fonts[n],fill=c)
    d.rectangle((0,0,1850,153),fill="#10374c")
    put(54,23,TITLE,49,"white")
    put(55,105,"嘉立创阻抗与工艺确认表  /  6 GHz Grounded Coplanar Waveguide  /  2026-12-10",23,"#c7ddec")
    y=182
    for head,rows in ROWS:
        h=72+43*len(rows)
        d.rounded_rectangle((31,y,1818,y+h),12,fill="white",outline="#cadce6",width=2)
        put(60,y+12,head,30,"#14627b")
        for i,row in enumerate(rows):
            put(60,y+64+43*i,row)
        y+=h+14
    put(55,1128,"工程确认须同时核对 Gerber、钻孔与 FAB_NOTES。阶段放行以签核记录为准；禁止据此直接带片首启。",23,"#8a341d")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    meta=PngImagePlugin.PngInfo()
    meta.add_text("Title","HMC634LC4 6 GHz Eval Board Rev B5 - IMPEDANCE AND FAB TABLE")
    img.save(a.out,pnginfo=meta,optimize=True)
if __name__=="__main__":
    main()
