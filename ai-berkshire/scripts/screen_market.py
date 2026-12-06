#!/usr/bin/env python3
"""
A 股全市场巴菲特初筛（V5 配套，2026-12-06）

数据：
  行情/估值 — 新浪 Market_Center hs_a（价格、PE、PB、总市值、流通市值、成交额）
  财务     — 东财 datacenter RPT_LICO_FN_CPD（加权ROE、毛利率、净利同比、每股经营现金流）

为什么不全量跑 gate：emmx 每只 3 次调用，5800 只要几小时。
所以先用「能一次拉全的字段」做粗筛，把 5800 压到几十只，再对这几只跑完整闸门（含增量回报/现金转换/CAPEX强度）。

粗筛门槛（操作化，非原信原话）：
  市值 ≥ 100 亿、加权ROE年化 ≥ 12% 且 ≤ 50%、毛利率 ≥ 25%、
  净利同比 ≥ 0（可选，默认不过滤）、每股经营现金流 > 0、PE(TTM) 5–30、PB ≤ 8
"""

import json, math, re, time, csv, sys
from urllib.request import Request, urlopen
from urllib.error import URLError

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
      "Referer": "https://finance.sina.com.cn"}


def get(url, timeout=20, headers=None):
    for _ in range(3):
        try:
            req = Request(url, headers=headers or UA)
            with urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception:
            time.sleep(1.5)
    return None


# ---------- 1. 全市场行情（新浪） ----------
def fetch_quotes():
    out = {}
    page = 1
    while page <= 80:
        url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
               f"Market_Center.getHQNodeData?page={page}&num=100&sort=symbol&asc=1&node=hs_a&symbol=&_s_r_a=page")
        txt = get(url)
        if not txt or txt.strip() in ("null", "[]"):
            break
        try:
            rows = json.loads(txt)
        except Exception:
            # 只有非标准 JSON（key 无引号）才动正则；直接套会毁掉 "15:30:01" 这类时间串
            try:
                rows = json.loads(re.sub(r'(["\w]+):', r'"\1":', txt))
            except Exception:
                break
        if not rows:
            break
        for r in rows:
            def num(k):
                try:
                    return float(r.get(k))
                except (TypeError, ValueError):
                    return None
            out[r["symbol"]] = {
                "code": r["symbol"][2:], "mkt": r["symbol"][:2],
                "name": r.get("name", ""), "price": num("trade"),
                "pct": num("changepercent"), "amount": num("amount"),      # 元
                "mkt_cap": (num("mktcap") or 0) / 1e4,                    # 万→亿
                "float_cap": (num("nmc") or 0) / 1e4,
                "pe": num("per"), "pb": num("pb"),
            }
        page += 1
    return out


# ---------- 2. 最新报告期业绩（东财 datacenter） ----------
# 报告期不能写死：写死会在新一期披露后静默用旧数据，且财报空窗期整表为空。
_used_rd = {"date": ""}


def latest_report_date():
    """RPT_LICO_FN_CPD 中最新一期报告日（按 REPORTDATE 倒序取一条）"""
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?"
           "reportName=RPT_LICO_FN_CPD&columns=REPORTDATE"
           "&pageNumber=1&pageSize=1&sortColumns=REPORTDATE&sortTypes=-1"
           "&source=WEB&client=WEB")
    txt = get(url)
    try:
        j = json.loads(txt or "{}")
        d = ((j.get("result") or {}).get("data") or [{}])[0]
        return str(d.get("REPORTDATE", ""))[:10]
    except Exception:
        return ""


