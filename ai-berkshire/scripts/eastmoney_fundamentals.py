#!/usr/bin/env python3
"""
东方财富公开财报接口直连 —— 不依赖任何外部 skill / Token

背景：原 emmx_bridge.py 依赖 ~/.openclaw/skills/em-mx-finance-data，本机没有就整条数据层失效。
本模块直接调东方财富 datacenter 公开接口，拉 A 股年报三张表 + 分红 + 实时市值，
输出统一 rows（单位：亿元），供 buffett_core / buffett-value-check 使用。

数据源（均为公开只读接口）：
  利润表   RPT_F10_FINANCE_GINCOME
  资产负债表 RPT_F10_FINANCE_GBALANCE
  现金流量表 RPT_F10_FINANCE_GCASHFLOW
  分红     RPT_SHAREBONUS_DET
  行情     腾讯 qt.gtimg.cn

用法：
  python3 eastmoney_fundamentals.py 600519            # 打印近 10 年年报
  python3 eastmoney_fundamentals.py 600519 --json     # 输出 JSON（可直接喂 buffett_check.py）
"""

import json, os, re, time, urllib.parse, urllib.request

BASE = "https://datacenter.eastmoney.com/api/data/v1/get"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://emweb.securities.eastmoney.com/",
}
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
CACHE_TTL = 86400  # 24 小时


# ---------- 代码归一化 ----------
def normalize_code(code):
    """'sh600519' / '600519.SH' / '600519' → (secucode, secid, gtimg)

    沪市 6/9 开头 → secid 前缀 1；深市 0/2/3、北交所 4/8/92 开头 → 前缀 0
    """
    s = str(code).strip().upper()
    m = re.search(r"(\d{6})", s)
    if not m:
        raise ValueError(f"无法识别股票代码: {code}")
    digits = m.group(1)

    # 北交所新代码段 920xxx 以 9 开头，不能落到「9→沪市」分支（900xxx 才是沪 B）
    if s.startswith("BJ") or s.endswith(".BJ") or digits[0] in "48" or digits[:2] == "92":
        market, suffix, gt = 0, "BJ", "bj"
    elif s.startswith("SH") or s.endswith(".SH") or digits[0] in "69":
        market, suffix, gt = 1, "SH", "sh"
    else:
        market, suffix, gt = 0, "SZ", "sz"
    return f"{digits}.{suffix}", f"{market}.{digits}", f"{gt}{digits}"


# ---------- 网络与缓存 ----------
def _fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _query(report_name, columns, flt, page_size=20):
    """通用 datacenter 查询，返回 data 列表（无数据返回 []）"""
    url = (
        f"{BASE}?reportName={report_name}&columns={columns}"
        f"&filter={urllib.parse.quote(flt)}"
        f"&pageNumber=1&pageSize={page_size}"
        f"&sortColumns=REPORT_DATE&sortTypes=-1"
    )
    try:
        d = _fetch_json(url)
        result = d.get("result") or {}
        return result.get("data") or []
    except Exception:
        return []


def _cache_path(key):
    return os.path.join(CACHE_DIR, f"em_{key}.json")


def _cache_read(key):
    p = _cache_path(key)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if time.time() - d.get("ts", 0) < CACHE_TTL:
            return d.get("data")
    except Exception:
        pass
    return None


def _cache_write(key, data):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(_cache_path(key), "w", encoding="utf-8") as f:
        json.dump({"ts": time.time(), "data": data}, f, ensure_ascii=False)


# ---------- 数值转换（元 → 亿元） ----------
def _yi(v, default=None):
    """元 → 亿元；None/空 → default"""
    if v is None or v == "" or v == "-":
        return default
    try:
        return round(float(v) / 1e8, 4)
    except (TypeError, ValueError):
        return default


def _num(v, default=None):
    if v is None or v == "" or v == "-":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# ---------- 三张表 ----------
