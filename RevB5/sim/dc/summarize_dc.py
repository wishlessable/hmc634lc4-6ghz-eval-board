"""Emit a concise, machine computed gate table; preserve counterexample/control scopes."""
from verify_dc import *
def main():
 def load(n):return list(csv.DictReader((HERE/'results'/(n+'.csv')).open(encoding='utf-8-sig')))
 s=load('steady');g=load('checks');o=load('ovp');mx=load('resistor_max');ev=load('power_envelope');tp=load('tp3_delta')
 def vals(rs,col,fn):return fn(float(r[col]) for r in rs)
 r=[[c['case'],float(c['I_non_U1_mA'])] for c in s if c['case'].endswith('run_nom')]
 g1=[c for c in g if c['group']=='reference' and c['verdict']!='NOT_POWERED']
 neg25=[c for c in s if c['case']=='T0_poweroff_preset_-10'][0]
 no=[c for c in s if c['mode']=='RESIDUAL_100K' and ('gate_plus5' in c['case'] or 'gate_open' in c['case'])]
 test27=[c for c in s if c['load']=='dummy27' and c['VGG_source_V'] in ('5','OPEN_100Mohm')]
 peak=lambda rs,col:max(rs,key=lambda c:float(c[col]))
 def pl(c,v):return f"{c['part']} {float(c[v]):.5f}%"
 r1=[c for c in s if 'gate_minus10_refguard' in c['case'] and c['temp_C']=='0']
 worstref=min(g1,key=lambda c:float(c['actual']))
 nominal=[c for c in s if c['case'].endswith('run_nom')]
 u7neg=[c for c in s if c['VDD_source_V']=='0' and c['VGG_source_V'] not in ('5','OPEN_100Mohm')]
 old=[c for c in load('ovp_design_study') if c['variant']=='both_original']
 def obs(rs,col):return f"{vals(rs,col,min):.8g}..{vals(rs,col,max):.8g}"
 print(f"""# Rev B5 DC 判读表（本表由 results/*.csv 生成）
    
| 项目 | 模型实算 | 判据与边界 |
|---|---|---|
| 条件组 | {len(s)} 组，{len(mx)} 只独立物理电阻；每组列出每只电阻 | 含三组明确标记为非生产 BOM 的隔离对照、9 组高阻诊断；脚本不把诊断记作硬件 PASS |
| 额定占比首位 | 模型 {pl(peak(mx,'fraction_percent'),'fraction_percent')}；保守端压 {pl(peak(ev,'P_guard_percent'),'P_guard_percent')} | ≤40%；功耗不等于实际温升 |
| R27 / R29 | 满 12V 各 {float([i for i in ev if i['part']=='R27'][0]['P_guard_mW']):.5f} mW | 不扣输出压降；2.2k、0.25W |
| R1 / R22 | 原变量名/阻值不变；额定0.75/0.50W，最高模拟 {', '.join(pl([z for z in mx if z['part']==p][0],'fraction_percent') for p in ('R1','R22'))} | 见断线/失配并发选定角点；不宣称所有器件组合穷举 |
| R10 / R11 | {', '.join(pl([z for z in mx if z['part']==p][0],'fraction_percent') for p in ('R10','R11'))} | 实装 100mW YAGEO RT W / B 档，0.05%、10ppm/K |
| DC OVP @VDD_BUS | 解析 {obs(o,'analytical_V')} V；全板输入交点 {obs(o,'full_deck_input_cross_V')} V；输出半幅 {obs(o,'full_deck_output_half_V')} V | 全部 5.20–5.30V；旧宽分压容差负控的全板输入最高 {vals(old,'full_input_cross_V',max):.6f}V |
| U3 阴极 | 0°C/4.85V/−10V 定向无负载/27Ω {', '.join(f"{float(c['U3_IK_mA']):.6f}" for c in r1)} mA；所有有效电源组最低 {float(worstref['actual']):.6f} mA（{worstref['case']}） | >0.5mA；反接或失电不要求参考工作 |
| U1/DUMMY 不耗流时 Iq | J3.1=5.000V、J3.3=−1.35V（先深负偏），0/25/70°C：{', '.join(f'{x[1]:.6f}' for x in r)} mA | 100k数值夹具支路已扣；模型不构成实板 Iq 下界 |
| U6.EN 正常导通 | {obs(nominal,'U6_EN_V')} V | 低于 VIL=0.4V；显示为 0.00V，不等于证明全机频谱无噪声 |
| 分压加载 | 相对仅把 20/30k 改回 100/150k 的控制，TP3 偏移 {obs(tp,'B5_minus_control_mV')} mV | 同一命令，并非 B4/B5 整板总差 |
| VDD=0 的负偏预接 | 所有预接及强化组 V_MSNS 最低 {vals(u7neg,'V_MSNS_V',min):.6f}V，最强模型 D7 正向电流 {vals(u7neg,'D7_AtoK_uA',max):.4f} µA | 全部≥−0.30V；0°C 下部分超出−0.20V额定共模外延，供电并不有效，输入保护/回灌必须测 |
| 栅 +5 / 真开路，27Ω | 最高 TP1={vals(test27,'TP1_V',max):.9g}V；TP3 为 {obs(test27,'TP3_V')}V | 报告未取整；不可声称数学上恰为零。负偏−10V另见 checks |
| 近开路100k额外诊断 | 断线或+5V后一秒残压约 {obs(no,'TP1_V')} V | 此为储能缓慢放电，不替代原 27Ω 回归，也不自动构成 Q2 复通 |
| 迟稳诊断 | 全部适用工况最后10%最大漂移 {max(float(v['delta_last_10pct_V']) for v in s if v['mode']!='RESIDUAL_100K'):.5g}V | 限1mV；前一版 120ms 窗尚未判稳，详见每行最大漂移节点与 108–120ms 列 |
    
直流硬件无一项被标为已实测。无片回板仍要复测供电无效期间的箝位、漏电、热裕量、失电时序、残压与两支路电流。
""")
if __name__=='__main__':main()
