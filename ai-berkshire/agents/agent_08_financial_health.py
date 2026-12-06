#!/usr/bin/env python3
"""
AI-Berkshire A8 — 财务健康检查 Agent
视角：巴菲特
核心问题：「这公司的财务有多健康？」
检查维度：自由现金流、ROE、负债水平、流动性、盈利质量、资产结构
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_income_data, fetch_balance_data, fetch_cashflow_data

def analyze_financial_health(code, name):
    """全维度财务健康分析"""
    
    income = fetch_income_data(code)
    balance = fetch_balance_data(code)
    cashflow = fetch_cashflow_data(code)
    
    if not any([income, balance]):
        return {"code": code, "name": name, "error": "数据拉取失败"}
    
    # ===== 维度1：盈利能力质量 =====
    profit_quality_score = 0
    roe_values = []
    roe_trend = "N/A"
    profit_growth_trend = "N/A"
    
    if income and len(income) >= 3:
        for r in income[:5]:
            roe = r.get('roe')
            if roe is not None:
                roe_values.append(roe)
        
        if roe_values:
            avg_roe = sum(roe_values) / len(roe_values)
            if avg_roe >= 25:
                profit_quality_score += 20
            elif avg_roe >= 18:
                profit_quality_score += 15
            elif avg_roe >= 12:
                profit_quality_score += 10
            elif avg_roe >= 8:
                profit_quality_score += 5
            else:
                profit_quality_score += 0
            
            # ROE趋势
            if len(roe_values) >= 3:
                if roe_values[-1] > roe_values[-3]:
                    roe_trend = "上升 ✓"
                    profit_quality_score += 5
                elif roe_values[-1] < roe_values[-3]:
                    roe_trend = "下降 ⚠"
                    profit_quality_score -= 3
                else:
                    roe_trend = "稳定"
        
        # 净利率趋势
        margins = [r.get('net_margin') for r in income[:5] if r.get('net_margin') is not None]
        if len(margins) >= 3:
            if margins[-1] > margins[-3]:
                profit_growth_trend = "改善 ✓"
                profit_quality_score += 3
            elif margins[-1] < margins[-3]:
                profit_growth_trend = "恶化 ⚠"
                profit_quality_score -= 3
    
    # ===== 维度2：财务安全性 =====
    safety_score = 0
    debt_ratios = []
    current_ratios = []
    
    if balance and len(balance) >= 2:
        for b in balance[:5]:
            total_assets = b.get('total_assets', 1)
            total_liab = b.get('total_liab', 0)
            current_assets = b.get('current_assets', 0)
            current_liab = b.get('current_liab', 0)
            
            if total_assets and total_assets > 0:
                debt_ratios.append(total_liab / total_assets)
            if current_liab and current_liab > 0:
                current_ratios.append(current_assets / current_liab)
        
        if debt_ratios:
            avg_debt = sum(debt_ratios) / len(debt_ratios)
            if avg_debt < 0.2:
                safety_score += 25  # 几乎无负债
            elif avg_debt < 0.35:
                safety_score += 20  # 低负债
            elif avg_debt < 0.5:
                safety_score += 15  # 适中的负债
            elif avg_debt < 0.65:
                safety_score += 5   # 偏高
            else:
                safety_score -= 10  # 高风险负债
        
        if current_ratios:
            avg_cr = sum(current_ratios) / len(current_ratios)
            if avg_cr >= 2.5:
                safety_score += 10  # 流动性极佳
            elif avg_cr >= 1.5:
                safety_score += 5   # 正常
            elif avg_cr >= 1.0:
                safety_score += 0   # 临界
            else:
                safety_score -= 10  # 流动性风险
    
    # ===== 维度3：现金流质量 =====
    cashflow_score = 0
    fcf_values = []
    
    if cashflow and len(cashflow) >= 2:
        for cf in cashflow[:5]:
            ocf = cf.get('operating_cf', 0)
            capex = cf.get('capex', 0)
            if ocf is not None and capex is not None:
                fcf = ocf - abs(capex)
                fcf_values.append(fcf)
        
        if fcf_values:
            fcf_positive_count = sum(1 for f in fcf_values if f and f > 0)
            if fcf_positive_count >= 4:
                cashflow_score += 25  # 持续正FCF
            elif fcf_positive_count >= 3:
                cashflow_score += 18
            elif fcf_positive_count >= 2:
                cashflow_score += 10
            elif fcf_positive_count >= 1:
                cashflow_score += 3
            else:
                cashflow_score -= 5
    
    # ===== 维度4：资产结构质量 =====
    asset_score = 10  # 基础分
    goodwill_ratios = []
    
    if balance:
        for b in balance[:3]:
            total_assets = b.get('total_assets', 1)
            goodwill = b.get('goodwill', 0)
            if total_assets and total_assets > 0:
                goodwill_ratios.append(goodwill / total_assets)
        
        if goodwill_ratios:
            avg_gw = sum(goodwill_ratios) / len(goodwill_ratios)
            if avg_gw > 0.3:
                asset_score -= 15  # 巨额商誉
                asset_score = max(asset_score, 0)
            elif avg_gw > 0.15:
                asset_score -= 5
    
    # 综合得分
    total_score = profit_quality_score + safety_score + cashflow_score + asset_score
    
    # 等级
    if total_score >= 80:
        grade = "财务极健康（伯克希尔级）"
    elif total_score >= 65:
        grade = "财务健康"
    elif total_score >= 50:
        grade = "财务一般"
    elif total_score >= 35:
        grade = "财务偏弱 ⚠"
    else:
        grade = "财务风险高️ ❌"
    
    return {
        "code": code,
        "name": name,
        "score": min(max(total_score, 0), 100),
        "grade": grade,
        "dimensions": {
            "profit_quality": {"score": profit_quality_score, "trend": profit_growth_trend, "roe_trend": roe_trend},
            "safety": {"score": safety_score, "avg_debt_ratio": round(sum(debt_ratios)/len(debt_ratios), 2) if debt_ratios else None},
            "cashflow_quality": {"score": cashflow_score, "fcf_positive_years": sum(1 for f in fcf_values if f and f > 0) if fcf_values else 0},
            "asset_quality": {"score": asset_score, "goodwill_ratio": round(sum(goodwill_ratios)/len(goodwill_ratios), 2) if goodwill_ratios else None}
        },
        "warnings": [],
        "summary": f"财务健康评分{min(max(total_score,0),100)}分，等级：{grade}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_financial_health(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
