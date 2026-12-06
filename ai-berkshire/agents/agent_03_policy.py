#!/usr/bin/env python3
"""
AI-Berkshire A3 — 政策方向映射 Agent
核心：「政策支持vs压制的行业」
"""

import sys, json

# 当前政策主线数据库（可迭代更新）
POLICY_MATRIX = {
    "强力支持（5年规划明确）": {
        "半导体/芯片": "国家大基金持续投入，国产替代",
        "人工智能": "AI基础设施建设，新质生产力",
        "新能源汽车": "电动车渗透率目标+出口支持",
        "光伏/风电": "双碳目标不变，但需要注意产能过剩",
    },
    "支持（中长期政策利好）": {
        "高端装备/机器人": "智能制造+人口替代逻辑",
        "航空航天/大飞机": "C919商飞+低空经济",
        "创新药": "医保谈判边际改善+创新药出海",
        "数据要素/数字经济": "数据资产化政策逐步落地",
    },
    "中性（市场化为主）": {
        "消费": "刺激消费政策但有挤出效应",
        "家电": "以旧换新政策，但天花板接近",
        "化工": "供给侧改革红利消退",
    },
    "压制/限制": {
        "房地产开发": "三道红线+房住不炒主基调不变",
        "教培": "双减政策未松绑",
        "互联网平台": "监管常态化但已不是强力打压",
        "游戏": "版号限制+防沉迷",
    }
}

def analyze_policy(industry=""):
    """分析指定行业在当前政策环境下的定位"""
    
    if not industry:
        # 输出政策全景
        result = {"industry": "", "matched": []}
        lines = []
        for level, industries in POLICY_MATRIX.items():
            lines.append(f"\n**{level}**")
            result['matched'].append({"level": level, "industries": list(industries.keys())})
            for name, desc in industries.items():
                lines.append(f"- {name}: {desc}")
        return {
            "industry": "",
            "policy_landscape": POLICY_MATRIX,
            "report": "\n".join(lines),
            "summary": "政策全景已输出，具体行业需进一步分析"
        }
    
    # 匹配行业
    matched_level = None
    matched_desc = None
    for level, industries in POLICY_MATRIX.items():
        for name, desc in industries.items():
            if any(kw in industry for kw in name.split('/')) or any(kw in name for kw in industry.split('/')):
                matched_level = level
                matched_desc = desc
                break
    
    policy_score = 0
    if matched_level:
        if "强力支持" in matched_level:
            policy_score = 80
        elif matched_level in ["支持"]:
            policy_score = 65
        elif matched_level in ["中性"]:
            policy_score = 50
        elif "压制" in matched_level:
            policy_score = 20
    
    return {
        "industry": industry,
        "policy_level": matched_level or "未匹配到明确定位",
        "policy_detail": matched_desc or "",
        "policy_score": policy_score,
        "summary": f"政策定位：{matched_level or '未明确'}。{matched_desc or '建议查看政策全景做进一步判断'}"
    }

if __name__ == "__main__":
    industry = sys.argv[1] if len(sys.argv) > 1 else ""
    result = analyze_policy(industry)
    print(json.dumps(result, ensure_ascii=False, indent=2))
