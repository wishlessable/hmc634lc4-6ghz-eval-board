"""Rev B5 3a, push-pull TLV1831 + external high-Z-state pulldown; isolated, non-destructive."""
import sys,os,ctypes.util,tempfile,shutil,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
_temp=None
_b=None
def initialize(repo=None):
    global _temp,_b
    if _b is not None:return _b
    origin=Path(repo)/'Bias_Simulation' if repo else HERE/'reference'
    _temp=tempfile.TemporaryDirectory(prefix='b5sim_'); src=Path(_temp.name)/'Bias_Simulation';src.mkdir()
    (src.parent/'RevB4_Verification').mkdir()
    for nm in ('run_revb3_bias_sim.py','run_revb4_bias_sim.py','models_revb3.lib'):shutil.copyfile(origin/nm,src/nm)
    if os.name!='nt':
        f=src/'run_revb3_bias_sim.py'; s=f.read_text(encoding='utf8'); p=s.index('        dll_path = find_ngspice_dll()',s.index('class NgSpiceEngine:')); q=s.index('        self.logs =',p)
        lib=ctypes.util.find_library('ngspice')
        if not lib:raise RuntimeError('Linux: install libngspice0')
        f.write_text(s[:p]+f'        self.ng = ctypes.CDLL({lib!r})\n'+s[q:],encoding='utf8')
    sys.path.insert(0,str(src))
    import run_revb4_bias_sim as mod
    _b=mod;_b._original_build=mod.build
    return mod
def edit(s,old,new):
    if s.count(old)!=1:raise AssertionError('Unexpected B4 netlist: '+old)
    return s.replace(old,new)
def make(b,title,vdd,vgg,analysis,load,vto,pa=80,pb=80,pu=80,ro=100,leak=0,por_v=1.9,r27=2200,r29=2200,u7vos=.003,u7iib=-5e-9,u7tpd=130e-9,**kw):
    params=dict(r19=20000,r20=30000,r15=22000,r16=100000,c17_val=22e-9);params.update(kw)
    s=b._original_build(title,vdd,vgg,analysis,load,vto,pa,pb,**params)
    s=edit(s,'R27 arm 0 2.2k',f'R27 arm 0 {r27:g}')
    s=edit(s,'TPOR=80u RO=80',f'TPOR=80u RO={ro:g}')
    s=edit(s,'(V(vcc,vee)-1.9)',f'(V(vcc,vee)-{por_v:g})')
    s=edit(s,'Xu5b v_mid_ref v_msns vdd_bus 0 u5b_out LM358B_CH','Xu5b 0 u5b_out vdd_bus 0 u5b_out LM358B_CH')
    s=edit(s,'D5 en_start u5b_out D_BAT54WS',f'''* U5B follower, original D5 removed; U7 pin1=BIAS_DRV = u7_out.
Xu7 v_mid_ref v_msns vdd_bus 0 u7_out TLV1832_B4 TPOR={pu*1e-6:g} TPD={u7tpd:g} VOS={u7vos:g} IIB={u7iib:g}
R29 u7_out 0 {r29:g}
D13 en_start u7_out D_BAT54WS
C24 vdd_bus 0 100n
B_D7_added v_msns 0 I={{{leak:g}u*tanh(max(V(v_msns),0)/.05)}}
''')
    s=edit(s,'Mq2 tp1 vgate_q2 vdd_bus','VQ2sense q2_drain tp1 0\nMq2 q2_drain vgate_q2 vdd_bus')
    return s
