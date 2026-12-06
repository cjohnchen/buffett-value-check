#!/usr/bin/env python3
"""
AI-Berkshire A6 — 护城河评估 Agent
视角：巴菲特
核心问题：「这公司的护城河深不深、宽不宽？」
v2 — 支持行业分类权重（陈老师指出原模板一刀切，洁净室等工程类企业被低估）
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_income_data, fetch_balance_data

INDUSTRY_MOAT_PROFILES = {
    # 工程/服务型（洁净室、建筑、工程承包等）
    "洁净室": {
        "cert_weight": 25,      # 认证壁垒（极高）
        "switching_weight": 25, # 转换成本（极高）
        "franchise_weight": 20, # 特许经营权/资质
        "brand_weight": 5,      # 品牌不关键
        "efficiency_weight": 10,# 效率一般
        "stability_weight": 15, # 稳定性加分
        "desc": "工程/服务型企业：认证壁垒+转换成本主导"
    },
    "工程": {
        "cert_weight": 20,
        "switching_weight": 20,
        "franchise_weight": 20,
        "brand_weight": 5,
        "efficiency_weight": 15,
        "stability_weight": 20,
        "desc": "工程/服务型企业"
    },
    # 消费品牌型
    "消费": {
        "brand_weight": 30,
        "efficiency_weight": 25,
        "switching_weight": 15,
        "franchise_weight": 10,
        "cert_weight": 0,
        "stability_weight": 20,
        "desc": "消费品牌型：品牌+效率主导"
    },
    # 科技平台型
    "科技": {
        "switching_weight": 30,
        "franchise_weight": 20,
        "brand_weight": 15,
        "efficiency_weight": 15,
        "cert_weight": 5,
        "stability_weight": 15,
        "desc": "科技平台型：转换成本+特许经营权主导"
    },
    # 医药/创新药
    "医药": {
        "cert_weight": 25,
        "franchise_weight": 25,
        "brand_weight": 15,
        "switching_weight": 15,
        "efficiency_weight": 10,
        "stability_weight": 10,
        "desc": "医药型：认证+特许经营权主导"
    },
    # 制造业
    "制造": {
        "efficiency_weight": 25,
        "switching_weight": 20,
        "brand_weight": 15,
        "franchise_weight": 15,
        "cert_weight": 10,
        "stability_weight": 15,
        "desc": "制造型：效率+转换成本主导"
    },
    # 资源/公共事业
    "资源": {
        "franchise_weight": 30,
        "stability_weight": 25,
        "efficiency_weight": 15,
        "brand_weight": 10,
        "switching_weight": 10,
        "cert_weight": 10,
        "desc": "资源/公用型：特许经营权+稳定性主导"
    },
    # 新能源/储能
    "储能": {"brand_weight":10,"efficiency_weight":20,"switching_weight":15,"franchise_weight":20,"cert_weight":15,"stability_weight":20,"desc":"新能源：效率+特许+认证"},
    "新能源": {"brand_weight":10,"efficiency_weight":20,"switching_weight":15,"franchise_weight":20,"cert_weight":15,"stability_weight":20,"desc":"新能源：效率+特许+认证"},
    # AI/光模块/CPO
    "AI": {"brand_weight":10,"efficiency_weight":20,"switching_weight":25,"franchise_weight":15,"cert_weight":15,"stability_weight":15,"desc":"AI：转换成本+效率主导"},
    "光模块": {"brand_weight":10,"efficiency_weight":20,"switching_weight":25,"franchise_weight":15,"cert_weight":15,"stability_weight":15,"desc":"AI/光模块：转换成本+效率主导"},
    # 半导体
    "半导体": {"brand_weight":10,"efficiency_weight":20,"switching_weight":20,"franchise_weight":15,"cert_weight":20,"stability_weight":15,"desc":"半导体：认证+转换成本主导"},
    # 默认（原来的评分方式）
    "default": {
        "brand_weight": 25,
        "efficiency_weight": 25,
        "switching_weight": 20,
        "franchise_weight": 20,
        "cert_weight": 0,
        "stability_weight": 10,
        "desc": "默认：品牌+效率主导（原模板）"
    }
}

def match_industry_profile(industry):
    """匹配行业到最合适的分档"""
    if not industry:
        return "default"
    industry_lower = industry.lower()
    for key, profile in INDUSTRY_MOAT_PROFILES.items():
        if key in industry_lower:
            return key
    # 模糊匹配
    fuzzy = {
        "工程": ["建筑","施工","安装","承包","设备"],
        "洁净": ["洁净","无尘","净化"],
        "消费": ["食品","饮料","家电","服装","家具","白酒","乳业"],
        "科技": ["软件","互联网","云","数据","信息","数字","智能"],
        "医药": ["药","医疗","生物","医","health"],
        "制造": ["制造","机械","装备","零件","部件","电子","光学","汽车"],
        "储能": ["电池","光伏","风电","太阳能","储能"],
        "资源": ["矿","能源","电力","燃气","水务"],
        "半导体": ["芯片","半导体","集成电路"],
        "AI": ["人工智能","ai","大模型","算力"],
    }
    for fkey, keywords in fuzzy.items():
        if any(kw in industry_lower for kw in keywords):
            return fkey
    if "光模块" in industry_lower or "cpo" in industry_lower:
        return "光模块"
    return "default"

def analyze_moat(code, name, industry=""):
    """评估护城河深度——巴菲特视角：四类护城河 + 认证壁垒（v2新增）"""
    
    basic = fetch_company_basic(code)
    income = fetch_income_data(code)
    balance = fetch_balance_data(code)
    
    if not any([basic, income]):
        return {"code": code, "name": name, "error": "数据拉取失败", "industry_profile": industry}
    
    # 提取数据
    gross_margin = None
    roe = None
    net_profit_margin = None
    revenue_5y = []
    profit_5y = []
    goodwill_ratio = None
    debt_ratio = None
    
    if income and len(income) > 0:
        gross_margin = income[0].get('gross_margin')
        roe = income[0].get('roe')
        net_profit_margin = income[0].get('net_margin')
        revenue_5y = [r.get('revenue', 0) or 0 for r in income[:5]]
        profit_5y = [p.get('profit', 0) or 0 for p in income[:5]]
    
    if balance and len(balance) > 0:
        total_assets = balance[0].get('total_assets', 0)
        total_liab = balance[0].get('total_liab', 0)
        goodwill = balance[0].get('goodwill', 0)
        if total_assets and total_assets > 0:
            debt_ratio = total_liab / total_assets
            goodwill_ratio = goodwill / total_assets
    
    # === 匹配行业模板 ===
    profile_key = match_industry_profile(industry)
    profile = INDUSTRY_MOAT_PROFILES.get(profile_key, INDUSTRY_MOAT_PROFILES["default"])
    
    # === 各维度原始评分 ===
    
    # 1. 品牌护城河（用毛利率做代理）
    brand_raw = 0
    if gross_margin is not None:
        if gross_margin >= 70: brand_raw = 100
        elif gross_margin >= 50: brand_raw = 75
        elif gross_margin >= 30: brand_raw = 50
        elif gross_margin >= 15: brand_raw = 25
        else: brand_raw = 0
    
    # 2. 效率/规模护城河（ROE做代理）
    efficiency_raw = 0
    if roe is not None:
        if roe >= 30: efficiency_raw = 100
        elif roe >= 20: efficiency_raw = 75
        elif roe >= 15: efficiency_raw = 50
        elif roe >= 10: efficiency_raw = 25
        else: efficiency_raw = 0
    
    # 3. 转换成本（净利率高度做代理）
    switching_raw = 0
    if net_profit_margin is not None:
        if net_profit_margin >= 25: switching_raw = 100
        elif net_profit_margin >= 15: switching_raw = 75
        elif net_profit_margin >= 8: switching_raw = 50
        elif net_profit_margin >= 3: switching_raw = 25
        else: switching_raw = 0
    
    # 4. 特许经营权（低负债+无大额商誉）
    franchise_raw = 50  # 基础分
    if debt_ratio is not None:
        if debt_ratio < 0.2: franchise_raw += 30
        elif debt_ratio < 0.4: franchise_raw += 15
        elif debt_ratio > 0.7: franchise_raw -= 25
    if goodwill_ratio is not None and goodwill_ratio > 0.3:
        franchise_raw -= 30
    franchise_raw = max(0, min(100, franchise_raw))
    
    # 5. 认证/技术壁垒（v2新增——用毛利率稳定性做代理）
    cert_raw = 50
    if gross_margin is not None:
        if gross_margin >= 60: cert_raw = 90  # 技术壁垒极高
        elif gross_margin >= 40: cert_raw = 70
        elif gross_margin >= 20: cert_raw = 50
        else: cert_raw = 30
    if len(revenue_5y) >= 3 and all(r and r > 0 for r in revenue_5y[:3]):
        cert_raw += 10  # 稳定营收说明技术壁垒在持续产出
    cert_raw = min(cert_raw, 100)
    
    # 6. 稳定性加分
    stability_raw = 0
    if len(profit_5y) >= 5 and all(p and p > 0 for p in profit_5y):
        stability_raw = 100
    elif len(profit_5y) >= 3 and all(p and p > 0 for p in profit_5y[:3]):
        stability_raw = 60
    elif len(profit_5y) >= 3 and sum(1 for p in profit_5y[:3] if p and p > 0) >= 2:
        stability_raw = 30
    
    # === 按行业权重加权 ===
    w = profile
    total_weight = w["brand_weight"] + w["efficiency_weight"] + w["switching_weight"] + w["franchise_weight"] + w["cert_weight"] + w["stability_weight"]
    
    brand_contrib = brand_raw * w["brand_weight"] / 100
    efficiency_contrib = efficiency_raw * w["efficiency_weight"] / 100
    switching_contrib = switching_raw * w["switching_weight"] / 100
    franchise_contrib = franchise_raw * w["franchise_weight"] / 100
    cert_contrib = cert_raw * w["cert_weight"] / 100
    stability_contrib = stability_raw * w["stability_weight"] / 100
    
    total_score = brand_contrib + efficiency_contrib + switching_contrib + franchise_contrib + cert_contrib + stability_contrib
    # 归一化到0-100（总权重可能>100，除一下）
    if total_weight > 100:
        total_score = total_score / total_weight * 100
    
    total_score = min(max(total_score, 0), 100)
    
    # 等级判定
    if total_score >= 80:
        grade = "极深护城河（宽又深）"
    elif total_score >= 65:
        grade = "宽护城河"
    elif total_score >= 50:
        grade = "中等护城河"
    elif total_score >= 35:
        grade = "窄护城河"
    else:
        grade = "无护城河/护城河正在变窄"
    
    # 护城河类型描述
    moat_source = []
    raw_scores = {
        "品牌": brand_raw * w["brand_weight"] / 100,
        "效率": efficiency_raw * w["efficiency_weight"] / 100,
        "转换成本": switching_raw * w["switching_weight"] / 100,
        "特许经营权": franchise_raw * w["franchise_weight"] / 100,
        "认证壁垒": cert_raw * w["cert_weight"] / 100,
        "稳定性": stability_raw * w["stability_weight"] / 100
    }
    # 按贡献度排序
    sorted_sources = sorted(raw_scores.items(), key=lambda x: -x[1])
    for sname, sval in sorted_sources:
        if sval > 0:
            # 只有在权重>0且贡献>0时才列为来源
            wname = f"{sname}_weight"
            wkey_map = {"品牌":"brand_weight","效率":"efficiency_weight","转换成本":"switching_weight","特许经营权":"franchise_weight","认证壁垒":"cert_weight","稳定性":"stability_weight"}
            wk = wkey_map.get(sname)
            if wk and w.get(wk, 0) > 0 and sval > 2:
                moat_source.append(f"{sname}({sval:.0f}分)")
    
    details = {
        "industry_profile": profile_key,
        "profile_desc": profile["desc"],
        "raw_brand": brand_raw,
        "raw_efficiency": efficiency_raw,
        "raw_switching": switching_raw,
        "raw_franchise": franchise_raw,
        "raw_cert": cert_raw,
        "raw_stability": stability_raw,
        "weights": {k: v for k, v in w.items() if k.endswith("_weight")},
        "moat_sources": moat_source
    }
    
    return {
        "code": code,
        "name": name,
        "score": round(total_score, 1),
        "grade": grade,
        "moat_sources": [s.split("(")[0] for s in moat_source],
        "details": details,
        "key_metrics": {
            "gross_margin": gross_margin,
            "roe": roe,
            "net_profit_margin": net_profit_margin,
            "debt_ratio": round(debt_ratio, 2) if debt_ratio else None,
            "goodwill_ratio": round(goodwill_ratio, 2) if goodwill_ratio else None
        },
        "summary": f"护城河评分{total_score:.0f}分，等级：{grade}。行业模板：{profile['desc']}。主要来源：{' | '.join(s.split('(')[0] for s in moat_source[:3]) if moat_source else '无明显护城河'}"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    industry = sys.argv[3] if len(sys.argv) > 3 else ""
    result = analyze_moat(code, name, industry)
    print(json.dumps(result, ensure_ascii=False, indent=2))
