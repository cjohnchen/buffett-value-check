#!/usr/bin/env python3
"""
AI-Berkshire A9 — 估值安全边际 Agent V2
视角：巴菲特 + 李录（五分钟估值法）
核心问题：「现在买贵不贵？」
检查维度：PE/PB/PEG/股息率 + 李录资产真实性检验（商誉剔除、现金对比市值）
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_valuation_data, fetch_income_data, fetch_price_data, fetch_balance_data

def analyze_valuation(code, name):
    """估值分析 + 安全边际判断 V2（含李录五分钟法硬规则）"""
    
    val = fetch_valuation_data(code)
    income = fetch_income_data(code)
    price_data = fetch_price_data(code)
    balance = fetch_balance_data(code)
    
    if not val:
        return {"code": code, "name": name, "error": "数据拉取失败"}
    
    pe = val.get('pe_dynamic')
    pe_ttm = val.get('pe_ttm')
    pb = val.get('pb')
    ps = val.get('ps')
    dividend_yield = val.get('dividend_yield')
    mkt_cap = val.get('mkt_cap')
    price = val.get('price')
    
    # 最近一期净利润
    latest_profit = None
    if income and len(income) > 0:
        latest_profit = income[0].get('profit')
    
    # ===== 多维度估值评分 =====
    score = 50  # 中性
    li_lu_signals = []  # 李录五分钟法信号
    
    # 1. PE估值（主标准）
    pe_value = pe or pe_ttm
    if pe_value is not None:
        if pe_value < 0:
            score -= 20
            pe_grade = "亏损 ❌"
        elif pe_value < 5:
            score += 25  # 市值/利润不到5倍，李录级极度低估
            pe_grade = "极度低估 ✓✓"
            li_lu_signals.append("⚡李录信号：PE<5，市值不到税前利润2倍（对标韩国百货案例）")
        elif pe_value < 8:
            score += 20
            pe_grade = "极度低估 ✓✓"
        elif pe_value < 12:
            score += 15
            pe_grade = "低估 ✓"
        elif pe_value < 18:
            score += 10
            pe_grade = "合理偏低"
        elif pe_value < 25:
            score += 5
            pe_grade = "合理"
        elif pe_value < 35:
            score -= 5
            pe_grade = "偏高 ⚠"
        elif pe_value < 50:
            score -= 10
            pe_grade = "高估 ⚠"
        else:
            score -= 20
            pe_grade = "极度高估 ❌"
    else:
        pe_grade = "无数据"
    
    # 2. PB估值（资产价值锚）—— 李录版：商誉剔除后调整
    pb_value = pb
    goodwill_ratio = None
    adjusted_pb = None
    if balance and len(balance) > 0:
        total_assets = balance[0].get('total_assets', 1)
        goodwill = balance[0].get('goodwill', 0)
        net_assets = balance[0].get('net_assets')
        if total_assets and total_assets > 0:
            goodwill_ratio = goodwill / total_assets
        
        # 商誉>20% → 净资产打8折
        if goodwill_ratio and goodwill_ratio > 0.2 and net_assets and net_assets > 0:
            adjusted_net = net_assets * 0.8
            if mkt_cap and mkt_cap > 0:
                adjusted_pb = (mkt_cap * 1e8) / (adjusted_net * 1e8) if adjusted_net > 0 else None
    
    if pb is not None:
        if pb < 0.3:
            score += 20
            pb_grade = "极度破净 ✓✓"
            li_lu_signals.append(f"⚡李录信号：PB{pb:.2f}<0.3，市值不到账面1/3（韩国百货级别低估）")
        elif pb < 0.5:
            score += 15
            pb_grade = "深度破净 ✓"
            li_lu_signals.append(f"⚡李录信号：PB{pb:.2f}<0.5，资产价值被严重忽视")
        elif pb < 1:
            score += 10
            pb_grade = "破净 ✓"
        elif pb < 1.5:
            score += 5
            pb_grade = "合理偏低"
        elif pb < 3:
            score += 0
            pb_grade = "合理"
        elif pb < 5:
            score -= 5
            pb_grade = "偏高"
        else:
            score -= 10
            pb_grade = "高估"
    else:
        pb_grade = "无数据"
    
    # 李录规则：商誉>20% 警告
    if goodwill_ratio is not None and goodwill_ratio > 0.2:
        li_lu_signals.append(f"⚠李录警告：商誉占总资产{goodwill_ratio:.0%}（>20%），净资产真实性存疑，P/B需打折")
        if adjusted_pb:
            li_lu_signals.append(f"  商誉剔除调整后PB≈{adjusted_pb:.1f}（原始PB{pb:.1f}→打8折）")
            score -= 5
    
    # 3. PEG（增长调整估值）
    profit_growth = None
    if income and len(income) >= 3:
        profits = [r.get('profit') for r in income[:3]]
        if profits[1] and profits[2] and profits[2] > 0:
            profit_growth = (profits[0] - profits[2]) / abs(profits[2])
    
    if profit_growth is not None and pe_value and pe_value > 0 and profit_growth > 0:
        peg = pe_value / (profit_growth * 100)
        if peg < 0.5:
            score += 15
            peg_grade = "极度低估 ✓✓"
        elif peg < 1:
            score += 10
            peg_grade = "低估 ✓"
        elif peg < 1.5:
            score += 0
            peg_grade = "合理"
        elif peg < 2:
            score -= 5
            peg_grade = "偏高"
        else:
            score -= 10
            peg_grade = "高估"
    else:
        peg_grade = "暂无（无增速或无盈利）"
    
    # 4. 股息率
    if dividend_yield is not None:
        if dividend_yield >= 4:
            score += 10
            div_grade = "高股息 ✓"
        elif dividend_yield >= 2.5:
            score += 5
            div_grade = "中等股息"
        elif dividend_yield >= 1:
            score += 0
            div_grade = "低股息"
        else:
            div_grade = "微/无股息"
    else:
        div_grade = "无数据"
    
    # 5. 安全边际判断
    margin_of_safety = ""
    if score >= 75:
        margin_of_safety = "安全边际充裕 ✓✓"
    elif score >= 60:
        margin_of_safety = "有安全边际 ✓"
    elif score >= 45:
        margin_of_safety = "安全边际一般，观望"
    elif score >= 30:
        margin_of_safety = "安全边际不足 ⚠"
    else:
        margin_of_safety = "无安全边际 ❌"
    
    # 等级
    ts = min(max(score, 0), 100)
    if ts >= 75:
        grade = "低估区（可建仓）"
    elif ts >= 60:
        grade = "合理偏低区（关注）"
    elif ts >= 45:
        grade = "合理区（观望）"
    elif ts >= 30:
        grade = "偏高区（谨慎）"
    else:
        grade = "高估区（不宜买入）"
    
    return {
        "code": code,
        "name": name,
        "score": ts,
        "grade": grade,
        "margin_of_safety": margin_of_safety,
        "li_lu_signals": li_lu_signals,
        "metrics": {
            "pe": pe,
            "pe_ttm": pe_ttm,
            "pb": pb,
            "adjusted_pb": round(adjusted_pb, 1) if adjusted_pb else None,
            "goodwill_ratio": round(goodwill_ratio, 2) if goodwill_ratio else None,
            "ps": ps,
            "dividend_yield": dividend_yield,
            "mkt_cap": mkt_cap,
            "profit_growth_latest": profit_growth
        },
        "dimension_scores": {
            "pe_grade": pe_grade,
            "pb_grade": pb_grade,
            "peg_grade": peg_grade,
            "dividend_grade": div_grade
        },
        "summary": f"估值评分{ts}分，{grade}。安全边际：{margin_of_safety}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_valuation(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
