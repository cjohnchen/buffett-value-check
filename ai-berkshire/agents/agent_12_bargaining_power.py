#!/usr/bin/env python3
"""
AI-Berkshire A12 — 上下游议价力 Agent（段永平视角）
核心：「产业链位置的话语权」
用财务指标做代理：毛利率(议价力)、应收账款占比(被下游压款)、应付账款(压上游款)
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.emmx_bridge import fetch_income_data_emmx, fetch_balance_data_emmx

def analyze_bargaining_power(code, name):
    """分析上下游议价力"""
    
    income = fetch_income_data_emmx(code)
    balance = fetch_balance_data_emmx(code)
    
    score = 50
    
    up_signals = []   # 对上游（供应商）的话语权
    down_signals = []  # 对下游（客户）的话语权
    
    # 维度1：毛利率 = 议价力+品牌力
    if income and len(income) > 0:
        gm = income[0].get('gross_margin')
        if gm is not None:
            if gm >= 60:
                score += 20
                up_signals.append(f"✓ 毛利率{gm:.1f}%，对下游议价力极强")
            elif gm >= 40:
                score += 12
                up_signals.append(f"✓ 毛利率{gm:.1f}%，有议价空间")
            elif gm >= 25:
                score += 5
                down_signals.append(f"毛利率{gm:.1f}%，议价力一般")
            elif gm >= 15:
                score -= 5
                down_signals.append(f"⚠ 毛利率{gm:.1f}%，议价力弱")
            else:
                score -= 10
                down_signals.append(f"❌ 毛利率仅{gm:.1f}%，无议价权")
    
    # 维度2：应收账款vs应付账款（可精确判断时用emmx拉应付账款）
    if balance and len(balance) > 0:
        ar = balance[0].get('accounts_receivable')
        ap = balance[0].get('accounts_payable')
        revenue = income[0].get('revenue') if income else None
        
        if ar is not None and revenue and revenue > 0:
            ar_ratio = ar / revenue * 100
            if ar_ratio > 50:
                score -= 15
                down_signals.append(f"❌ 应收账款占营收{ar_ratio:.0f}%，被下游严重压款")
            elif ar_ratio > 30:
                score -= 5
                down_signals.append(f"⚠ 应收占营收{ar_ratio:.0f}%，回款压力大")
            elif ar_ratio < 10:
                down_signals.append(f"✓ 应收占营收{ar_ratio:.0f}%，无回款压力")
                score += 10
        
        if ap is not None and ar is not None and ar > 0 and ap > 0:
            if ap > ar * 1.5:
                up_signals.append(f"✓ 应付{ap}亿 > 应收{ar}亿，对上游有话语权（占用供应商资金）")
                score += 10
            elif ap < ar * 0.7:
                up_signals.append(f"⚠ 应付{ap}亿 < 应收{ar}亿，被上下游双向挤压")
                score -= 5
    
    # 净利率判断
    if income and len(income) > 0:
        nm = income[0].get('net_margin')
        if nm is not None and nm >= 15:
            score += 10
    
    ts = min(max(score, 0), 100)
    if ts >= 75:
        grade = "强议价力（茅台级）"
    elif ts >= 60:
        grade = "较好议价力"
    elif ts >= 45:
        grade = "一般议价力"
    elif ts >= 30:
        grade = "弱议价力"
    else:
        grade = "无议价力（代工型）"
    
    return {
        "code": code,
        "name": name,
        "score": ts,
        "grade": grade,
        "upstream_signals": up_signals,
        "downstream_signals": down_signals,
        "summary": f"上下游议价力评分{ts}/100，{grade}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else "300576"
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_bargaining_power(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
