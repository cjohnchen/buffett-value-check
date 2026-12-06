#!/usr/bin/env python3
"""
AI-Berkshire A2 — 产业趋势判断 Agent（李录视角）
核心：「未来5-10年结构性变化的方向」
定位：阶段一 —— 行业筛选
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic

# 结构性趋势清单（硬编码主要趋势，可迭代更新）
STRUCTURAL_TRENDS = {
    "新能源": {
        "keywords": ["锂电", "光伏", "风电", "储能", "氢能", "新能源"],
        "driver": "碳中和 + 能源安全",
        "horizon": "10-15年",
        "confidence": "确定性强"
    },
    "半导体国产化": {
        "keywords": ["半导体", "芯片", "光刻", "设备", "材料", "EDA", "封测"],
        "driver": "美国技术封锁 + 国内自主可控",
        "horizon": "10年",
        "confidence": "确定性强"
    },
    "AI基础设施": {
        "keywords": ["AI", "算力", "服务器", "GPU", "大模型", "数据中心"],
        "driver": "AI应用爆发 + 算力需求",
        "horizon": "5-10年",
        "confidence": "确定性强"
    },
    "高端制造": {
        "keywords": ["机器人", "数控", "工控", "自动化", "工业母机"],
        "driver": "人口老龄化 + 制造业升级",
        "horizon": "10年",
        "confidence": "较强"
    },
    "医药创新": {
        "keywords": ["创新药", "CXO", "生物制药", "基因", "医疗器械"],
        "driver": "老龄化 + 医保支付结构改变",
        "horizon": "10-15年",
        "confidence": "较强（但需甄别）"
    },
    "消费升级/品牌化": {
        "keywords": ["白酒", "调味品", "乳业", "家电", "运动"],
        "driver": "人均GDP突破 + 消费结构变化",
        "horizon": "长期",
        "confidence": "结构性但分散"
    },
    "航空航天": {
        "keywords": ["航空", "航天", "大飞机", "卫星"],
        "driver": "国产大飞机 + 低空经济 + 卫星互联网",
        "horizon": "10年",
        "confidence": "政策驱动，中等"
    }
}

def analyze_industry_trend(industry_name=""):
    """分析指定行业的长期趋势定位"""
    
    related_trends = []
    
    if industry_name:
        for trend_name, trend_info in STRUCTURAL_TRENDS.items():
            if any(kw in industry_name for kw in trend_info["keywords"]):
                related_trends.append(trend_name)
    
    if not related_trends:
        # 如果无法匹配，列出所有结构性趋势作为参考
        all_trends = []
        for name, info in STRUCTURAL_TRENDS.items():
            all_trends.append({
                "trend": name,
                "driver": info["driver"],
                "horizon": info["horizon"],
                "confidence": info["confidence"]
            })
        return {
            "industry": industry_name,
            "matched_trends": [],
            "message": f"未匹配到明确的长期结构性趋势。以下为当前主要趋势，供参考对照：",
            "all_structural_trends": all_trends
        }
    
    results = []
    for t in related_trends:
        info = STRUCTURAL_TRENDS[t]
        results.append({
            "trend": t,
            "driver": info["driver"],
            "horizon": info["horizon"],
            "confidence": info["confidence"]
        })
    
    return {
        "industry": industry_name,
        "matched_trends": results,
        "structural_relevance": len(results) >= 1,
        "message": f"该行业与{len(results)}个结构性趋势相关（{'、'.join(t['trend'] for t in results)}），长期逻辑存在。"
    }

if __name__ == "__main__":
    industry = sys.argv[1] if len(sys.argv) > 1 else ""
    result = analyze_industry_trend(industry)
    print(json.dumps(result, ensure_ascii=False, indent=2))
