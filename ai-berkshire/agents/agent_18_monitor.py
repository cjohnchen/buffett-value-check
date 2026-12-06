#!/usr/bin/env python3
"""
AI-Berkshire A18 — 监控指标 Agent
核心：「哪些变量变了需要重新评估？」
"""

import sys, json

def generate_monitor(code="", name="", industry=""):
    """生成持仓期需要持续跟踪的指标清单"""
    
    general_monitors = [
        {
            "category": "财报",
            "items": [
                "每季度营收同比增速是否维持",
                "毛利率是否下滑超过3个百分点",
                "经营现金流是否持续为正",
                "应收账款/营收比是否上升"
            ],
            "frequency": "季度"
        },
        {
            "category": "行业",
            "items": [
                "行业整体增速是否符合预期",
                "竞争格局是否恶化（新进入者/价格战）",
                "上下游价格是否有重大变化",
                "行业政策有无转向信号"
            ],
            "frequency": "月度"
        },
        {
            "category": "公司行为",
            "items": [
                "管理层是否出现大额减持",
                "是否有大规模增发/配股计划",
                "是否有关联交易异常",
                "是否有股权质押风险"
            ],
            "frequency": "持续"
        },
        {
            "category": "估值",
            "items": [
                "PE是否超过买入时的150%",
                "PB是否突破历史极值",
                "股息率是否低于买入时的60%"
            ],
            "frequency": "月度"
        },
        {
            "category": "宏观",
            "items": [
                "利率方向是否转向紧缩",
                "行业监管是否有重大变化",
                "中美关系等外部变量"
            ],
            "frequency": "按需"
        }
    ]
    
    return {
        "code": code,
        "name": name,
        "monitors": general_monitors,
        "monitor_count": sum(len(m['items']) for m in general_monitors),
        "summary": f"共{sum(len(m['items']) for m in general_monitors)}项监控指标，覆盖财报/行业/公司行为/估值/宏观五个维度。"
    }

if __name__ == "__main__":
    result = generate_monitor(code=sys.argv[1] if len(sys.argv) > 1 else "")
    print(json.dumps(result, ensure_ascii=False, indent=2))
