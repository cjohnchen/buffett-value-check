#!/usr/bin/env python3
"""
AI-Berkshire A19 — 组合风控 Agent（芒格+巴菲特视角）
核心：「仓位上限、行业集中度、回撤警戒」
"""

import sys, json, os

def portfolio_risk_check(position_data, industry_risk=""):
    """
    组合风险控制
    position_data: [{"name":"XX","position%":10,"score":65}, ...]
    """
    
    if not position_data:
        return {"error": "无持仓数据", "safe": True}
    
    total_position = sum(p.get('position%', 0) for p in position_data)
    industry_exposure = {}
    warnings = []
    
    # 行业集中度
    for p in position_data:
        ind = p.get('industry', '未知')
        pos = p.get('position%', 0)
        industry_exposure[ind] = industry_exposure.get(ind, 0) + pos
    
    for ind, exposure in industry_exposure.items():
        if exposure > 40:
            warnings.append(f"❌ {ind}集中度过高({exposure:.0f}%)，单行业风险敞口过大")
        elif exposure > 25:
            warnings.append(f"⚠ {ind}集中度偏高({exposure:.0f}%)，建议分散")
    
    # 总仓位
    if total_position > 80:
        warnings.append(f"❌ 总仓位{total_position:.0f}%，超过80%警戒线")
    elif total_position > 60:
        warnings.append(f"⚠ 总仓位{total_position:.0f}%，中等偏高")
    
    # 个股集中度
    for p in position_data:
        pos = p.get('position%', 0)
        if pos > 25:
            warnings.append(f"❌ {p.get('name','')}单票仓位{pos:.0f}%，超过25%上限")
        elif pos > 15:
            warnings.append(f"⚠ {p.get('name','')}单票仓位{pos:.0f}%，偏高")
    
    # 质量底线
    for p in position_data:
        score = p.get('score', 0)
        pos = p.get('position%', 0)
        if score < 40 and pos > 0:
            warnings.append(f"⚠ {p.get('name','')}综合评分{score}分，低于40分质量线但还持有{pos:.0f}%，建议减仓")
    
    status = "安全" if len(warnings) == 0 else "需要调整" if len(warnings) <= 2 else "风险较高⚠"
    
    return {
        "total_position": total_position,
        "industry_exposure": industry_exposure,
        "warnings": warnings,
        "status": status,
        "safe": len(warnings) == 0
    }

def single_stock_risk_check(code, name, score, position_pct, industry=""):
    """单只股票的风险检查"""
    
    warnings = []
    
    # 单票上限
    if position_pct > 25:
        warnings.append(f"❌ 单票仓位{position_pct:.0f}%，巴菲特伯克希尔规则上限25%")
    
    # 质量底线
    if score < 40:
        warnings.append(f"⚠ 综合评分{score}分，低于质量底线")
    
    if warnings:
        return {"safe": False, "warnings": warnings, "adjust": f"建议将{name}仓位降至10%以内"}
    else:
        return {"safe": True, "warnings": [], "adjust": ""}

if __name__ == "__main__":
    # 测试
    positions = [
        {"name": "贵州茅台", "position%": 20, "score": 85, "industry": "白酒"},
        {"name": "宁德时代", "position%": 25, "score": 65, "industry": "锂电池"},
        {"name": "容大感光", "position%": 15, "score": 35, "industry": "半导体材料"}
    ]
    result = portfolio_risk_check(positions)
    print(json.dumps(result, ensure_ascii=False, indent=2))
