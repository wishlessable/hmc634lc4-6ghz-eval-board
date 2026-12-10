"""Small read-only ledger: detects truncated and missing transient tables."""
import argparse,csv,json
from pathlib import Path
EXPECTED={"core":30,"forced_bus":24,"normal":22,"warm":12,"warm_tight":12,"cold":128,
          "cold_tight":128,"asym":108,"asym_tight":108,"ripple_lowtrip":12,
          "historical_b4":33,"historical_b3":21,"fault_settle":30}
DIAGNOSTIC={"grayzone":12,"bounded_grayzone":13}
def pull(d,n):
    data=d/(n+".csv")
    if not data.is_file():return []
    with data.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def criteria(r,n):
    if n.startswith("historical_"):
        return list(r.values())[-1]=="PASS"
    if n=="fault_settle":
        return (r["TP3_strict_steady"]=="PASS" and
                (r["load_ohm"]!="27" or r["TP1_rounds_to_0p000_at_1s"] in {"True","N/A"}))
    return r.get("passed")=="True"
def main():
    a=argparse.ArgumentParser();a.add_argument("evidence",type=Path);a.add_argument("out",type=Path);a=a.parse_args()
    result={}
    for n,count in (EXPECTED|DIAGNOSTIC).items():
        rows=pull(a.evidence,n)
        ids=[row.get("case",str(i)) for i,row in enumerate(rows)]
        if n.startswith("historical_"):
            ids=[str(x) for x in rows]  # historical case ids repeat by design at distinct corners
        elif n=="fault_settle":
            ids=[(r["case"],r["T_C"],r["load_ohm"]) for r in rows]
        result[n]=dict(rows=len(rows),expected_rows=count,passed=sum(criteria(r,n) for r in rows),
                       failed=[r.get("case",str(i)) for i,r in enumerate(rows) if not criteria(r,n)],
                       duplicate_rows=len(rows)-len(set(ids)),
                       classification="REQUIRED_MODEL" if n in EXPECTED else "ADVERSARIAL_DIAGNOSTIC")
    hard=all(r["rows"]==r["expected_rows"]==r["passed"] and r["duplicate_rows"]==0
             for n,r in result.items() if n in EXPECTED)
    text=json.dumps({"required_models_pass":hard,"suites":result},indent=2)+"\n"
    a.out.write_text(text,encoding="utf-8")
    print(text,end="")
    return int(not hard)
if __name__=="__main__":raise SystemExit(main())
