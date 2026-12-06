#!/usr/bin/env python3
"""
AI-Berkshire 数据获取层
统一的数据获取模块，所有Agent共用
数据源：腾讯gtimg + 新浪财经 + 东方财富push2
"""

import json, re
from urllib.request import Request, urlopen
from urllib.error import URLError

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://finance.sina.com.cn"
}

def _fetch(url, timeout=10):
    """通用网络请求"""
    try:
        req = Request(url, headers=HEADERS)
        with urlopen(req, timeout=timeout) as resp:
            return resp.read().decode('utf-8', errors='replace')
    except Exception as e:
        return None

def _parse_gtimg(code):
    """拉取腾讯行情数据，返回dict"""
    url = f"https://web.sqt.gtimg.cn/q={code}"
    text = _fetch(url)
    if not text:
        return None
    try:
        import codecs
        # gbk解码
        raw = urlopen(Request(url, headers=HEADERS), timeout=10).read()
        text = raw.decode('gbk', errors='replace')
        parts = text.split('~')
        if len(parts) < 50:
            return None
        return {
            "name": parts[1],
            "code": parts[2],
            "price": float(parts[3]) if parts[3] else None,
            "yclose": float(parts[4]) if parts[4] else None,
            "open": float(parts[5]) if parts[5] else None,
            "volume": int(parts[6]) if parts[6] else None,
            "amount": float(parts[37]) if parts[37] else None,
            "high": float(parts[33]) if parts[33] else None,
            "low": float(parts[34]) if parts[34] else None,
            "pct_change": float(parts[32]) if parts[32] else None,
            "turnover_rate": float(parts[38]) if parts[38] else None,
            "pe_dynamic": float(parts[52]) if len(parts) > 52 and parts[52] else None,
            "pe_ttm": float(parts[52]) if len(parts) > 52 and parts[52] else None,  # TTM PE
            "mkt_cap": float(parts[45]) if len(parts) > 45 and parts[45] else None,
            "pb": float(parts[47]) if len(parts) > 47 and parts[47] else None,
            "dividend_yield": float(parts[43]) if len(parts) > 43 and parts[43] else None,
            "high_52w": float(parts[40]) if len(parts) > 40 and parts[40] else None,
            "low_52w": float(parts[41]) if len(parts) > 41 and parts[41] else None,
        }
    except:
        return None

def _parse_eastmoney(code):
    """拉取东方财富基本面数据"""
    # 统一代码格式：去掉前缀
    clean_code = code.replace("sz", "").replace("sh", "").replace(".", "")
    market = 1 if code.startswith("sh") or code.startswith("6") else 0
    secid = f"{market}.{clean_code}"
    
    url = f"https://push2.eastmoney.com/api/qt/stock/get?invt=2&fltt=2&secid={secid}&fields=f43,f44,f45,f46,f47,f48,f57,f58,f60,f84,f85,f86,f162,f168,f169,f170,f171,f20,f21,f235,f116,f117,f100,f292"
    try:
        req = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://quote.eastmoney.com/"
        })
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get('data'):
                d = data['data']
                return {
                    "name": d.get('f84', ''),
                    "code": d.get('f57', ''),
                    "price": d.get('f43'),
                    "pct_change": d.get('f170'),
                    "pe_dynamic": d.get('f162'),
                    "total_mkt_cap": d.get('f20'),
                    "turnover_rate": d.get('f168'),
                    "amount": d.get('f48'),
                    "volume": d.get('f47'),
                }
    except:
        pass
    return None

# ====== 公用导出函数 ======

def fetch_company_basic(code):
    """拉取公司基本信息"""
    data = _parse_gtimg(code)
    if not data:
        data = _parse_eastmoney(code)
    return data

def fetch_valuation_data(code):
    """拉取估值相关数据"""
    data = _parse_gtimg(code)
    if not data:
        return None
    return {
        "pe_dynamic": data.get("pe_dynamic"),
        "pe_ttm": data.get("pe_ttm"),
        "pb": data.get("pb"),
        "ps": None,  # 腾讯无PS
        "dividend_yield": data.get("dividend_yield"),
        "mkt_cap": data.get("mkt_cap"),
        "price": data.get("price"),
        "high_52w": data.get("high_52w"),
        "low_52w": data.get("low_52w"),
    }

def fetch_price_data(code):
    """拉取股价数据"""
    return _parse_gtimg(code)

def fetch_income_data(code):
    """拉取利润表概览数据（最近5期）—— 通过emmx桥接"""
    from scripts.emmx_bridge import fetch_income_data_emmx
    clean = code.replace("sz", "").replace("sh", "")
    return fetch_income_data_emmx(clean)

def fetch_balance_data(code):
    """拉取资产负债表数据（最近5期）—— 通过emmx桥接"""
    from scripts.emmx_bridge import fetch_balance_data_emmx
    clean = code.replace("sz", "").replace("sh", "")
    return fetch_balance_data_emmx(clean)

def fetch_cashflow_data(code):
    """拉取现金流量表数据（最近5期）—— 通过emmx桥接"""
    from scripts.emmx_bridge import fetch_cashflow_data_emmx
    clean = code.replace("sz", "").replace("sh", "")
    return fetch_cashflow_data_emmx(clean)

def fetch_sector_data(code):
    """拉取所属行业/板块数据"""
    return {}

if __name__ == "__main__":
    import sys
    code = sys.argv[1] if len(sys.argv) > 1 else "sz300576"
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    
    print("=== 实时行情 ===")
    basic = fetch_company_basic(code)
    if basic:
        for k, v in basic.items():
            print(f"  {k}: {v}")
    else:
        print("  获取失败")
    
    print("\n=== 估值数据 ===")
    val = fetch_valuation_data(code)
    if val:
        for k, v in val.items():
            print(f"  {k}: {v}")