INC_COLS = (
    "REPORT_DATE,REPORT_TYPE,TOTAL_OPERATE_INCOME,OPERATE_INCOME,OPERATE_PROFIT,"
    "TOTAL_PROFIT,FINANCE_EXPENSE,INTEREST_EXPENSE,PARENT_NETPROFIT,NETPROFIT"
)
BAL_COLS = (
    "REPORT_DATE,TOTAL_ASSETS,TOTAL_LIABILITIES,TOTAL_CURRENT_ASSETS,TOTAL_CURRENT_LIAB,"
    "ACCOUNTS_RECE,NOTE_ACCOUNTS_RECE,INVENTORY,ACCOUNTS_PAYABLE,NOTE_ACCOUNTS_PAYABLE,"
    "FIXED_ASSET,GOODWILL,TOTAL_PARENT_EQUITY,TOTAL_EQUITY,SHARE_CAPITAL"
)
CF_COLS = (
    "REPORT_DATE,NETCASH_OPERATE,CONSTRUCT_LONG_ASSET,FA_IR_DEPR,IA_AMORTIZE,"
    "LPE_AMORTIZE,ASSIGN_DIVIDEND_PORFIT"
)

# 金融业三套专用模板（银行/保险/券商），字段同名，用最小列集避免请求不存在字段
FIN_INC_COLS = (
    "REPORT_DATE,REPORT_TYPE,OPERATE_INCOME,OPERATE_PROFIT,TOTAL_PROFIT,"
    "PARENT_NETPROFIT,NETPROFIT"
)
FIN_BAL_COLS = (
    "REPORT_DATE,TOTAL_ASSETS,TOTAL_LIABILITIES,FIXED_ASSET,GOODWILL,"
    "TOTAL_PARENT_EQUITY,TOTAL_EQUITY,SHARE_CAPITAL"
)
FIN_CF_COLS = (
    "REPORT_DATE,NETCASH_OPERATE,CONSTRUCT_LONG_ASSET,FA_IR_DEPR,IA_AMORTIZE,LPE_AMORTIZE"
)

SCHEMAS = {
    "general": {
        "income": ("RPT_F10_FINANCE_GINCOME", INC_COLS),
        "balance": ("RPT_F10_FINANCE_GBALANCE", BAL_COLS),
        "cashflow": ("RPT_F10_FINANCE_GCASHFLOW", CF_COLS),
    },
    "bank": {
        "income": ("RPT_F10_FINANCE_BINCOME", FIN_INC_COLS),
        "balance": ("RPT_F10_FINANCE_BBALANCE", FIN_BAL_COLS),
        "cashflow": ("RPT_F10_FINANCE_BCASHFLOW", FIN_CF_COLS),
    },
    "insurance": {
        "income": ("RPT_F10_FINANCE_IINCOME", FIN_INC_COLS),
        "balance": ("RPT_F10_FINANCE_IBALANCE", FIN_BAL_COLS),
        "cashflow": ("RPT_F10_FINANCE_ICASHFLOW", FIN_CF_COLS),
    },
    "security": {
        "income": ("RPT_F10_FINANCE_SINCOME", FIN_INC_COLS),
        "balance": ("RPT_F10_FINANCE_SBALANCE", FIN_BAL_COLS),
        "cashflow": ("RPT_F10_FINANCE_SCASHFLOW", FIN_CF_COLS),
    },
}

FINANCIAL_KINDS = ("bank", "insurance", "security")


def _annual(report_name, columns, secucode, years):
    flt = f'(SECUCODE="{secucode}")(REPORT_TYPE="年报")'
    rows = _query(report_name, columns, flt, page_size=max(years + 2, 12))
    return [r for r in rows if str(r.get("REPORT_DATE", ""))[5:10] == "12-31"][:years]


def fetch_dividends(secucode, code6, years=12):
    """按报告年度汇总现金分红总额（亿元）"""
    flt = f'(SECUCODE="{secucode}")'
    cols = "REPORT_DATE,PRETAX_BONUS_RMB,IMPL_PLAN_PROFILE,ASSIGN_PROGRESS"
    rows = _query("RPT_SHAREBONUS_DET", cols, flt, page_size=60)
    out = {}
    for r in rows:
        rd = str(r.get("REPORT_DATE") or "")[:10]
        per10 = _num(r.get("PRETAX_BONUS_RMB"))
        if not rd or per10 is None:
            continue
        y = int(rd[:4])
        out.setdefault(y, []).append(per10)
    return out


