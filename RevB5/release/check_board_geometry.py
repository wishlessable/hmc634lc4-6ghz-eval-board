"""Independent as-drawn board edge / courtyard / mounting and RF boundary evidence."""
import argparse,json,math
from pathlib import Path
import pcbnew as k

def xy(p):return (p.x/1e6,p.y/1e6)
def segdist(q,a,b):
    v=b[0]-a[0],b[1]-a[1];w=q[0]-a[0],q[1]-a[1]
    n=v[0]**2+v[1]**2
    t=min(1.,max(0.,(v[0]*w[0]+v[1]*w[1])/n)) if n else 0.
    return math.hypot(w[0]-t*v[0],w[1]-t*v[1])
def main():
    ap=argparse.ArgumentParser()
    for n in ("pcb","baseline","out"):ap.add_argument("--"+n,type=Path,required=True)
    o=ap.parse_args()
    b=k.LoadBoard(str(o.pcb));old=k.LoadBoard(str(o.baseline))
    edge=[e for e in b.GetDrawings() if e.GetLayer()==k.Edge_Cuts]
    if len(edge)!=1 or edge[0].GetShape()!=k.SHAPE_T_RECT:raise ValueError("Expected one straight-milled rectangle")
    ex,ey=zip(xy(edge[0].GetStart()),xy(edge[0].GetEnd()))
    x0,x1=min(ex),max(ex);y0,y1=min(ey),max(ey)
    def rect_dist(xa,ya,xb,yb):return min(xa-x0,ya-y0,x1-xb,y1-yb)
    fps={f.GetReference():f for f in b.GetFootprints()}
    hoses={name:xy(fps[name].GetPosition()) for name in ("H1","H2","H3","H4")}
    exc={"J1","J2"}
    cyc={};hd={h:{} for h in hoses};pads={};via_distance={};intruders=[];missing=[]
    for ref,f in fps.items():
        if ref in hoses:continue
        lines=[];circles=[]
        for item in f.GraphicalItems():
            if item.GetLayer()!=k.F_CrtYd or not isinstance(item,k.PCB_SHAPE):continue
            a,bp=xy(item.GetStart()),xy(item.GetEnd());w=item.GetWidth()/2e6
            if item.GetShape()==k.SHAPE_T_SEGMENT:lines.append((a,bp,w))
            elif item.GetShape()==k.SHAPE_T_RECT:
                pts=[a,(a[0],bp[1]),bp,(bp[0],a[1])]
                lines.extend((u,v,w) for u,v in zip(pts,pts[1:]+pts[:1]))
            elif item.GetShape()==k.SHAPE_T_CIRCLE:circles.append((a,item.GetRadius()/1e6,w))
            else:raise ValueError(f"Unknown courtyard shape: {ref} {item.GetShapeStr()}")
        if not (lines or circles):
            missing.append(ref)
        else:
            cyc[ref]=min([rect_dist(min(a[0],z[0])-w,min(a[1],z[1])-w,max(a[0],z[0])+w,max(a[1],z[1])+w)
                         for a,z,w in lines]+[rect_dist(x-r-w,y-r-w,x+r+w,y+r+w) for (x,y),r,w in circles])
            for h,q in hoses.items(): hd[h][ref]=min([segdist(q,a,z)-w for a,z,w in lines]
                           +[abs(math.dist(q,a)-r)-w for a,r,w in circles])
        for pd in f.Pads():
            if not pd.GetNetname() or pd.GetNetname()=="GND":continue
            if not pd.IsOnLayer(k.F_Cu):continue
            box=pd.GetBoundingBox()
            ap1,ap2=xy(box.GetOrigin()),xy(box.GetEnd())
            pads[f"{ref}.{pd.GetNumber()}"]=rect_dist(*ap1,*ap2)
    for t in b.GetTracks():
        if not isinstance(t,k.PCB_VIA):continue
        x,y=xy(t.GetPosition());w=max(t.GetWidth(l) for l in (k.F_Cu,k.In1_Cu,k.In2_Cu,k.B_Cu))/2e6
        n=t.GetNetname()
        if n=="GND":continue
        via_distance[f"{x:.6f},{y:.6f}:{n}"]=rect_dist(x-w,y-w,x+w,y+w)
        if 23.5-1e-6<=y-y0<=28.0+1e-6:intruders.append([x,y,n])
    def pick(d):return {"ref":min(d,key=d.get),"mm":min(d.values())} if d else None
    def f_sig(fp):
        return [(pd.GetNumber(),xy(pd.GetPosition()),xy(pd.GetSize()),pd.GetShape(),str(pd.GetNetname()))
                for pd in sorted(fp.Pads(),key=lambda p:(p.GetNumber(),xy(p.GetPosition())))]
    unchanged={r: f_sig(fps[r])==f_sig(old.FindFootprintByReference(r)) for r in sorted(exc)}
    hc={h:pick(ds) for h,ds in hd.items()}
    selected={r:hd["H3"].get(r) for r in ["D12","D13","R27","R29","Q3","U7"]}
    pc={r:v for r,v in pads.items() if r.split(".")[0] not in exc}
    cc={r:v for r,v in cyc.items() if r not in exc}
    nonbottom=not any(f.GetLayer()==k.B_Cu for f in fps.values())
    bottomtracks=sum(1 for t in b.GetTracks() if not isinstance(t,k.PCB_VIA) and t.GetLayer()==k.B_Cu)
    through_unchanged=all(unchanged.values())
    result={"board_mm":[x1-x0,y1-y0],"nearest_H1_H4":hc,"selected_H3_mm":selected,
            "edge_clearance":{"nonexcepted_courtyard":pick(cc),"nonexcepted_signal_pad":pick(pc),"non_GND_via_ring":pick(via_distance)},
            "edge_violations":{"courtyards":{r:v for r,v in cc.items() if v<.30-1e-6},
                               "signal_pads":{r:v for r,v in pc.items() if v<.35-1e-6},
                               "non_ground_vias":{r:v for r,v in via_distance.items() if v<.35-1e-6}},
            "J1_J2_courtyard_edge_mm":{r:cyc[r] for r in sorted(exc)},"J1_J2_pad_layout_locked":unchanged,
            "courtyard_unavailable_refs":missing,"RF_non_ground_vias":intruders,
            "B_Cu_non_via_tracks":bottomtracks,"zero_bottom_components":nonbottom}
    # Missing courtyard here is reported as CAD no-data; bare test pads/fiducials have no component body.
    unattributed=[r for r in missing if not r.startswith(("TP","FID"))]
    result["pass_except_documented_H3_fastener_range"]= (
        abs(x1-x0-42)<1e-6 and abs(y1-y0-40)<1e-6 and through_unchanged
        and not any(result["edge_violations"].values()) and not intruders and bottomtracks==0
        and nonbottom and not unattributed
        and all(v is not None and v>=3.0-1e-6 for v in selected.values()))
    o.out.parent.mkdir(parents=True,exist_ok=True)
    o.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["pass_except_documented_H3_fastener_range"] else 1
if __name__=="__main__":raise SystemExit(main())
