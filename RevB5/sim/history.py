"""Run preserved old criteria on the prescribed B5: emits exact archived harness results."""
import sys,csv,shutil
from pathlib import Path
from model_b5 import initialize,make,HERE
def run(suite,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);b=initialize()
    if suite=='b4':
        b.build=lambda title,vdd,vgg,analysis,load,vto,por_a,por_b,**kw:make(b,title,vdd,vgg,analysis,load,vto,por_a,por_b,80,**kw)
        try:b.run()
        except SystemExit:pass
        src=b.OUT/'bias_corners.csv';n=33
    else:
        base=b.base; original=base.build_revb3_netlist
        def substit(title,vdd_src_lines,vgg_src_lines,analysis_cmd,load_mode='dummy27',**params):
            base.build_revb3_netlist=original
            try:return make(b,title,vdd_src_lines,vgg_src_lines,analysis_cmd,load_mode,1.8,80,80,80,**params)
            finally:base.build_revb3_netlist=substit
        base.build_revb3_netlist=substit
        target=b.OUT/'b3';target.mkdir();base.SIM_DIR=target;base.WF_DIR=target/'waveforms';base.WF_DIR.mkdir()
        base.run_partE_transients(b.ENGINE);src=target/'transient_summary.csv';n=21
    shutil.copyfile(src,out/f'historical_{suite}.csv')
    rows=list(csv.reader(src.open(encoding='utf-8-sig')))[1:]
    return len(rows)==n and all(r[-1]=='PASS' for r in rows)
if __name__=='__main__':sys.exit(not run(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else HERE/'evidence'))
