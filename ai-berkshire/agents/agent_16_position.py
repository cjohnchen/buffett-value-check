#!/usr/bin/env python3
"""
AI-Berkshire A16 — 仓位建议 Agent
核心：「买多少？什么条件加减仓？」
输出：不是固定仓位，是触发条件路线图
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def suggest_position(agent_scores, risk_level, code="", name=""):
    """
    根据各Agent评分生成仓位路线图
    agent_scores: dict, 各Agent的评分
    risk_level: str, 风险等级
    """
    
    # 计算综合质量分
    if not agent_scores:
        return {"code": code, "name": name, "error": "无Agent评分输入"}
    
    quality_scores = [v for v in agent_scores.values() if isinstance(v, (int, float)) and v >= 0]
    avg_quality = sum(quality_scores) / len(quality_scores) if quality_scores else 50
    
    # 风险系数
    risk_coeff = 0.5
    if "低风险" in risk_level:
        risk_coeff = 0.8
    elif "轻度" in risk_level:
        risk_coeff = 0.65
    elif "中等" in risk_level:
        risk_coeff = 0.45
    elif "高风险" in risk_level:
        risk_coeff = 0.15
    
    # 基准仓位上限
    base_position = avg_quality * risk_coeff / 100 * 30  # 最高30%仓位
    
    # 生成路线图
    position_cap = max(min(round(base_position, 0), 30), 0)
    
    # 触发条件
    triggers = []
    if avg_quality >= 75:
        triggers.append("正触发：综合质量75分+，可考虑首次建仓")
    if risk_coeff >= 0.6:
        triggers.append("风险可接受：风险等级低或轻度")
    else:
        triggers.append(f"风险限制：当前风险等级较高，仓位应低于{position_cap:.0f}%")
    
    add_triggers = []
    add_triggers.append(f"加仓触发①：股价回调至合理估值区间（安全边际扩大10%+）")
    add_triggers.append(f"加仓触发②：后续季报验证增长逻辑（营收/利润超预期）")
    add_triggers.append(f"加仓触发③：护城河进一步加宽（竞争格局改善）")
    
    reduce_triggers = []
    reduce_triggers.append("减仓触发①：核心护城河被削弱（技术替代/竞争恶化）")
    reduce_triggers.append("减仓触发②：管理层出现大额减持/关联交易异常")
    reduce_triggers.append("减仓触发③：估值膨胀至PE历史90分位以上")
    
    # 追加买入的方案
    scenarios = {
        "强势": f"基本面持续验证，后续财报超预期 → 加仓至{min(position_cap*2, 40):.0f}%",
        "分歧": f"股价回调10-15%但基本面不变 → 在回调低位加仓10%",
        "该跌不跌": f"负面消息但股价不跌 → 考虑加仓5%（市场已验证了风险）"
    }
    
    return {
        "code": code,
        "name": name,
        "current_position_cap": f"{position_cap:.0f}%",
        "quality_score": round(avg_quality, 1),
        "risk_coefficient": round(risk_coeff, 2),
        "confidence": "高" if avg_quality >= 70 else "中" if avg_quality >= 50 else "低",
        "triggers": {
            "base": triggers,
            "add": add_triggers,
            "reduce": reduce_triggers
        },
        "scenarios": scenarios,
        "summary": f"建议仓位上限{position_cap:.0f}%。质量{avg_quality:.0f}分×风险系数{risk_coeff:.2f}。不是固定值，是条件触发路线图。"
    }

if __name__ == "__main__":
    # 测试
    scores = {"商模": 65, "护城河": 70, "财务": 60, "估值": 55}
    result = suggest_position(scores, "轻度风险", "300576", "容大感光")
    print(json.dumps(result, ensure_ascii=False, indent=2))
