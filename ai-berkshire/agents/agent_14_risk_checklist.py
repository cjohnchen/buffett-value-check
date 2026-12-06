#!/usr/bin/env python3
"""
AI-Berkshire A14 — 风险清单 Agent（芒格视角）
核心：「哪些偏误和致命风险需要警惕？」
覆盖：心理偏误检查 + 致命风险扫描 + 负面信号清单
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_income_data, fetch_balance_data, fetch_cashflow_data, fetch_valuation_data

def analyze_risks(code, name):
    """全维度风险扫描—芒格式检查清单"""
    
    income = fetch_income_data(code)
    balance = fetch_balance_data(code)
    cashflow = fetch_cashflow_data(code)
    val = fetch_valuation_data(code)
    
    risks = []
    warnings = []
    red_flags = []
    green_flag = []
    
    # ===== 1. 致命风险检查 =====
    
    # 1a. 亏损风险
    if income and len(income) > 0:
        profit_series = [r.get('profit') for r in income[:5]]
        loss_count = sum(1 for p in profit_series if p and p < 0)
        if loss_count >= 3:
            risks.append("连续亏损（3期以上），持续经营能力存疑")
            red_flags.append("❌ 连续亏损")
        elif loss_count >= 1:
            risks.append(f"最近{len(profit_series[:5])}期中有{loss_count}期亏损")
            warnings.append("⚠ 曾经亏损")
    
    # 1b. 高负债风险
    if balance and len(balance) > 0:
        total_assets = balance[0].get('total_assets', 1)
        total_liab = balance[0].get('total_liab', 0)
        current_assets = balance[0].get('current_assets', 0)
        current_liab = balance[0].get('current_liab', 0)
        
        if total_assets and total_assets > 0:
            debt_ratio = total_liab / total_assets
            if debt_ratio > 0.75:
                risks.append(f"资产负债率{debt_ratio:.0%}，超过75%警戒线")
                red_flags.append("❌ 超高负债率")
            elif debt_ratio > 0.6:
                warnings.append(f"资产负债率{debt_ratio:.0%}，偏高")
                red_flags.append("⚠ 高负债率")
            elif debt_ratio < 0.2:
                green_flag.append("✓ 低负债，财务安全")
        
        # 流动性风险
        if current_liab and current_liab > 0:
            cr = current_assets / current_liab
            if cr < 0.8:
                risks.append(f"流动比率{cr:.2f}，短期偿债能力不足")
                red_flags.append("❌ 流动性不足")
            elif cr < 1.2 and cr >= 0.8:
                warnings.append(f"流动比率{cr:.2f}，偏紧")
                red_flags.append("⚠ 流动性偏紧")
    
    # 1c. 巨额商誉风险
    if balance and len(balance) > 0:
        goodwill = balance[0].get('goodwill', 0)
        net_assets = balance[0].get('net_assets', 1)
        if net_assets and net_assets > 0 and goodwill and goodwill > 0:
            gw_ratio = goodwill / net_assets
            if gw_ratio > 0.5:
                risks.append(f"商誉占净资产{gw_ratio:.0%}，减值风险极高")
                red_flags.append("❌ 商誉爆雷风险")
            elif gw_ratio > 0.3:
                warnings.append(f"商誉占净资产{gw_ratio:.0%}，减值风险中等")
                red_flags.append("⚠ 商誉减值风险")
            elif gw_ratio > 0.1:
                warnings.append(f"商誉占净资产{gw_ratio:.0%}，需关注")
    
    # 1d. 现金流与利润不匹配
    if cashflow and len(cashflow) > 0 and income and len(income) > 0:
        ocf = cashflow[0].get('operating_cf', 0)
        profit = income[0].get('profit', 0)
        if profit and profit > 0 and ocf and ocf <= 0:
            risks.append("经营性现金流为负但利润为正，赚的是应收不是真钱")
            red_flags.append("❌ 现金流断崖")
        elif profit and profit > 0 and ocf and ocf > 0:
            cf_ratio = ocf / profit
            if cf_ratio < 0.4:
                warnings.append(f"经营性现金流仅为利润的{cf_ratio:.0%}，盈利质量弱")
                red_flags.append("⚠ 盈利质量差")
            elif cf_ratio >= 1.0:
                green_flag.append("✓ 现金流充沛")
    
    # 1e. 估值过高风险
    pe = val.get('pe_dynamic') if val else None
    if pe and pe > 100:
        risks.append(f"PE{pe}倍，极度高估，透支未来多年增长")
        red_flags.append("❌ 估值泡沫")
    elif pe and pe > 50:
        warnings.append(f"PE{pe}倍，高估，安全边际不足")
        red_flags.append("⚠ 估值偏高")
    elif pe and pe < 10:
        green_flag.append("✓ 估值低，安全边际充裕")
    
    # ===== 2. 芒格式偏误检查 =====
    biases = []
    
    # 确认偏误陷阱：如果ROE连续多年高，可能高估惯性
    if income and len(income) >= 5:
        roes = [r.get('roe') for r in income[:5] if r.get('roe') is not None]
        if len(roes) >= 5 and all(r >= 20 for r in roes):
            biases.append("⚠ 确认偏误：ROE连续5年>20%，容易高估持续能力——警惕均值回归")
    
    # 过度乐观陷阱：如果增速走低
    if income and len(income) >= 4:
        profits = [r.get('profit') for r in income[:4] if r.get('profit') is not None]
        if len(profits) >= 4:
            recent_growth = (profits[0] - profits[1]) / abs(profits[1]) if profits[1] != 0 else 0
            prior_growth = (profits[1] - profits[3]) / abs(profits[3]) if profits[3] != 0 else 0
            if recent_growth < prior_growth * 0.5:
                biases.append("⚠ 过度乐观：近期增速明显放缓，过去的高增长未必持续")
    
    # 不熟不做陷阱
    if val:
        mkt_cap = val.get('mkt_cap', 0)
        if mkt_cap and mkt_cap < 50e8:  # 小于50亿
            biases.append("⚠ 小市值公司，流动性差，易被操纵，不在能力圈内慎入")
    
    # ===== 3. 负面信号 =====
    if income and len(income) >= 4:
        revenues = [r.get('revenue') for r in income[:4] if r.get('revenue') is not None]
        if len(revenues) >= 4 and revenues[0] < revenues[-1]:
            risks.append(f"营收下滑：最新期({revenues[0]}) < 起始期({revenues[-1]})")
            red_flags.append("⚠ 营收收缩")
    
    # ===== 综合 =====
    total_checklist = [
        {"level": "🚨 高风险" if r in red_flags else "⚠ 需关注" if r in warnings else "✓ 良好", "item": r}
        for r in risks + warnings + green_flag
    ]
    
    risk_count = len(red_flags)
    warning_count = len(warnings)
    
    if risk_count >= 3:
        risk_level = "高风险 ❌"
    elif risk_count >= 1:
        risk_level = "中等风险 ⚠"
    elif warning_count >= 3:
        risk_level = "轻度风险"
    else:
        risk_level = "低风险 ✓"
    
    return {
        "code": code,
        "name": name,
        "risk_level": risk_level,
        "red_flags": red_flags,
        "warnings": warnings,
        "green_flags": green_flag,
        "cognitive_biases": biases,
        "checklist": total_checklist,
        "summary": f"风险等级：{risk_level}。{len(red_flags)}项红灯，{len(warnings)}项黄灯，{len(green_flag)}项绿灯"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_risks(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