# ---------- 年末市值（一美元测试用） ----------
def _tencent_yearend(gt, year):
    """腾讯不复权日 K，取该年最后一个交易日收盘价

    V5.3：fqkline 端点（web.ifzq）已被 WAF 拦成 HTML/501，改走 kline/kline；
    仍然失败就返回 None，由上层标「序列缺失」，不要静默当成通过。
    """
    hdr = {"User-Agent": HEADERS["User-Agent"], "Referer": "https://gu.qq.com/"}
    urls = [
        ("https://ifzq.gtimg.cn/appstock/app/kline/kline?"
         f"param={gt},day,{year}-12-01,{year}-12-31,40"),
        ("https://ifzq.gtimg.cn/appstock/app/fqkline/get?"
         f"param={gt},day,{year}-12-01,{year}-12-31,40,qfq"),
    ]
    for url in urls:
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers=hdr)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                if not raw.lstrip().startswith("{"):
                    break                      # WAF 页面，换端点
                d = json.loads(raw)
                k = d["data"][gt]
                arr = k.get("day") or k.get("qfqday") or []
                if not arr:
                    return None
                return float(arr[-1][2])       # [日期, 开, 收, 高, 低, 量]
            except Exception:
                time.sleep(0.4)
    return None


def fetch_year_end_market_cap(secucode, gt, years, shares_by_year):
    """返回 {year: {'market_cap': 亿元, 'close': 元}}

    优先东财估值表（历史只到 2018），缺口年份用腾讯不复权收盘价 × 当年股本。
    """
    out = {}
    if not years:
        return out

    start = f"{min(years)}-01-01"
    flt = f'(SECURITY_CODE="{secucode[:6]}")(TRADE_DATE>=\'{start}\')'
    rows = _query(
        "RPT_VALUEANALYSIS_DET",
        "SECURITY_CODE,TRADE_DATE,TOTAL_MARKET_CAP,CLOSE_PRICE",
        flt, page_size=3000,
    )
    # 接口按日期倒序：每年第一次出现即该年最后一个交易日
    for r in rows:
        d = str(r.get("TRADE_DATE") or "")[:10]
        if len(d) < 4:
            continue
        y = int(d[:4])
        if y in years and y not in out:
            mc = _num(r.get("TOTAL_MARKET_CAP"))
            out[y] = {
                "market_cap": round(mc / 1e8, 2) if mc else None,
                "close": _num(r.get("CLOSE_PRICE")),
            }

    for y in years:
        if y in out and out[y].get("market_cap"):
            continue
        close = _tencent_yearend(gt, y)
        shares = shares_by_year.get(y)
        mc = round(close * shares, 2) if (close and shares) else None
        out[y] = {"market_cap": mc, "close": close}
    return out


def _detect_schema(secucode, years):
    """先试通用工商企业模板，资产负债表为空则换银行专用模板"""
    for kind in ("general",) + FINANCIAL_KINDS:
        s = SCHEMAS[kind]
        inc = _annual(s["income"][0], s["income"][1], secucode, years)
        bal = _annual(s["balance"][0], s["balance"][1], secucode, years)
        if inc and bal:
            cf = _annual(s["cashflow"][0], s["cashflow"][1], secucode, years)
            return kind, inc, bal, cf
    return None, [], [], []


