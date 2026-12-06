#!/usr/bin/env python3
"""
AI-Berkshire A10 — 增长逻辑验证 Agent（李录+费雪 双视角） V2
核心重构：用真实营收/净利增速替代PE代理，直接读财务数据打分
李录视角：「增长有没有结构性支撑？」（5-10年不可逆趋势）
费雪视角：「管理层对增长的执行力如何？」（菲利普·费雪15要点精简版）
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data, fetch_income_data

def verify_growth_logic(code, name, industry=""):
    """验证增长逻辑（李录+费雪双视角）V2 —— 真实增长率驱动"""
    
    basic = fetch_company_basic(code)
    val = fetch_valuation_data(code)
    income = fetch_income_data(code)
    
    price = basic.get('price') if basic else None
    pe = val.get('pe_dynamic') if val else None
    mkt_cap = val.get('mkt_cap') if val else None
    pb = val.get('pb') if val else None
    
    # ========== 核心数据提取（从利润表） ==========
    revenue_growth = None
    profit_growth = None
    gross_margin = None
    net_margin = None
    roe = None
    rev_3y_cagr = None
    profit_3y_cagr = None
    rev_trend = "N/A"
    profit_trend = "N/A"
    
    if income:
        # 最新一期数据
        r0 = income[0] if len(income) > 0 else {}
        r1 = income[1] if len(income) > 1 else {}
        r2 = income[2] if len(income) > 2 else {}
        
        # 从 income 数据提取增长率
        rev_cur = r0.get('revenue')
        rev_prev = r1.get('revenue')
        profit_cur = r0.get('profit')
        profit_prev = r1.get('profit')
        
        if rev_cur and rev_prev and rev_prev > 0:
            revenue_growth = (rev_cur - rev_prev) / rev_prev * 100
        if profit_cur and profit_prev and profit_prev > 0:
            profit_growth = (profit_cur - profit_prev) / profit_prev * 100
        elif profit_cur and profit_cur < 0:
            profit_growth = None  # 亏损时不算增速率
        
        gross_margin = r0.get('gross_margin') or r0.get('gross_profit_rate')
        net_margin = r0.get('net_margin') or r0.get('net_profit_rate')
        roe = r0.get('roe')
        
        # 三年CAGR
        rev_3y_ago = income[3].get('revenue') if len(income) > 3 else (income[-1].get('revenue') if income else None)
        profit_3y_ago = income[3].get('profit') if len(income) > 3 else (income[-1].get('profit') if income else None)
        
        if rev_cur and rev_3y_ago and rev_3y_ago > 0:
            rev_3y_cagr = ((rev_cur / rev_3y_ago) ** (1/3) - 1) * 100
        if profit_cur and profit_3y_ago and profit_3y_ago > 0:
            profit_3y_cagr = ((profit_cur / profit_3y_ago) ** (1/3) - 1) * 100
        
        # 趋势判断
        revs = [income[i].get('revenue') for i in range(min(5, len(income))) if income[i].get('revenue')]
        profits = [income[i].get('profit') for i in range(min(5, len(income))) if income[i].get('profit')]
        if len(revs) >= 3:
            if revs[-1] > revs[-3]:
                rev_trend = "上升 ✓"
            elif revs[-1] < revs[-3]:
                rev_trend = "下降 ⚠"
            else:
                rev_trend = "平稳"
        if len(profits) >= 3:
            if profits[-1] > profits[-3]:
                profit_trend = "上升 ✓"
            elif profits[-1] < profits[-3]:
                profit_trend = "下降 ⚠"
            else:
                profit_trend = "平稳"
    
    # ========== 打分体系 V2：四维度，每维度25分 ==========
    score = 50  # 从50开始
    signals = []
    risks = []
    fisher_factors = []
    
    # ---- 维度1：营收增长率（25分）----
    if revenue_growth is not None:
        if revenue_growth >= 50:
            signals.append(f"【核心】✓ 营收同比+{revenue_growth:.0f}%，爆发式增长")
            score += 25
        elif revenue_growth >= 30:
            signals.append(f"【核心】✓ 营收同比+{revenue_growth:.0f}%，高速增长")
            score += 20
        elif revenue_growth >= 15:
            signals.append(f"【核心】✓ 营收同比+{revenue_growth:.0f}%，稳健增长")
            score += 12
        elif revenue_growth >= 5:
            signals.append(f"【核心】营收同比+{revenue_growth:.0f}%，温和增长")
            score += 5
        elif revenue_growth >= 0:
            signals.append(f"【核心】⚠ 营收同比+{revenue_growth:.0f}%，增长停滞")
            score -= 5
        else:
            signals.append(f"【核心】❌ 营收同比{revenue_growth:.0f}%，负增长")
            score -= 15
    
    # ---- 维度2：净利润增长率（25分）----
    if profit_growth is not None:
        if profit_growth >= 50:
            signals.append(f"【核心】✓ 净利同比+{profit_growth:.0f}%，盈利爆发")
            score += 25
        elif profit_growth >= 30:
            signals.append(f"【核心】✓ 净利同比+{profit_growth:.0f}%，高速增长")
            score += 20
        elif profit_growth >= 15:
            signals.append(f"【核心】✓ 净利同比+{profit_growth:.0f}%，稳健增长")
            score += 10
        elif profit_growth >= 5:
            signals.append(f"【核心】净利同比+{profit_growth:.0f}%，温和增长")
            score += 3
        elif profit_growth >= 0:
            signals.append(f"【核心】⚠ 净利同比+{profit_growth:.0f}%，利润停涨")
            score -= 5
        elif profit_growth > -20:
            signals.append(f"【核心】⚠ 净利同比{profit_growth:.0f}%，利润下滑")
            score -= 12
        else:
            signals.append(f"【核心】❌ 净利同比{profit_growth:.0f}%，大幅下滑")
            score -= 20
    else:
        # 没有利润数据
        if revenue_growth is not None and revenue_growth < 0:
            signals.append(f"【核心】❌ 营收负增长且无利润数据，增长逻辑存疑")
            score -= 15
    
    # ---- 维度3：三年 CAGR（可持续性，15分）----
    if rev_3y_cagr is not None and profit_3y_cagr is not None:
        if rev_3y_cagr >= 20 and profit_3y_cagr >= 20:
            signals.append(f"【可持续】✓ 3年CAGR：营收{rev_3y_cagr:.0f}%/净利{profit_3y_cagr:.0f}%，双增且持续")
            score += 15
        elif rev_3y_cagr >= 10 and profit_3y_cagr >= 10:
            signals.append(f"【可持续】✓ 3年CAGR：营收{rev_3y_cagr:.0f}%/净利{profit_3y_cagr:.0f}%，持续增长")
            score += 10
        elif rev_3y_cagr >= 0 and profit_3y_cagr >= 0:
            signals.append(f"【可持续】3年CAGR：营收{rev_3y_cagr:.0f}%/净利{profit_3y_cagr:.0f}%，低速增长")
            score += 3
        else:
            signals.append(f"【可持续】⚠ 3年CAGR转负，增长不可持续")
            score -= 8
    
    # ---- 维度4：增长质量（毛利率+估值关系，15分）----
    if gross_margin is not None:
        if gross_margin > 60:
            signals.append(f"【质量】✓ 毛利率{gross_margin:.0f}%，高附加值增长")
            score += 10
        elif gross_margin > 40:
            signals.append(f"【质量】✓ 毛利率{gross_margin:.0f}%，中高质量增长")
            score += 5
        elif gross_margin > 20:
            signals.append(f"【质量】毛利率{gross_margin:.0f}%，标准质量")
            score += 0
        elif gross_margin > 10:
            signals.append(f"【质量】⚠ 毛利率{gross_margin:.0f}%，薄利增长")
            score -= 5
        else:
            signals.append(f"【质量】⚠ 毛利率{gross_margin:.0f}%，极薄，抗风险弱")
            score -= 10
    
    # PE与增长的匹配度
    if pe is not None and profit_growth is not None and profit_growth > 0:
        peg = pe / profit_growth
        if peg < 0.5:
            signals.append(f"【匹配】✓ PEG={peg:.1f}，增长远超估值，极度低估")
            score += 10
        elif peg < 1:
            signals.append(f"【匹配】✓ PEG={peg:.1f}，增长匹配估值")
            score += 5
        elif peg < 2:
            signals.append(f"【匹配】PEG={peg:.1f}，估值略高于增长")
            score += 0
        elif peg < 3:
            signals.append(f"【匹配】⚠ PEG={peg:.1f}，估值透支较多")
            score -= 5
        else:
            signals.append(f"【匹配】❌ PEG={peg:.1f}，估值严重透支增长")
            score -= 10
    elif pe is not None and pe > 0 and profit_growth is None:
        signals.append(f"【匹配】⚠ 无增长数据，PE{pe:.0f}的合理性无法验证")
        score -= 5
    
    # ---- 费雪因素（作为附加信号，不占主分）----
    if gross_margin is not None and income and len(income) >= 2:
        prev_gm = income[1].get('gross_margin') or income[1].get('gross_profit_rate')
        if prev_gm is not None and gross_margin - prev_gm > 3:
            fisher_factors.append(f"【费雪】✓ 毛利率同比升{gross_margin-prev_gm:.1f}pct，产品力/定价力增强")
            score += 5
        elif prev_gm is not None and prev_gm - gross_margin > 5:
            fisher_factors.append(f"【费雪】⚠ 毛利率同比降{prev_gm-gross_margin:.1f}pct，竞争或成本压力")
            score -= 5
    
    if net_margin is not None:
        if net_margin > 20:
            fisher_factors.append(f"【费雪】✓ 净利率{net_margin:.0f}%，盈利能力优秀（费雪最看重）")
        elif net_margin < 5:
            fisher_factors.append(f"【费雪】⚠ 净利率{net_margin:.0f}%偏低，成本控制弱")
    
    if roe is not None:
        if roe > 20:
            fisher_factors.append(f"【费雪】✓ ROE{roe:.0f}%，管理层资本运用高效")
        elif roe < 10:
            fisher_factors.append(f"【费雪】⚠ ROE{roe:.0f}%偏低")
    
    div = val.get('dividend_yield') if val else None
    if div is not None and div > 8:
        fisher_factors.append(f"【费雪】⚠ 股息率{div:.0f}%过高，费雪反对影响再投资的高分红")
    
    turnover = basic.get('turnover_rate') if basic else None
    if turnover is not None and turnover > 15:
        fisher_factors.append(f"【费雪】⚠ 换手率{turnover:.0f}%偏高，短线资金主导")
    
    # ---- 市值空间（李录视角）----
    if mkt_cap is not None:
        if mkt_cap < 100:
            signals.append(f"【李录】市值{mkt_cap:.0f}亿，小盘有10倍空间但风险大")
        elif mkt_cap < 500:
            signals.append(f"【李录】市值{mkt_cap:.0f}亿，中型，数倍空间")
        elif mkt_cap < 2000:
            signals.append(f"【李录】市值{mkt_cap:.0f}亿，大型，需具体分析")
        else:
            signals.append(f"【李录】市值{mkt_cap:.0f}亿，巨无霸，增长弹性受限")
    
    # ---- 综合评判 ----
    ts = min(max(score, 0), 100)
    if ts >= 70:
        grade = "增长逻辑稳健（真实增长率支撑）"
    elif ts >= 55:
        grade = "增长逻辑有待验证"
    elif ts >= 40:
        grade = "增长逻辑薄弱"
    else:
        grade = "增长逻辑不成立"
    
    return {
        "code": code,
        "name": name,
        "score": ts,
        "grade": grade,
        "growth_metrics": {
            "revenue_yoy": round(revenue_growth, 1) if revenue_growth is not None else None,
            "profit_yoy": round(profit_growth, 1) if profit_growth is not None else None,
            "rev_3y_cagr": round(rev_3y_cagr, 1) if rev_3y_cagr is not None else None,
            "profit_3y_cagr": round(profit_3y_cagr, 1) if profit_3y_cagr is not None else None,
            "gross_margin": round(gross_margin, 1) if gross_margin is not None else None,
            "net_margin": round(net_margin, 1) if net_margin is not None else None,
            "roe": round(roe, 1) if roe is not None else None,
            "rev_trend": rev_trend,
            "profit_trend": profit_trend,
            "pe": round(pe, 1) if pe is not None else None,
            "peg": round(pe/profit_growth, 2) if pe and pe > 0 and profit_growth and profit_growth > 0 else None
        },
        "signals": signals,
        "fisher_factors": fisher_factors,
        "risks": risks,
        "summary": f"增长逻辑评分{ts}/100，{grade}。营收{revenue_growth:+.0f}%" if revenue_growth else f"增长逻辑评分{ts}/100。营收数据不足"
                       + f"/净利{profit_growth:+.0f}%" if profit_growth is not None else ""
}

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = verify_growth_logic(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))