"""Plot archived former B5-ENG and current B5 numeric model traces; no hardware data."""
import argparse,csv,gzip,json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

def read(path, t, v, start):
    f=gzip.open(path,"rt",encoding="utf-8",newline="") if path.suffix==".gz" else path.open(encoding="utf-8",newline="")
    with f:
        r=list(csv.DictReader(f))
    return np.array([(float(x[t])-start,float(x[v])) for x in r])
def main():
    a=argparse.ArgumentParser()
    for n in ("old","new","out"):a.add_argument("--"+n,type=Path,required=True)
    a=a.parse_args()
    pair=[(read(a.old,"time_s","TP1_V",.00804),"B5-ENG · TLV1821, 100 nF","#9b4329"),
          (read(a.new,"time","v(tp1)",.00804),"Rev B5 · TLV1831 + R29/D13, 22 nF","#167481")]
    plt.rcParams.update({"font.family":"DejaVu Sans","axes.spines.top":False,"axes.spines.right":False})
    fig, ax=plt.subplots(figsize=(9.1,4.8))
    fig.patch.set_facecolor("#f4f7fa");ax.set_facecolor("#f4f7fa")
    fig.subplots_adjust(left=.10,right=.96,top=.75,bottom=.17)
    fig.text(.10,.915,"Bias loss + 20 µs brownout to 1.0 V",fontsize=18,weight="bold",color="#183743")
    fig.text(.10,.858,"27 Ω dummy load, 70 °C   |   archived circuit models only",fontsize=11,color="#415564")
    for R,label,color in pair:
        sel=(R[:,0]>=-.12e-3)&(R[:,0]<=.65e-3)
        ax.plot(R[sel,0]*1000,R[sel,1],color=color,label=label,lw=2.2)
    ax.axvline(0,ls=":",color="#566873")
    ax.text(.003,5.32,"Supply begins to recover",fontsize=9,color="#566873")
    ax.axhline(.5,ls=":",color="#79909c")
    ax.annotate("Earlier model re-energizes",xy=(.029,4.94),xytext=(.170,4.54),color="#9b4329",
                arrowprops={"arrowstyle":"->","color":"#9b4329"},fontsize=10)
    ax.set(xlim=(-.12,.65),ylim=(-.15,5.65),xlabel="Time relative to start of supply recovery (ms)",ylabel="TP1 (V)")
    ax.legend(loc="upper right",frameon=False,fontsize=9.5)
    ax.grid(axis="y",alpha=.25)
    fig.text(.10,.045,"Two different design models, not a single-variable experiment. No physical board was measured.",fontsize=8.5,color="#415564")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(a.out,dpi=175)
if __name__=="__main__":main()
