#!/usr/bin/env python3
"""
AI-Berkshire A15 — 卖出条件 Agent（闭环）
核心：「什么情况下必须卖？」
覆盖：基本面恶化/估值过度/逻辑破坏/纪律止损
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def set_exit_conditions(code="", name="", score=50, pe=None, industry=""):
    """预设卖出条件清单"""
    
    conditions = []
    
    # 根据质量分设定卖出严格度
    # V5 修正：价格止损只对低质量/破例仓适用。好生意跌价是加仓议题，不是卖出议题（1987/1993 年信）
    if score < 40:
        conditions.append({
            "type": "止损",
            "condition": "破例仓：-12% 无条件走，且不许补仓摊薄",
            "reason": "低质量标的，允许的只有交易纪律，不是价值判断"
        })
    else:
        conditions.append({
            "type": "纪律",
            "condition": "不设机械价格止损；连续两个季度七问出现「1 红」或「2 黄」才进入卖出评估",
            "reason": "巴菲特：股价下跌本身不是卖出理由（1987 三只永久持股即使明显高估也不卖）"
        })
    
    # 基本面卖出条件
    conditions.append({
        "type": "基本面",
        "condition": "核心护城河被削弱（技术替代/竞争格局恶化/管理层大额减持）",
        "reason": "买入的逻辑变了，必须卖"
    })
    conditions.append({
        "type": "基本面",
        "condition": "连续2个季度营收下滑+利润下滑",
        "reason": "增长逻辑不再成立"
    })
    conditions.append({
        "type": "基本面",
        "condition": "资产负债率从<40%飙升到>60%",
        "reason": "管理层风险偏好急剧上升"
    })
    
    # 估值卖出条件
    if pe and pe > 0:
        conditions.append({
            "type": "估值",
            "condition": f"PE突破{(pe * 1.5):.0f}倍（买入时的1.5倍）",
            "reason": "估值泡沫化，落袋为安"
        })
    else:
        conditions.append({
            "type": "估值",
            "condition": "PE超过行业历史90分位",
            "reason": "估值极端高估"
        })
    
    # 逻辑失效卖出条件
    conditions.extend([
        {
            "type": "逻辑失效",
            "condition": "出现了做空报告/财务造假质疑（即使未证实）",
            "reason": "先出来观望，不赌"
        },
        {
            "type": "逻辑失效",
            "condition": "行业出现颠覆性技术替代",
            "reason": "之前护城河可能一夜消失"
        },
        {
            "type": "组合管理",
            "condition": "单票盈利超过总仓位的50%",
            "reason": "盈利再大也不是必须持有，适当减仓"
        },
        {
            "type": "组合管理",
            "condition": "发现更好的投资机会（换仓）",
            "reason": "机会成本原则"
        }
    ])
    
    return {
        "code": code,
        "name": name,
        "score": score,
        "exit_conditions": conditions,
        "summary": f"已设定{len(conditions)}条卖出条件。最长持有期：只要条件不触发就持有。"
    }


# ===== V5：巴菲特四问决策树（替代价格止损为默认） =====
def buffett_exit_tree(code="", name="", cls="B", price=None, value_low=None, value_high=None,
                      cash_needed_3y=False, business_broken=False, industry_cycle=False,
                      mgmt_broken=False, better_idea=None):
    """
    严格按树走，不许凭感觉。返回 (结论, 路径, 动作)。
    cls: A/B/C 分类（来自 A20 闸门）；value_low/high: 内在价值下沿/上沿
    """
    path = []

    q1 = "三年内要用这笔钱" if cash_needed_3y else "三年内不动用这笔钱"
    path.append(f"Q1 {q1} → " + ("卖（并承认这是用错了钱）" if cash_needed_3y else "继续"))
    if cash_needed_3y:
        return ("卖", path, "一次性卖出，不等反弹；这笔钱本不该进股市。")

    path.append("Q2 企业坏了吗 → " + ("是" if business_broken else "否"))
    if business_broken:
        path.append("Q2a 是否全行业周期 → " + ("是" if industry_cycle else "否（只有它坏/被替代）"))
        if industry_cycle:
            return ("不卖（甚至加仓）", path, "周期不是结构。用「周期 vs 结构三问」再确认一次：全行业同降？降价能否恢复原回报？有无替代方案被大规模采用？")
        return ("卖完", path, "一次卖完，不等反弹。结构性问题不会靠时间修复。")

    path.append("Q3 管理层失信 → " + ("是" if mgmt_broken else "否"))
    if mgmt_broken:
        return ("立刻清仓", path, "占用资金/造假迹象/承诺连续三年不兑现且口径年年变——一条即走。")

    over = None
    if price and value_high:
        over = price > value_high
    path.append("Q4 价格超过内在价值上沿 → " + ("是" if over else ("否" if over is False else "无法判定（缺内在价值）")))
    if over:
        return ("分批卖 1/3—1/2", path, "只卖一部分；A 类好生意即使高估也不清仓（1987 三只永久持股的做法）。")

    path.append("Q5 有明显更低估更确定的机会 → " + ("是" if better_idea else "否"))
    if better_idea:
        return ("换", path, "须先过三道门槛：新标的严格更优、折扣至少多 15 个点、换手成本×2 < 预期年化差×持有年数。")
    return ("不卖", path, "回到季度七问。没有触发任何一个合法理由，就不动。")


def build_exit_plan(code="", name="", cls="B", **kw):
    """V5 主入口：决策树 + 季度七问 + 五问持股卡，合成一张卖出计划"""
    tree = buffett_exit_tree(code=code, name=name, cls=cls, **kw)
    stop_rule = {
        "A": "不设价格止损。A 类好生意跌 30% 是加仓议题，不是卖出议题（前提：季度七问未亮红灯）。",
        "B": "不设机械止损。连续两个季度七问出现 1 红或 2 黄，才进入卖出评估。",
        "C": "不买。若已持有（破例仓），-12% 无条件走，并且不许补仓摊薄。",
    }.get(cls, "按分类决定。")

    return {
        "code": code,
        "name": name,
        "class": cls,
        "verdict": tree[0],
        "path": tree[1],
        "action": tree[2],
        "stop_loss_policy": stop_rule,
        "quarterly_7q": [
            "1 还在用同样方式赚钱吗（主营构成占比）",
            "2 护城河变宽还是变窄（毛利率/提价/份额）",
            "3 ROIC 还在原档位吗",
            "4 赚的是不是现金（OCF/净利）",
            "5 负债变危险了吗",
            "6 股东权益被稀释了吗",
            "7 管理层在做什么（回购价/增减持/并购）",
        ],
        "illegal_reasons": ["涨多了落袋为安", "持有久了", "听说利空", "大盘要跌", "想追涨得快的", "已经亏了"],
        "summary": f"决策树结论：{tree[0]}。{tree[2]} 止损政策：{stop_rule}",
    }


if __name__ == "__main__":
    result = set_exit_conditions(code=sys.argv[1] if len(sys.argv) > 1 else "", score=50)
    print(json.dumps(result, ensure_ascii=False, indent=2))
