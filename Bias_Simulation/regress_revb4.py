"""Apply the 21 original bench scenarios to the B4 netlist; record original criteria verbatim."""
import csv
from pathlib import Path
import run_revb4_bias_sim as b4

base=b4.base
out=b4.OUT/"legacy_regression"
out.mkdir(parents=True,exist_ok=True)
original=base.build_revb3_netlist
def b4_from_b3(title,vdd_src_lines,vgg_src_lines,analysis_cmd,load_mode="dummy27",**params):
    # The B4 topology builder calls the archived B3 builder as its template.
    base.build_revb3_netlist=original
    try:
        return b4.build(title,vdd_src_lines,vgg_src_lines,analysis_cmd,load_mode,1.8,80,80,**params)
    finally:
        base.build_revb3_netlist=b4_from_b3

if __name__=="__main__":
    base.build_revb3_netlist=b4_from_b3
    base.SIM_DIR=out
    base.WF_DIR=out/"waveforms"
    base.WF_DIR.mkdir(exist_ok=True)
    base.run_partE_transients(b4.ENGINE)
    with (out/"transient_summary.csv").open(encoding="utf-8-sig") as f:
        rows=list(csv.reader(f))[1:]
    if len(rows)!=21 or any(row[-1]!="PASS" for row in rows):
        raise SystemExit("Original criteria require review. See transient_summary.csv")