def fetch_financials(report_date=None):
    report_date = report_date or latest_report_date()
    _used_rd["date"] = report_date
    if not report_date:
        return {}
    out = {}
    page = 1
    cols = ("SECURITY_CODE,SECURITY_NAME_ABBR,BASIC_EPS,TOTAL_OPERATE_INCOME,YSTZ,"
            "PARENT_NETPROFIT,SJLTZ,BPS,WEIGHTAVG_ROE,MGJYXJJE,XSMLL")
    while page <= 20:
        url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?"
               f"reportName=RPT_LICO_FN_CPD&columns={cols}"
               f"&filter=(REPORTDATE%3D%27{report_date}%27)"
               f"&pageNumber={page}&pageSize=500&sortColumns=SECURITY_CODE&sortTypes=1"
               "&source=WEB&client=WEB")
        txt = get(url)
        if not txt:
            break
        try:
            j = json.loads(txt)
        except Exception:
            break
        data = ((j or {}).get("result") or {}).get("data") or []
        if not data:
            break
        for d in data:
            out[d["SECURITY_CODE"]] = {
                "revenue": d.get("TOTAL_OPERATE_INCOME"),
                "rev_yoy": d.get("YSTZ"),
                "profit": d.get("PARENT_NETPROFIT"),
                "profit_yoy": d.get("SJLTZ"),
                "roe": d.get("WEIGHTAVG_ROE"),
                "ocf_ps": d.get("MGJYXJJE"),
                "gross_margin": d.get("XSMLL"),
                "eps": d.get("BASIC_EPS"),
                "bps": d.get("BPS"),
            }
        page += 1
        if page > (j.get("result") or {}).get("pages", 1):
            break
    return out


def screen(min_profit_yoy=None):
    q = fetch_quotes()
    f = fetch_financials()
    rows = []
    for sym, x in q.items():
        code = x["code"]
        fin = f.get(code)
        if not fin:
            continue
        name = x["name"]
        if any(t in name for t in ("ST", "退", "*")):
            continue
        pe, pb, cap = x["pe"], x["pb"], x["mkt_cap"]
        roe_q, gm, ocf_ps = fin["roe"], fin["gross_margin"], fin["ocf_ps"]
        pyoy, ryoy = fin["profit_yoy"], fin["rev_yoy"]
        if None in (pe, pb, cap, roe_q, gm, ocf_ps):
            continue
        roe_ann = roe_q * 4 / 3          # 三季报累计年化（粗算）
        if cap < 100 or pe <= 0 or pe > 30 or pb > 8:
            continue
        if roe_ann < 12 or roe_ann > 50:
            continue
        if gm < 25 or ocf_ps <= 0:
            continue
        # 同比过滤默认关闭：净利润当年下滑不等于生意变坏（老窖 2025 净利 −19.6% 曾被误杀）
        if min_profit_yoy is not None and (pyoy is None or pyoy < min_profit_yoy):
            continue
        rows.append({
            "code": code, "name": name, "pe": pe, "pb": pb,
            "mkt_cap": round(cap, 1), "price": x["price"], "pct": x["pct"],
            "amount": round((x["amount"] or 0) / 1e8, 2),
            "roe_ann": round(roe_ann, 1), "roe_q": roe_q,
            "gross_margin": round(gm, 1), "ocf_ps": ocf_ps,
            "profit_yoy": round(pyoy, 1), "rev_yoy": None if ryoy is None else round(ryoy, 1),
            "eps": fin["eps"], "bps": fin["bps"],
        })
    rows.sort(key=lambda r: -(r["roe_ann"] / max(r["pe"], 1)))
    return rows


if __name__ == "__main__":
    rs = screen(min_profit_yoy=float(sys.argv[1]) if len(sys.argv) > 1 else None)
    print(f"初筛通过 {len(rs)} 只（报告期 {_used_rd['date'] or '未知'}，行情为最近收盘）\n")
    print(f"{'代码':<8}{'名称':<10}{'PE':>7}{'PB':>7}{'市值亿':>9}{'ROE年化':>9}{'毛利':>7}{'净利同比':>9}{'每股OCF':>9}")
    for r in rs[:60]:
        print(f"{r['code']:<8}{r['name']:<10}{r['pe']:>7.1f}{r['pb']:>7.2f}{r['mkt_cap']:>9.1f}"
              f"{r['roe_ann']:>9.1f}{r['gross_margin']:>7.1f}{r['profit_yoy']:>9.1f}{r['ocf_ps']:>9.2f}")
    with open("screen_out.json", "w", encoding="utf-8") as fh:
        json.dump(rs, fh, ensure_ascii=False, indent=1)
    print("\n已存 screen_out.json")
