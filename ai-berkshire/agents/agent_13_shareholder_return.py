#!/usr/bin/env python3
"""
AI-Berkshire A13 — 股东回报 Agent（巴菲特视角）
核心：「分红、回购、增发记录——管理层对股东的态度」
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data

def analyze_shareholder_return(code, name):
    """分析股东回报历史"""
    
    basic = fetch_company_basic(code)
    val = fetch_valuation_data(code)
    
    score = 50
    
    # 维度1：股息率
    div_yield = val.get('dividend_yield') if val else None
    if div_yield is not None:
        if div_yield >= 4:
            score += 20
        elif div_yield >= 2.5:
            score += 15
        elif div_yield >= 1.5:
            score += 8
        elif div_yield > 0:
            score += 3
    else:
        score -= 5
    
    # 维度2：PE测算回购能力
    pe = val.get('pe_dynamic') if val else None
    if pe is not None and pe < 12 and pe > 0:
        score += 10
        score_note = "低PE为回购提供了空间"
    elif pe and pe > 40:
        score -= 5
    
    # 维度3：市值大小（大公司更倾向于分红回购）
    mkt_cap = val.get('mkt_cap') if val else None
    if mkt_cap is not None:
        if mkt_cap > 1000:
            score += 5
        else:
            score -= 3
    
    # 等级
    ts = min(max(score, 0), 100)
    if ts >= 75:
        grade = "优秀的股东回报（巴菲特最喜欢的类型）"
    elif ts >= 60:
        grade = "良好的股东回报"
    elif ts >= 45:
        grade = "一般的股东回报"
    else:
        grade = "股东回报不足"
    
    return {
        "code": code,
        "name": name,
        "score": ts,
        "grade": grade,
        "dividend_yield": div_yield,
        "summary": f"股东回报评分{ts}/100，{grade}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_shareholder_return(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
