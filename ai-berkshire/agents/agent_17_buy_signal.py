#!/usr/bin/env python3
"""
AI-Berkshire A17 — 买点信号 Agent
核心：三方案买点——强势跟随、分歧低吸、该跌不跌
"""

import sys, json, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data

def analyze_buy_signal(code, name, agent_scores=None):
    """生成三种买点方案"""
    
    basic = fetch_company_basic(code)
    val = fetch_valuation_data(code)
    
    price = basic.get('price') if basic else None
    pct_change = basic.get('pct_change') if basic else None
    pe = val.get('pe_dynamic') if val else None
    mkt_cap = val.get('mkt_cap') if val else None
    turnover = basic.get('turnover_rate') if basic else None
    high_52w = val.get('high_52w') if val else None
    low_52w = val.get('low_52w') if val else None
    
    # 方案一：强势跟随
    follow_trigger = None
    follow_stop = None
    if pct_change is not None and pct_change > 0:
        follow_trigger = f"明日30分开盘点不破今日收盘价{price}，且开盘30分钟内站稳"
        follow_stop = f"跌破今收{price}的-2%（即{round(price*0.98,2) if price else 'N/A'}）止损"
    elif pct_change is not None:
        follow_trigger = f"需要等止跌信号，当前日跌{pct_change:.1f}%不适合强势跟随"
        follow_stop = "N/A（当前不适用）"
    
    # 方案二：分歧低吸
    dip_trigger = None
    dip_stop = None
    dip_price = None
    # 用PE vs 52周低点做低吸参考
    if price and low_52w and low_52w > 0:
        dist_from_low = (price - low_52w) / low_52w * 100
        if dist_from_low < 10:
            dip_trigger = f"距52周低点仅{dist_from_low:.1f}%，接近底部区域，缩量企稳可低吸"
            dip_price = f"{round(low_52w*1.05, 2)}附近"
        else:
            dip_price = f"{round(low_52w*1.1, 2)}（近52周低点+10%）"
            dip_trigger = f"回踩至{dip_price}附近且缩量企稳"
        dip_stop = f"跌破52周低点{low_52w}（即{round(price*0.93,2) if price else 'N/A'}）止损"
    
    # 方案三：该跌不跌
    not_fall_trigger = None
    if pct_change is not None and pct_change > 0 and turnover is not None and turnover < 5:
        not_fall_trigger = "低换手率阳线，抛压轻，该跌不跌信号弱"
    elif pct_change is not None and pct_change > 0 and turnover is not None and turnover > 10:
        not_fall_trigger = "放量上涨，市场认可度高，可考虑追强"
    elif pct_change is not None and pct_change > 3 and pct_change < 7:
        not_fall_trigger = "温和放量上涨，存在该跌不跌的可能性"
    
    return {
        "code": code,
        "name": name,
        "price": price,
        "scenarios": {
            "强势跟随": {
                "适用": bool(pct_change and pct_change > 0),
                "触发条件": follow_trigger,
                "止损": follow_stop
            },
            "分歧低吸": {
                "适用": True,
                "触发条件": dip_trigger,
                "参考买价": dip_price,
                "止损": dip_stop
            },
            "该跌不跌": {
                "适用": bool(pct_change and pct_change > 3),
                "触发条件": not_fall_trigger,
                "止损": f"跌破买价的-3%止损"
            }
        },
        "summary": f"三方案已就绪。当前价格{price}，今日{'涨' if pct_change and pct_change > 0 else '跌'}{abs(pct_change) if pct_change else 0:.1f}%。买点需要结合大盘环境+板块共振综合判断。"
    }

if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    result = analyze_buy_signal(code, name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
