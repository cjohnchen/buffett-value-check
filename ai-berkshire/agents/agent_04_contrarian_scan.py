#!/usr/bin/env python3
"""
AI-Berkshire A4 — 逆向扫描 Agent（芒格视角）
核心：「哪些被错杀/被忽视？」
定位：阶段一 —— 行业筛选，找反向机会
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data

def contrarian_scan(code, name):
    """逆向扫描——从芒格的反向思维看当前是否有被错杀的迹象"""
    
    basic = fetch_company_basic(code)
    val = fetch_valuation_data(code)
    
    if not basic:
        return {"code": code, "name": name, "error": "数据拉取失败"}
    
    pct_change = basic.get('pct_change')
    pe = val.get('pe_dynamic') if val else None
    pb = val.get('pb') if val else None
    mkt_cap = val.get('mkt_cap') if val else None
    price = basic.get('price')
    turnover = basic.get('turnover_rate')
    
    signals = []
    reasons = []
    score = 0
    
    # 信号1：短期大跌但估值低于历史均值（潜在错杀）
    if pct_change is not None and pct_change < -5:
        signals.append("单日大跌超5%")
        score += 10
        reasons.append("单日跌幅较大，若基本面无变化可能是情绪错杀")
    
    # 信号2：低PE（低于15倍）
    if pe is not None:
        if pe < 10 and pe > 0:
            signals.append("PE低于10倍")
            score += 20
            reasons.append("估值极低，若盈利有保障则有安全边际")
        elif pe < 15 and pe > 0:
            signals.append("PE低于15倍")
            score += 10
            reasons.append("估值偏低")
    
    # 信号3：破净（PB<1）
    if pb is not None and pb < 1 and pb > 0:
        signals.append("破净（PB<1）")
        score += 25
        reasons.append("资产被市场低估，芒格最喜欢的场景之一")
    
    # 信号4：低换手（无人关注）
    if turnover is not None and turnover < 2:
        signals.append("换手率低于2%，无人关注")
        score += 5
        reasons.append("低关注度往往意味着没有过度炒作")
    
    # 信号5：中等市值（100-500亿，容易被忽视的好公司）
    if mkt_cap is not None and 100 <= mkt_cap <= 1000:
        signals.append(f"市值{mkt_cap:.0f}亿，中型公司")
        score += 10
        reasons.append("中型公司更容易出现被低估的情况")
    
    # 信号6：价格低于52周高点20%以上（可能超跌）
    high_52w = val.get('high_52w') if val else None
    if high_52w and price:
        dist_from_high = (price - high_52w) / high_52w * 100
        if dist_from_high < -20:
            signals.append(f"距52周高点下跌{abs(dist_from_high):.0f}%")
            score += 10
            reasons.append("距年内高点跌幅较大，可能是逆向进场点")
    
    # 芒格式检查：不要捡烟蒂
    warning = ""
    if pe and pe < 0:
        warning = "⚠ 公司亏损中，不是芒格喜欢的类型"
        score -= 10
    
    # 综合判断
    if score >= 40:
        verdict = "有明显逆向信号，建议深入看基本面是否被错杀"
    elif score >= 20:
        verdict = "部分逆向特征，但不足以独立决策"
    else:
        verdict = "无明显逆向信号"
    
    return {
        "code": code,
        "name": name,
        "contrarian_score": score,
        "signals": signals,
        "analysis": reasons,
        "warning": warning,
        "verdict": verdict,
        "summary": f"逆向扫描评分{score}/100。{verdict}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = contrarian_scan(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
