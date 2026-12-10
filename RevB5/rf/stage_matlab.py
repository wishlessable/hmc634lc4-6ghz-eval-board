"""Construct a fresh writable MATLAB replay tree from immutable release inputs."""
import argparse
import csv
import json
import shutil
from pathlib import Path

def main():
    ap=argparse.ArgumentParser()
    for arg in ("baseline","profiles","out"):
        ap.add_argument("--"+arg,type=Path,required=True)
    ap.add_argument("--check-only",action="store_true")
    a=ap.parse_args()
    a.baseline=a.baseline.resolve()
    a.profiles=a.profiles.resolve()
    a.out=a.out.resolve()
    if a.check_only:
        with (a.out/"MainBoard_MATLAB/mainboard_9cases_6GHz.csv").open(encoding="utf-8-sig") as src:
            rows=list(csv.DictReader(src))
        v=[float(r["RevB_ToU1_S11_dB"]) for r in rows]
        verdict=len(v)==9 and all(n< -20 for n in v) and abs(max(v)-(-20.0391414848228))<0.0005
        geom=json.loads((a.profiles/"rf_geometry.json").read_text(encoding="utf-8"))
        summary={"numerical_gate":verdict,"pass_count":sum(n< -20 for n in v),
                 "worst_6GHz_S11_dB":max(v),"pcb_sha256":geom["board_sha256"]}
        print(json.dumps(summary,indent=2))
        (a.out/"matlab_numerical_check.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
        return 0 if verdict else 1
    if a.out==a.baseline or a.out.is_relative_to(a.baseline) or a.out==a.profiles:
        raise ValueError("Replay output must be separate from both inputs")
    geom=json.loads((a.profiles/"rf_geometry.json").read_text(encoding="utf-8"))
    if not geom["continuous_geometry_gate"] or not geom["thru_zip_matches"]:
        raise ValueError("Geometry or THRU checksum prerequisite failed")
    a.out.mkdir(parents=True,exist_ok=False)
    use={
        "MainBoard_MATLAB":("MainBoard_RevA_launch_profile.csv",),
        "THRU/MATLAB":("thru_cross_section.m",),
        "THRU/MATLAB/launch":("build_launch_sections.m","solve_launch_network.m"),
        "THRU_TaperB/MATLAB":("taper_uniform.m","taper_materials_cache.mat"),
        "THRU_TaperC/MATLAB":("THRU_TaperC_profile.csv",),
        "THRU_TaperD_W18/MATLAB":("THRU_TaperD_W18_profile.csv",),
        "THRU_SingleEnd_W18/MATLAB":(),
    }
    for folder,files in use.items():
        (a.out/folder).mkdir(parents=True,exist_ok=True)
        for name in files:
            shutil.copyfile(a.baseline/folder/name,a.out/folder/name)
    for p in a.profiles.glob("*.csv"):
        if p.name.startswith("MainBoard_") and p.name.endswith("_profile.csv"):
            shutil.copyfile(p,a.out/"MainBoard_MATLAB"/p.name)
        elif p.name.startswith("THRU_SingleEnd_W18_") and p.name.endswith("_profile.csv"):
            shutil.copyfile(p,a.out/"THRU_SingleEnd_W18/MATLAB"/p.name)
    original=(a.baseline/"MainBoard_MATLAB/verify_revb4_full_copper.m").read_text(encoding="utf-8-sig")
    # Only revise the wrapper name/labels, not numerical operations or thresholds.
    text=(original.replace("function verify_revb4_full_copper","function verify_revb_full_copper",1)
          .replace("Rev B4","Rev B5").replace("RevB4_FullCopper_Verification","RevB5_FullCopper_Verification")
          .replace("Rev B HMC634LC4 main board","Rev B5 HMC634LC4 main board"))
    (a.out/"MainBoard_MATLAB/verify_revb_full_copper.m").write_text(text,encoding="utf-8")
    print("MATLAB replay staged but not executed")
    return 0
if __name__=="__main__":
    raise SystemExit(main())