def fetch_annual_reports(code, years=10, use_cache=True):
    """拉近 N 年年报，返回统一 rows（单位：亿元），按年份升序

    字段：year, revenue, ebit, net_income, ocf, capex, depreciation,
          receivables, inventory, payables, fixed_assets, goodwill,
          total_assets, total_liab, current_assets, current_liab, equity,
          dividends, shares, industry_type
    """
    secucode, secid, gt = normalize_code(code)
    key = f"annual_v3_{secucode}_{years}"      # v3：股本单位校正，旧缓存作废

    if use_cache:
        cached = _cache_read(key)
        if cached:
            return cached

    kind, inc, bal, cf = _detect_schema(secucode, years)
    if not inc or not bal:
        return []

    def by_year(rows):
        return {int(str(r["REPORT_DATE"])[:4]): r for r in rows if r.get("REPORT_DATE")}

    inc_y, bal_y, cf_y = by_year(inc), by_year(bal), by_year(cf)
    div_raw = fetch_dividends(secucode, secucode[:6])
    is_fin = kind in FINANCIAL_KINDS

    out = []
    for y in sorted(set(inc_y) & set(bal_y)):
        i, b = inc_y[y], bal_y[y]
        c = cf_y.get(y, {})
        shares = _num(b.get("SHARE_CAPITAL"))

        # EBIT：利润总额 + 财务费用（财务费用含利息净支出，作近似）；银行不适用
        if is_fin:
            ebit, ebit_src = None, "金融业不适用"
        else:
            total_profit = _num(i.get("TOTAL_PROFIT"))
            fin_exp = _num(i.get("FINANCE_EXPENSE"))
            if total_profit is not None:
                ebit = total_profit + (fin_exp or 0)
                ebit_src = "利润总额+财务费用"
            else:
                op = _num(i.get("OPERATE_PROFIT"))
                ebit = op + (fin_exp or 0) if op is not None else None
                ebit_src = "营业利润+财务费用"

        # 折旧摊销：固定资产折旧 + 无形摊销 + 长期待摊摊销
        dep_parts = [_num(c.get(k)) for k in ("FA_IR_DEPR", "IA_AMORTIZE", "LPE_AMORTIZE")]
        dep = sum(x for x in dep_parts if x is not None) if any(x is not None for x in dep_parts) else None

        # 分红总额 = 每 10 股派息 / 10 * 股本（股本单位校正后再算，见下方 factor）
        per10_list = div_raw.get(y, [])
        dividends = round(sum(per10_list) / 10 * shares / 1e8, 4) if (per10_list and shares) else None

        if is_fin:
            # 银行无存货/应收/应付科目，投入资本口径不成立，统一置 0
            recv = pay = inv = 0.0
        else:
            # 应收/应付优先用「应收账款+应收票据」合计口径
            recv = _num(b.get("ACCOUNTS_RECE")) or 0
            recv_note = _num(b.get("NOTE_ACCOUNTS_RECE"))
            recv = recv_note if recv_note is not None else recv

            pay = _num(b.get("ACCOUNTS_PAYABLE")) or 0
            pay_note = _num(b.get("NOTE_ACCOUNTS_PAYABLE"))
            pay = pay_note if pay_note is not None else pay
            inv = b.get("INVENTORY")

        gw = _num(b.get("GOODWILL"))
        equity = _num(b.get("TOTAL_PARENT_EQUITY"))
        if equity is None:
            equity = _num(b.get("TOTAL_EQUITY"))

        out.append({
            "year": y,
            "revenue": _yi(i.get("TOTAL_OPERATE_INCOME") or i.get("OPERATE_INCOME")),
            "ebit": _yi(ebit),
            "ebit_source": ebit_src,
            "net_income": _yi(i.get("PARENT_NETPROFIT") or i.get("NETPROFIT")),
            "ocf": _yi(c.get("NETCASH_OPERATE")),
            "capex": _yi(c.get("CONSTRUCT_LONG_ASSET"), 0.0),
            "depreciation": _yi(dep),
            "receivables": _yi(recv),
            "inventory": _yi(inv),
            "payables": _yi(pay),
            "fixed_assets": _yi(b.get("FIXED_ASSET")),
            "goodwill": _yi(gw, 0.0),
            "total_assets": _yi(b.get("TOTAL_ASSETS")),
            "total_liab": _yi(b.get("TOTAL_LIABILITIES")),
            "current_assets": _yi(b.get("TOTAL_CURRENT_ASSETS")),
            "current_liab": _yi(b.get("TOTAL_CURRENT_LIAB")),
            "equity": _yi(equity),
            "dividends": dividends,
            "shares": _yi(shares),
            "basis": "annual",
            "industry_type": kind,
        })

    # 股本单位校正（V5.3）
    # SHARE_CAPITAL 是「股本金额（元）」，不是股数：面值 1 元的公司碰巧相等，
    # 面值 0.1 元的（紫金矿业、部分 A+H）会整整差 10 倍 —— 紫金 26.59 亿 vs 实际
    # 265.9 亿股，市值算成 917 亿（真实 6395 亿），PE 被算成 1.2。
    # 用腾讯「总市值 ÷ 现价」反推真实股数，再按比例回推历年，保留增发/转增变化。
    rt = fetch_realtime(code) or {}
    factor = 1.0
    mc_now, px_now = rt.get("market_cap"), rt.get("price")
    if out and mc_now and px_now and out[-1].get("shares"):
        raw_last = out[-1]["shares"]
        if raw_last and raw_last > 0:
            f = (mc_now / px_now) / raw_last          # 总市值(亿)÷价(元)=亿股
            if 0.05 < f < 20 and abs(f - 1) > 0.02:
                factor = round(f, 6)
    if factor != 1.0:
        for r in out:
            if r.get("shares"):
                r["shares"] = round(r["shares"] * factor, 4)
            if r.get("dividends"):
                r["dividends"] = round(r["dividends"] * factor, 4)
    for r in out:
        r["share_factor"] = factor

    # 补年末市值（一美元测试需要）
    if out:
        mc = fetch_year_end_market_cap(
            secucode, gt, [r["year"] for r in out],
            {r["year"]: r.get("shares") for r in out},
        )
        for r in out:
            r["market_cap"] = mc.get(r["year"], {}).get("market_cap")
            r["year_end_price"] = mc.get(r["year"], {}).get("close")

    if use_cache and out:
        _cache_write(key, out)
    return out


