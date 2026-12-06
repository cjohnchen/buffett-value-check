#!/usr/bin/env python3
"""
AI-Berkshire A11 — 竞争格局扫描 Agent（巴菲特视角）
核心：「行业天花板在哪？存量还是增量博弈？」
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data

# 行业竞争格局参考（可迭代更新）
INDUSTRY_PROFILES = {
    "白酒": {"stage": "成熟期", "concentration": "高（CR5>40%）", "pricing_power": "强", "nature": "品牌驱动"},
    "家电": {"stage": "成熟期", "concentration": "高（CR5>60%）", "pricing_power": "强", "nature": "品牌+渠道驱动"},
    "光伏": {"stage": "成熟早期", "concentration": "中等（CR5 20-40%）", "pricing_power": "弱（同质化竞争）", "nature": "成本驱动"},
    "锂电池": {"stage": "成长期", "concentration": "高（CR3>70%）", "pricing_power": "中等", "nature": "技术+规模驱动"},
    "半导体设备": {"stage": "成长期", "concentration": "中等", "pricing_power": "强（国产替代红利）", "nature": "技术+政策驱动"},
    "创新药": {"stage": "成长期", "concentration": "分散", "pricing_power": "管线决定", "nature": "研发驱动"},
    "AI算力": {"stage": "爆发期", "concentration": "高（英伟达级全球垄断）", "pricing_power": "极强", "nature": "技术+生态驱动"},
}

def analyze_competition(code, name, industry=""):
    """扫描竞争格局"""
    
    basic = fetch_company_basic(code)
    val = fetch_valuation_data(code)
    
    mkt_cap = val.get('mkt_cap') if val else None
    pe = val.get('pe_dynamic') if val else None
    
    score = 50
    
    industry_profile = INDUSTRY_PROFILES.get(industry, None)
    
    # 维度1：行业阶段判断
    if industry_profile:
        stage = industry_profile["stage"]
        if stage in ["爆发期", "成长期"]:
            score += 10
        elif stage == "成熟期":
            score += 5  # 稳定但增长有限
    else:
        # 用PE做代理判断
        if pe and pe > 50:
            score += 5  # 高PE通常意味着市场看好行业增长
        elif pe and pe < 12:
            score -= 3  # 低PE可能是夕阳行业
    
    # 维度2：市占率（用市值做代理）
    if mkt_cap is not None:
        if mkt_cap > 1000:
            score += 10  # 大市值=行业内地位高
        elif mkt_cap > 200:
            score += 3
    
    # 维度3：进入壁垒（用毛利率做参考）
    if basic:
        margin = None
        if basic.get('gross_margin'):
            margin = basic.get('gross_margin')
        if margin is not None:
            if margin >= 50:
                score += 15
            elif margin >= 30:
                score += 8
    
    ts = min(max(score, 0), 100)
    
    result = {
        "code": code,
        "name": name,
        "score": ts,
        "industry": industry,
        "industry_profile": industry_profile
    }
    
    if industry_profile:
        result.update({
            "stage": industry_profile["stage"],
            "concentration": industry_profile["concentration"],
            "pricing_power": industry_profile["pricing_power"],
            "competition_nature": industry_profile["nature"],
            "summary": f"行业：{industry}，处于{industry_profile['stage']}，集中度{industry_profile['concentration']}，议价力{industry_profile['pricing_power']}"
        })
    else:
        result.update({
            "message": "该行业的具体竞争格局数据待补充",
            "summary": f"竞争格局评分{ts}/100"
        })
    
    return result

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    industry = sys.argv[3] if len(sys.argv) > 3 else ""
    result = analyze_competition(code, name, industry)
    print(json.dumps(result, ensure_ascii=False, indent=2))
