"""Conservative terminal-voltage limits for powered, settled, single external supply/wiring faults.
For active-state R3/R21 assumptions see enclosed engineering note; not an independent-fault or release cert.
"""
from verify_dc import *
def run(out):
 powers=list(csv.DictReader((out/'resistor_max.csv').open(encoding='utf-8-sig')))
 # Independent, simultaneous signed extremes; do not assume observed typical diode drops.
 # Sets intentionally exceed any modeled rail span in named single-fault combinations.
 sig={
  'R1':(10.6,'Worst -10V gate; VGG_MID <=+0.60V under D6 conduction; no DC drain supply appears before 470R.'),
  'R2':(3.1,'TP3 project protection band incl 0.1V added allowance.'),
  'R3':(5.50,'Q3 may be fully on up to 5.30V bus trip; add 0.20V. In DC overvoltage Q3 is off: see all 12V-corner R3 rows. Independent stuck-on failure excluded.'),
  'R4':(11.0,'Ground vs U4 REF in the -10..+5 V bias network with 1V spare.'),
  'R5':(12-2.45,'12V supply and conservative min regulated reference 2.45V simultaneously; off/unregulated region has |VDD|<3V.'),
  'R6':(2.6,'Used below 2.6V rail, reference current confirmed.'),
  'R7':(2.6,'Used below 2.6V rail, reference current confirmed.'),
  'R8':(2.6,'Reference divider only.'),'R9':(2.6,'Reference divider only.'),
  'R10':(12.0,'Full bus without divider credit.'),'R11':(12.0,'Full bus without divider credit.'),
  'R12':(16.0,'Input op-amp circuit rail span 12V drain supply plus 4V bias reserve.'),
  'R13':(16.0,'Input op-amp circuit rail span 12V drain supply plus 4V bias reserve.'),
  'R14':(12.0,'Negative bias divider with -10 V gate input and 2V spare.'),
  'R15':(12.0,'Full 12V applied.'),'R16':(12.0,'Full 12V applied.'),
  'R17':(12.0,'Full 12V applied.'),'R18':(2.6,'Derived from V_REF via R6; Q5 drain can only sink.'),
  'R19':(4.0,'V_REF <2.6V versus V_MSNS >-0.3V; 4V generous.'),
  'R20':(14.0,'Input -10V versus sense clamp/2.6V reference; 14V generous.'),
  'R21':(1.1,'R15 (>=21.68k) limits steady control-drive at 12V to 0.554mA. Add 0.5mA reverse leakage allowance from other sources; multiply by <=1.015k. Not dynamic capacitor discharge.'),
  'R22':(12.0,'Full rail voltage bound; does not rely on Z1 clamp characteristics.'),
  'R23':(8.0,'Pump negative output about -4.7V vs TP3 up to 0 V; 8V generous.'),
  'R24':(12.0,'Full rail voltage bound, no Zener credit.'),
  'R25':(12.0,'Full rail voltage bound, no Zener credit.'),
  'R26':(.001,'Series DC capacitor ideal open in model. Allow 1mA capacitor leakage*~1 ohm (~1mV), not ripple/transient loss.'),
  'R27':(12.0,'Full +12V, no comparator output drop.'),
  'R29':(12.0,'Full +12V, no comparator output drop.')}
 nom=[0,470,1e4,2200,1e4,2200,2e4,56e3,1e5,1e5,11e3,1e4,2e5,2e5,43e3,22e3,1e5,47e3,3600,2e4,3e4,1e3,1e3,1e5,1e5,1e5,1,2200,0,2200]
 assert {r['part'] for r in powers}==sig.keys()
 rows=[]
 for r in powers:
    ref=r['part'];i=int(ref[1:]); dv,reason=sig[ref]
    tol,tcr=(.001,25e-6) if i in (6,7,12,13) else ((.0005,10e-6) if i in (10,11) else (.01,200e-6 if i==26 else 100e-6))
    low=nom[i]*(1-tol-45*tcr);p=1000*dv**2/low;rt=float(r['rated_mW']);frac=p/rt
    rows.append(dict(part=ref,min_R_0to70_ohm=low,rated_mW=rt,abs_dV_guard_V=dv,P_guard_mW=p,P_guard_percent=100*frac,sampled_max_mW=r['power_mW'],sampled_max_percent=r['fraction_percent'],bound_assumptions=reason,check=gate(100*frac<=40 and p>=float(r['power_mW'])-1e-9)))
 csvout(out/'power_envelope.csv',rows)
 return int(any(r['check']=='FAIL' for r in rows))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=HERE/'results');sys.exit(run(parser.parse_args().out))
