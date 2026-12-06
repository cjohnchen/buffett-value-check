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


def _sym(code):
    """统一成腾讯/东财要的带市场前缀代码：600519→sh600519，002979→sz002979"""
    c = str(code).strip().lower().replace(".", "")
    if c.startswith(("sh", "sz", "bj")):
        return c
    if c.startswith(("6", "9")):
        return "sh" + c
    if c.startswith(("0", "2", "3")):
        return "sz" + c
    if c.startswith(("4", "8")):
        return "bj" + c
    return c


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
    url = f"https://qt.gtimg.cn/q={_sym(code)}"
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
        # 腾讯 gtimg 字段位（实测核对 2026-12-06）：
        # 3现价 4昨收 5开 33高 34低 37成交额(万) 38换手 39PE(TTM) 43振幅
        # 44流通市值(亿) 45总市值(亿) 46PB 47涨停价 48跌停价
        def f(i):
            return float(parts[i]) if len(parts) > i and parts[i] not in ("", None) else None
        return {
            "name": parts[1],
            "code": parts[2],
            "price": f(3),
            "yclose": f(4),
            "open": f(5),
            "volume": int(parts[6]) if len(parts) > 6 and parts[6] else None,
            "amount": f(37),
            "high": f(33),
            "low": f(34),
            "pct_change": f(32),
            "turnover_rate": f(38),
            "pe_ttm": f(39),
            "pe_dynamic": f(39),
            "amplitude": f(43),
            "float_mkt_cap": f(44),
            "mkt_cap": f(45),
            "pb": f(46),
            "limit_up": f(47),
            "limit_down": f(48),
            "dividend_yield": None,   # 腾讯该接口不提供股息率
            "high_52w": None,         # 不猜，需要另取 K 线
            "low_52w": None,
        }
    except:
        return None

def _parse_eastmoney(code):
    """拉取东方财富基本面数据（主站被限流时自动切 delay 节点）"""
    sym = _sym(code)
    market = 1 if sym.startswith("sh") else 0
    clean_code = sym[2:]
    secid = f"{market}.{clean_code}"
    fields = ("f43,f44,f45,f46,f47,f48,f57,f58,f60,f84,f85,f86,f162,f168,f169,f170,"
              "f171,f20,f21,f235,f116,f117,f100,f292")
    for host in ("push2.eastmoney.com", "push2delay.eastmoney.com"):
        url = f"https://{host}/api/qt/stock/get?invt=2&fltt=2&secid={secid}&fields={fields}"
        try:
            req = Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://quote.eastmoney.com/"
            })
            with urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            d = (data or {}).get("data")
            if not d:
                continue
            return {
                "name": d.get("f58") or d.get("f84") or "",
                "code": d.get("f57") or clean_code,
                "price": d.get("f43"),
                "pct_change": d.get("f170"),
                "open": d.get("f46"),
                "high": d.get("f44"),
                "low": d.get("f45"),
                "yclose": d.get("f60"),
                "pe_dynamic": d.get("f162"),
                "pe_ttm": d.get("f164"),
                "pb": d.get("f167"),
                "turnover_rate": d.get("f168"),
                "amount": d.get("f48"),
                "volume": d.get("f47"),
                "mkt_cap": round((d.get("f116") or 0) / 1e8, 2) if d.get("f116") else None,
                "total_mkt_cap": d.get("f20"),
                "high_52w": d.get("f174"),
                "low_52w": d.get("f175"),
            }
        except Exception:
            continue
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

# ====== 三张表：东方财富直连优先，emmx 兜底 ======
# 原实现只依赖 ~/.openclaw/skills/em-mx-finance-data，环境里没装就整条数据层失效。
# 现改为直连东方财富公开接口（10 年年报，含 EBIT/折旧），emmx 仅作兜底。

def _annual_rows(code):
    """取东方财富年报 rows（亿元），失败返回 []"""
    try:
        from scripts.eastmoney_fundamentals import fetch_annual_reports
        return fetch_annual_reports(code, years=10)
    except Exception:
        return []


def fetch_income_data(code):
    """利润表概览（近 10 年年报）：report_date / revenue / profit / roe"""
    rows = _annual_rows(code)
    if rows:
        return [{
            "report_date": f"{r['year']}-12-31",
            "revenue": r.get("revenue"),
            "profit": r.get("net_income"),
            "gross_margin": None,
            "roe": None,
        } for r in rows]

    try:
        from scripts.emmx_bridge import fetch_income_data_emmx
        clean = code.replace("sz", "").replace("sh", "")
        return fetch_income_data_emmx(clean)
    except Exception:
        return []


def fetch_balance_data(code):
    """资产负债表（近 10 年年报）：总资产/总负债/流动/商誉/净资产"""
    rows = _annual_rows(code)
    if rows:
        return [{
            "report_date": f"{r['year']}-12-31",
            "total_assets": r.get("total_assets"),
            "total_liab": r.get("total_liab"),
            "current_assets": r.get("current_assets"),
            "current_liab": r.get("current_liab"),
            "goodwill": r.get("goodwill"),
            "net_assets": r.get("equity"),
        } for r in rows]

    try:
        from scripts.emmx_bridge import fetch_balance_data_emmx
        clean = code.replace("sz", "").replace("sh", "")
        return fetch_balance_data_emmx(clean)
    except Exception:
        return []


def fetch_cashflow_data(code):
    """现金流量表（近 10 年年报）：经营现金流/资本支出"""
    rows = _annual_rows(code)
    if rows:
        return [{
            "report_date": f"{r['year']}-12-31",
            "operating_cf": r.get("ocf"),
            "capex": r.get("capex"),
            "depreciation": r.get("depreciation"),
        } for r in rows]

    try:
        from scripts.emmx_bridge import fetch_cashflow_data_emmx
        clean = code.replace("sz", "").replace("sh", "")
        return fetch_cashflow_data_emmx(clean)
    except Exception:
        return []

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