# ---------- 实时行情 ----------
def fetch_realtime(code):
    """腾讯行情：价格、总市值（亿元）、PE、PB"""
    _, _, gt = normalize_code(code)
    url = f"https://qt.gtimg.cn/q={gt}"
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode("gbk", errors="replace")
        p = text.split("~")
        if len(p) < 50:
            return None

        def f(idx):
            return float(p[idx]) if idx < len(p) and p[idx] else None

        return {
            "name": p[1],
            "code": p[2],
            "price": f(3),
            "pct_change": f(32),
            "market_cap": f(45),      # 总市值，亿元
            "pe_ttm": f(39),
            "pb": f(46),
            "turnover_rate": f(38),
            "high_52w": f(41),
            "low_52w": f(42),
        }
    except Exception:
        return None


def build_check_input(code, years=10):
    """组装成 buffett-value-check 的输入格式：{name, years:[...]}"""
    rows = fetch_annual_reports(code, years=years)
    rt = fetch_realtime(code) or {}
    if not rows:
        return None
    years_out = []
    for r in rows:
        item = dict(r)
        item.pop("basis", None)
        item.pop("ebit_source", None)
        item.pop("shares", None)
        years_out.append(item)
    # 当前市值/股价只补在最后一年
    if rt:
        years_out[-1]["market_cap"] = rt.get("market_cap")
        years_out[-1]["price"] = rt.get("price")
    return {"name": f"{rt.get('name', '')}({code})", "years": years_out}


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    code_arg = sys.argv[1]
    as_json = "--json" in sys.argv

    if as_json:
        print(json.dumps(build_check_input(code_arg), ensure_ascii=False, indent=2))
        sys.exit(0)

    rows = fetch_annual_reports(code_arg)
    rt = fetch_realtime(code_arg) or {}
    print(f"=== {rt.get('name', '')} ({code_arg}) | 现价 {rt.get('price')} | 总市值 {rt.get('market_cap')} 亿 ===")
    if not rows:
        print("无数据")
        sys.exit(1)
    print(f"{'年份':<6}{'营收':>10}{'EBIT':>10}{'净利':>10}{'OCF':>10}{'CAPEX':>9}{'折旧':>8}{'股息':>9}{'总资产':>10}{'负债率':>8}")
    for r in rows:
        lev = (r["total_liab"] / r["total_assets"] * 100) if r.get("total_assets") else None
        def fmt(v, nd=1):
            return f"{v:,.{nd}f}" if v is not None else "-"
        print(f"{r['year']:<6}{fmt(r['revenue']):>10}{fmt(r['ebit']):>10}{fmt(r['net_income']):>10}"
              f"{fmt(r['ocf']):>10}{fmt(r['capex']):>9}{fmt(r['depreciation']):>8}{fmt(r['dividends']):>9}"
              f"{fmt(r['total_assets']):>10}{(f'{lev:.0f}%' if lev is not None else '-'):>8}")
