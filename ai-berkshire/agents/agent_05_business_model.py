#!/usr/bin/env python3
"""
AI-Berkshire A5 — 商业模式诊断 Agent
视角：段永平
核心问题：「这家公司赚钱容易还是辛苦？」
v2 — 支持行业分类（工程/服务型企业毛利率代理方式不同）
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_income_data, fetch_cashflow_data, fetch_balance_data
from agents.agent_06_moat import match_industry_profile

def analyze_business_model(code, name, industry=""):
    """分析商业模式质量（v2支持行业分类）"""
    
    basic = fetch_company_basic(code)
    income = fetch_income_data(code)
    cashflow = fetch_cashflow_data(code)
    balance = fetch_balance_data(code)
    
    if not any([basic, income, cashflow]):
        return {"code": code, "name": name, "error": "数据拉取失败"}
    
    # 提取关键指标
    gross_margin = None
    net_margin = None
    revenue_years = []
    profit_years = []
    operating_cf = None
    
    if income and len(income) > 0:
        latest = income[0]
        gross_margin = latest.get('gross_margin')
        net_margin = latest.get('net_margin')
        revenue_years = [r.get('revenue', 0) or 0 for r in income[:5]]
        profit_years = [p.get('profit', 0) or 0 for p in income[:5]]
    
    if cashflow and len(cashflow) > 0:
        operating_cf = cashflow[0].get('operating_cf')
        capex = cashflow[0].get('capex')
    
    # === 行业分类调整 ===
    profile_key = match_industry_profile(industry)
    # 工程/服务型企业：毛利率天花板较低，评分标准下调
    is_engineering = profile_key in ("洁净室", "工程")
    
    # 商业模式质量评分 (0-100)
    score = 50
    
    # 1. 毛利率（核心中的核心——工程型企业标准下调）
    if gross_margin is not None:
        if is_engineering:
            # 工程型：毛利率25%以上就算好
            if gross_margin >= 45: score += 25
            elif gross_margin >= 35: score += 20
            elif gross_margin >= 25: score += 12
            elif gross_margin >= 15: score += 5
            else: score -= 5
        else:
            if gross_margin >= 70: score += 25
            elif gross_margin >= 50: score += 18
            elif gross_margin >= 30: score += 10
            elif gross_margin >= 15: score += 0
            else: score -= 10
    else:
        score -= 5
    
    # 2. 净利率（同样行业调整）
    if net_margin is not None:
        if is_engineering:
            if net_margin >= 18: score += 15
            elif net_margin >= 10: score += 10
            elif net_margin >= 5: score += 5
            elif net_margin < 2: score -= 3
        else:
            if net_margin >= 25: score += 15
            elif net_margin >= 15: score += 10
            elif net_margin >= 8: score += 5
            elif net_margin < 3: score -= 5
    
    # 3. 营收增长稳定性
    if len(revenue_years) >= 3:
        rev_growth_count = sum(1 for r in revenue_years[:3] if r > 0)
        if rev_growth_count >= 2: score += 10
        elif rev_growth_count == 1: score += 2
        else: score -= 5
    
    # 4. 盈利稳定性
    if len(profit_years) >= 3:
        profit_pos_count = sum(1 for p in profit_years[:3] if p and p > 0)
        if profit_pos_count >= 3: score += 10
        elif profit_pos_count >= 2: score += 5
        else: score -= 10
    
    # 5. 现金流健康度
    if operating_cf is not None and profit_years and len(profit_years) > 0:
        latest_profit = profit_years[0]
        if latest_profit and latest_profit > 0 and operating_cf and operating_cf > 0:
            cf_ratio = operating_cf / latest_profit
            if cf_ratio >= 1.0: score += 10
            elif cf_ratio >= 0.5: score += 5
            else: score -= 5
        elif latest_profit and latest_profit > 0 and operating_cf and operating_cf <= 0:
            score -= 15
    
    # 等级判定
    if score >= 85: grade = "顶级商业模式（茅台级）"
    elif score >= 70: grade = "优秀商业模式"
    elif score >= 55: grade = "良好商业模式"
    elif score >= 40: grade = "一般商业模式，辛苦钱"
    else: grade = "低质量商业模式，高度竞争/代工型"
    
    # 定性描述
    strengths = []
    weaknesses = []
    
    if gross_margin is not None:
        threshold = 40 if is_engineering else 50
        if gross_margin >= threshold: strengths.append(f"毛利率{gross_margin:.1f}%，行业优质水平")
        elif gross_margin < 15: weaknesses.append(f"毛利率仅{gross_margin:.1f}%，可能是代工商或高度竞争")
    
    if net_margin is not None:
        if net_margin >= 15: strengths.append(f"净利率{net_margin:.1f}%，盈利能力强")
        elif net_margin < 3: weaknesses.append(f"净利率仅{net_margin:.1f}%，利润空间极薄")
    
    if operating_cf and profit_years and profit_years[0] and operating_cf > 0 and operating_cf / profit_years[0] >= 0.8:
        strengths.append("现金流匹配利润，赚的是真钱")
    elif operating_cf is not None and (not profit_years or not profit_years[0] or operating_cf <= 0):
        weaknesses.append("现金流不匹配利润，可能有应收账款隐患")
    
    return {
        "code": code,
        "name": name,
        "score": min(max(score, 0), 100),
        "grade": grade,
        "industry_profile": profile_key,
        "gross_margin": gross_margin,
        "net_margin": net_margin,
        "operating_cf_ratio": round(operating_cf / profit_years[0], 2) if operating_cf and profit_years and profit_years[0] else None,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "summary": f"商业模式评分{min(max(score,0),100)}分，等级：{grade}（行业档：{profile_key}）"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    industry = sys.argv[3] if len(sys.argv) > 3 else ""
    result = analyze_business_model(code, name, industry)
    print(json.dumps(result, ensure_ascii=False, indent=2))
