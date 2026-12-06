#!/usr/bin/env python3
"""
AI-Berkshire A7 — 管理层定性 Agent（段永平+芒格视角）
核心：「管理层理性吗？诚实吗？做对的事吗？」
注意：这是一级市场风格评估，依赖公开信息做代理判断
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_income_data, fetch_balance_data

def analyze_management(code, name):
    """从公开财务数据和公司行为推断管理层质量"""
    
    basic = fetch_company_basic(code)
    income = fetch_income_data(code)
    balance = fetch_balance_data(code)
    
    score = 50  # 中性
    signals_good = []
    signals_bad = []
    
    # 维度1：股本管理（是否理性融资/回购）
    # 如果总股本长期稳定不增发 → 好信号
    # 如果有频繁的大额增发 → 坏信号
    # 这里用腾讯数据中的流通市值/流通股本进行估算
    if basic:
        mkt_cap = basic.get('mkt_cap')
        if mkt_cap:
            # 股本端数据有限，先用基本数据标记
            turn = basic.get('turnover_rate')
            if turn and turn > 20:
                signals_bad.append("⚠ 换手率过高(>20%)，可能被短线资金主导")
    
    # 维度2：现金分红历史（慷慨度）
    div_yield = basic.get('dividend_yield') if basic else None
    if div_yield is not None:
        if div_yield >= 3:
            signals_good.append(f"✓ 股息率{div_yield:.1f}%，管理层重视股东回报")
            score += 10
        elif div_yield >= 1.5:
            signals_good.append(f"✓ 有稳定分红")
            score += 5
        elif div_yield < 0.5 and div_yield > 0:
            signals_bad.append("⚠ 股息率极低，股东回报不足")
            score -= 3
    
    # 维度3：商誉与并购（是否理性扩张）
    if balance and len(balance) > 0:
        goodwill = balance[0].get('goodwill', 0)
        net_assets = balance[0].get('net_assets', 1)
        if net_assets and net_assets > 0:
            gw_ratio = goodwill / net_assets if goodwill and net_assets else 0
            if gw_ratio > 0.3:
                signals_bad.append(f"⚠ 商誉占净资产{gw_ratio:.0%}，并购扩张激进，减值风险大")
                score -= 15
            elif gw_ratio > 0.1:
                signals_bad.append(f"⚠ 商誉占净资产{gw_ratio:.0%}，需关注并购质量")
                score -= 5
    
    # 维度4：负债结构（财务操守）
    if balance and len(balance) > 0:
        debt_ratio = balance[0].get('total_liab', 0) / max(balance[0].get('total_assets', 1), 1)
        if debt_ratio > 0.7:
            signals_bad.append(f"⚠ 资产负债率{debt_ratio:.0%}，管理层偏好高杠杆经营")
            score -= 10
        elif debt_ratio < 0.3:
            signals_good.append(f"✓ 低负债率{debt_ratio:.0%}，管理层保守理性")
            score += 8
    
    # 维度5：盈利稳定性（经营能力）
    if income and len(income) >= 3:
        profits = [r.get('profit') for r in income[:3]]
        profit_positive = sum(1 for p in profits if p and p > 0)
        if profit_positive >= 2:
            signals_good.append("✓ 持续盈利，经营稳定性好")
            score += 7
        else:
            signals_bad.append("⚠ 盈利不稳定，经营能力存疑")
            score -= 7
    
    # 维度6：段永平式"做对的事"检查
    # 专注主业：通过主营业务占比判断（当前无数据，标记为待补充）
    signals_good.append("ℹ 主业专注度检查需要进一步财报数据")
    
    # 综合
    ts = min(max(score, 0), 100)
    if ts >= 75:
        grade = "优秀管理层"
    elif ts >= 60:
        grade = "合格管理层"
    elif ts >= 45:
        grade = "一般管理层"
    elif ts >= 30:
        grade = "需警惕的管理层"
    else:
        grade = "高风险管理层 ❌"
    
    return {
        "code": code,
        "name": name,
        "score": ts,
        "grade": grade,
        "good_signals": signals_good,
        "bad_signals": signals_bad,
        "summary": f"管理层评分{ts}/100，{grade}。'买股票就是买公司'，管理层决定长期质量。"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_management(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
