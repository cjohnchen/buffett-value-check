#!/usr/bin/env python3
"""
全市场巴菲特选股漏斗（V5.2）—— 初筛 → 闸门 → 估值/一美元/分档

为什么另起一个脚本，而不是改 screen_market/screen_deep：
  screen_market 用新浪行情 + 东财业绩快报，且「净利同比≥0、毛利率≥25%」是硬砍，
  2026-12 实测会把当年净利微降的好生意（茅台、苏泊尔）整批删掉；
  screen_deep 按 MA60 分组，回答的是「能不能现在买」，不是「值不值得看」。
  本脚本把三段串起来，口径统一到「10 年年报 + 现价估值」，中间结果可断点续跑。

三段：
  1) 初筛  —— 东财 RPT_F10_FINANCE_MAINFINADATA，条件过滤在服务端下推，
             把 5000+ 只压到 200 只上下；只做「脏数据清洗 + 财务特征粗筛」，不做价值判断。
  2) 闸门  —— 对初筛名单逐只跑 10 年年报 A20 九条否决 + 四数硬门槛（4 线程）。
  3) 估值  —— 现价 PE、股息率、一美元测试（窗口自适应）、分甲/乙/观察三档。

用法：
  python3 screen_funnel.py                    # 全流程
  python3 screen_funnel.py --stage 1          # 只初筛
  python3 screen_funnel.py --stage 3          # 只对已有 funnel_gate.json 做估值
  python3 screen_funnel.py --max-gate 40      # 只精算初筛前 40 只（试探用）
  python3 screen_funnel.py --min-roic 15 --min-rev 20   # 调初筛门槛（营收单位：亿）
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.buffett_core import gate                     # noqa: E402
from scripts.eastmoney_fundamentals import fetch_annual_reports  # noqa: E402

BASE = "https://datacenter.eastmoney.com/api/data/v1/get"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://data.eastmoney.com/",
}
OUT_CAND = "funnel_candidates.json"
OUT_GATE = "funnel_gate.json"
OUT_FINAL = "funnel_final.json"
OUT_MD = "funnel_report.md"


# ---------------- 基础网络 ----------------
def _get_json(url, tries=3, timeout=25):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except Exception as e:                      # 限流/超时都重试，指数退避
            last = e
            time.sleep(0.8 * (i + 1))
    print(f"  ! 请求失败（{tries} 次）：{last}", file=sys.stderr)
    return None


def _paged(report_name, columns, flt, page_size=50, max_pages=200, sleep=0.35):
    """翻页拉全量。pageSize 超过 50 服务端会静默截断，别调大。"""
    out, page = [], 1
    while page <= max_pages:
        url = (f"{BASE}?reportName={report_name}&columns={columns}"
               f"&filter={urllib.parse.quote(flt)}"
               f"&pageNumber={page}&pageSize={page_size}"
               f"&sortColumns=ROIC&sortTypes=-1&source=WEB&client=WEB")
        d = _get_json(url)
        if not d or not d.get("result"):
            break
        data = d["result"].get("data") or []
        out.extend(data)
        if page >= (d["result"].get("pages") or 1):
            break
        page += 1
        time.sleep(sleep)
    return out


# ---------------- 第一段：初筛 ----------------
def latest_annual_report():
    """找最近一个已有年报的 12-31 报告期（当年年报 4 月底前出完）。"""
    this_year = time.localtime().tm_year
    for y in range(this_year - 1, this_year - 4, -1):
        flt = f"(REPORT_DATE='{y}-12-31')(ROIC>0)"
        d = _get_json(f"{BASE}?reportName=RPT_F10_FINANCE_MAINFINADATA"
                      f"&columns=SECURITY_CODE&filter={urllib.parse.quote(flt)}"
                      f"&pageNumber=1&pageSize=1&source=WEB&client=WEB")
        cnt = ((d or {}).get("result") or {}).get("count") or 0
        if cnt > 20:
            return f"{y}-12-31"
    raise RuntimeError("找不到可用年报报告期")


def _clean_name(name):
    return bool(name) and not any(t in name for t in ("ST", "退", "*"))


def _keep_code(code, secucode):
    """候选池清洗：只要 6 位 A 股代码，剔 B 股、新三板、发行中代码。"""
    if not re.fullmatch(r"\d{6}", code or ""):
        return False
    if code.startswith(("900", "200")):        # 沪/深 B 股
        return False
    if code.startswith(("83", "87", "88", "43", "42")) and secucode.endswith(".NQ"):
        return False
    return True


def stage1(report_date, min_roic, max_debt, min_rev_yi, page_size, out_dir, min_profit_yoy=None):
    cols = ("SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,ORG_TYPE,REPORT_DATE,ROIC,ZCFZL,"
            "PARENTNETPROFIT,TOTALOPERATEREVE,TOTALOPERATEREVETZ,PARENTNETPROFITTZ,"
            "ROEJQ,XSMLL")
    flt = (f"(REPORT_DATE='{report_date}')"
           f"(ROIC>{min_roic})(ZCFZL<{max_debt})"
           f"(PARENTNETPROFIT>0)(TOTALOPERATEREVE>{int(min_rev_yi * 1e8)})")
    print(f"[1/3] 初筛：{report_date} 年报，ROIC>{min_roic}、负债率<{max_debt}%、"
          f"净利>0、营收>{min_rev_yi:g}亿")
    raw = _paged("RPT_F10_FINANCE_MAINFINADATA", cols, flt, page_size=page_size)

    seen, rows = {}, []
    for d in raw:
        code, secu, name = d.get("SECURITY_CODE"), d.get("SECUCODE", ""), d.get("SECURITY_NAME_ABBR") or ""
        if not _keep_code(code, secu) or not _clean_name(name):
            continue
        # 同比过滤：默认关闭。旧版把「营收/净利同比不能崩」暗藏在清洗里，
        # 结果把 2025 年净利 −19.6% 的泸州老窖直接删掉；现在要过滤必须显式传参。
        if min_profit_yoy is not None and (d.get("PARENTNETPROFITTZ") is None
                                           or d["PARENTNETPROFITTZ"] < min_profit_yoy):
            continue
        # 同一代码可能同时出现 A/B 或不同市场，按 SH>SZ>BJ 优先保留
        rank = 0 if secu.endswith(".SH") else 1 if secu.endswith(".SZ") else 2
        if code in seen and seen[code] <= rank:
            continue
        seen[code] = rank
        rows.append({
            "code": code, "secucode": secu, "name": name,
            "org_type": d.get("ORG_TYPE"),
            "roic": d.get("ROIC"), "debt_ratio": d.get("ZCFZL"),
            "net_profit": d.get("PARENTNETPROFIT"), "revenue": d.get("TOTALOPERATEREVE"),
            "rev_yoy": d.get("TOTALOPERATEREVETZ"), "profit_yoy": d.get("PARENTNETPROFITTZ"),
            "roe": d.get("ROEJQ"), "gross_margin": d.get("XSMLL"),
            "financial": d.get("ORG_TYPE") != "通用",
            "roic_warn": (d.get("ROIC") or 0) > 80,   # 轻资产/重组收益常把 ROIC 顶到 100%+
        })
    rows.sort(key=lambda r: ((r["org_type"] or "") != "通用", -(r["roic"] or 0)))
    json.dump({"report_date": report_date, "count": len(rows), "rows": rows},
              open(os.path.join(out_dir, OUT_CAND), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    n_fin = sum(1 for r in rows if r["financial"])
    print(f"      → {len(rows)} 只（其中金融/非通用口径 {n_fin} 只，ROIC>80% 存疑 "
          f"{sum(1 for r in rows if r['roic_warn'])} 只）")
    print(f"      → {OUT_CAND}")
    return rows


# ---------------- 第二段：闸门 ----------------
def stage2(rows, max_gate, workers, out_dir):
    rows = rows[:max_gate] if max_gate else rows
    print(f"[2/3] 闸门：{len(rows)} 只 × 10 年年报，{workers} 线程")

    def one(r):
        try:
            g = gate(r["code"], industry="", name=r["name"])
        except Exception as e:
            g = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        m = g.get("metrics") or {}
        return {
            "code": r["code"], "name": r["name"],
            "roic2025": r["roic"], "org_type": r["org_type"],
            "ok": g.get("ok"), "error": g.get("error"),
            "class": g.get("class"), "verdict": g.get("verdict"),
            "mode": g.get("mode"), "periods": g.get("periods"), "span": g.get("span"),
            "financial": g.get("financial"),
            "roic_median": m.get("roic_median"),
            "cash_conv": m.get("income_median"),
            "capex_ocf": m.get("capex_to_ocf_median"),
            "inc_ret": m.get("incremental_return"),
            "veto": [v.get("type") for v in (g.get("veto") or [])],
            "discount_required": g.get("discount_required"),
        }

    out, done = [], 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, r) for r in rows]
        for f in as_completed(futs):
            out.append(f.result())
            done += 1
            if done % 20 == 0 or done == len(rows):
                print(f"      进度 {done}/{len(rows)}", flush=True)

    order = {"A": 0, "B": 1, "C": 2, None: 3}
    out.sort(key=lambda r: (0 if r.get("ok") else 1, order.get(r.get("class"), 4),
                            -(r.get("roic_median") or 0)))
    json.dump(out, open(os.path.join(out_dir, OUT_GATE), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    ok = [r for r in out if r.get("ok")]
    clean = [r for r in ok if not r["veto"] and r.get("class") in ("A", "B")]
    print(f"      → 可判 {len(ok)} 只；无否决且 A/B 类 {len(clean)} 只；"
          f"数据不足 {len(out) - len(ok)} 只；金融转人工 "
          f"{sum(1 for r in out if r.get('financial'))} 只")
    print(f"      → {OUT_GATE}")
    return out


# ---------------- 第三段：估值 + 一美元测试 ----------------
def _prefixed(code):
    return ("sh" if code[0] in "56" else "bj" if code[0] in "489" else "sz") + code


def realtime_quotes(codes):
    """腾讯批量行情：现价、总市值（亿）、PE(TTM)、PB。40 只一请求。

    V5.3：PE/PB/股息率一律走这里，不再用「股本 × 价格」自己拼市值 ——
    会计上的 SHARE_CAPITAL 是股本金额，面值 0.1 元的公司会差 10 倍。
    """
    out = {}
    for i in range(0, len(codes), 40):
        q = ",".join(_prefixed(c) for c in codes[i:i + 40])
        try:
            req = urllib.request.Request("https://qt.gtimg.cn/q=" + q,
                                         headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=20).read().decode("gbk", "ignore")
        except Exception:
            continue
        for line in raw.split(";"):
            f = line.split("~")
            if len(f) < 47:
                continue

            def num(idx):
                try:
                    return float(f[idx])
                except (ValueError, IndexError):
                    return None

            out[f[2]] = {"price": num(3), "mcap": num(45),
                         "pe_ttm": num(39), "pb": num(46)}
        time.sleep(0.2)
    return out


def _cagr(a, b, y):
    if not a or not b or a <= 0 or b <= 0 or y <= 0:
        return None
    return (b / a) ** (1 / y) - 1


def one_dollar(rows):
    """一美元测试：留存 1 元是否创造 ≥1 元市值。

    返回 (值, 年数, 备注, 状态)。状态 ok / short / no_series / no_retained。
    V5.3：算不出来时明确标注，绝不静默当成「通过」——旧版就是这样放水的。
    """
    got = [x for x in rows if x.get("market_cap")]
    if len(got) < 2 or got[-1] is not rows[-1]:
        return None, None, "年末市值序列缺失（接口未返回）", "no_series"
    base = got[0]
    win = rows[-1]["year"] - base["year"]
    if win < 5:
        return None, win, f"窗口仅 {win} 年（<5），比值噪声大，不判定", "short"
    retained = sum((x["net_income"] or 0) - (x.get("dividends") or 0)
                   for x in rows if x.get("net_income") is not None
                   and base["year"] < x["year"] <= rows[-1]["year"])
    if retained <= 0:
        return None, win, "区间留存为负（分红≥净利），无法判定", "no_retained"
    d = (rows[-1]["market_cap"] - base["market_cap"]) / retained
    note = "基期=最早可得年，可能含上市当年，比值偏高需打折" \
        if base["year"] == rows[0]["year"] else ""
    return d, win, note, "ok"


def stage3(gate_rows, out_dir):
    rows = [r for r in gate_rows if r.get("ok") and not r.get("financial")
            and not r.get("veto") and r.get("class") in ("A", "B")]
    print(f"[3/3] 估值：{len(rows)} 只（A+B 类、无否决、非金融）进入估值档")
    q = realtime_quotes([r["code"] for r in rows])
    print(f"      实时行情 {len(q)}/{len(rows)}")

    out = []
    for r in rows:
        code = r["code"]
        rt = q.get(code) or {}
        try:
            hist = sorted(fetch_annual_reports(code, years=10), key=lambda x: x["year"])
        except Exception:
            hist = []
        if len(hist) < 3:
            continue
        last = hist[-1]
        ni = last.get("net_income")
        price = rt.get("price")
        mcap_now = rt.get("mcap") or (price * last["shares"] if (price and last.get("shares")) else None)
        pe_ttm = rt.get("pe_ttm")
        pe_annual = mcap_now / ni if (mcap_now and ni and ni > 0) else None
        pe = pe_ttm if pe_ttm else pe_annual        # TTM 优先，缺则「现价市值 ÷ 年报净利」
        div_yield = (last["dividends"] / mcap_now) if (last.get("dividends") and mcap_now) else None
        div_suspect = bool(div_yield and div_yield > 0.12)   # 分红字段混口径时会冒出 14%
        if div_suspect:
            div_yield = None
        dollar, win, note, dstatus = one_dollar(hist)

        gates = []
        if pe is not None and pe > 35:
            gates.append("PE>35")
        if r.get("inc_ret") is not None and r["inc_ret"] < 0.12:
            gates.append("增量回报<12%")
        if r.get("cash_conv") is not None and r["cash_conv"] < 0.7:
            gates.append("现金转化<70%")
        if r.get("roic") is not None and r["roic"] < 0.12:
            gates.append("ROIC<12%")
        if dollar is not None and dollar < 1:
            gates.append("留存1元未创造1元市值")
        if r.get("capex_ocf") is not None and r["capex_ocf"] > 1:
            gates.append("capex>经营现金流")

        out.append({
            "code": code, "name": r["name"], "class": r["class"],
            "price": price, "pe": pe, "pe_ttm": pe_ttm, "pe_annual": pe_annual,
            "pb": rt.get("pb"), "div_yield": div_yield, "div_suspect": div_suspect,
            "mcap_now": mcap_now, "ni": ni,
            "roic": r.get("roic_median"), "cash_conv": r.get("cash_conv"),
            "capex_ocf": r.get("capex_ocf"), "inc_ret": r.get("inc_ret"),
            "dollar": dollar, "window": win, "dollar_note": note, "dollar_status": dstatus,
            "g_ni": _cagr(hist[0].get("net_income"), ni, len(hist) - 1),
            "g_rev": _cagr(hist[0].get("revenue"), last.get("revenue"), len(hist) - 1),
            "periods": r.get("periods"), "span": r.get("span"),
            "fails": gates,
        })

    # 甲档只收「一美元已验证且 ≥1」；算不出来的单列，不混进甲档也不当成通过
    tier_a = [x for x in out if not x["fails"] and x["dollar_status"] == "ok" and (x["dollar"] or 0) >= 1]
    tier_unv = [x for x in out if not x["fails"] and x not in tier_a]
    tier_b = [x for x in out if x["fails"]]

    key = lambda x: (x["class"] != "A", x["pe"] or 999)      # A 类优先，再按 PE
    for lst in (tier_a, tier_unv):
        lst.sort(key=key)
    tier_b.sort(key=lambda x: (len(x["fails"]), x["class"] != "A", x["pe"] or 999))

    fin = [r for r in gate_rows if r.get("financial")]
    json.dump({"tier_a": tier_a, "tier_a_unverified": tier_unv, "tier_b": tier_b, "financial": fin},
              open(os.path.join(out_dir, OUT_FINAL), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    write_md(tier_a, tier_unv, tier_b, fin, os.path.join(out_dir, OUT_MD))

    def show(title, lst):
        print(f"\n===== {title}（{len(lst)} 只）=====")
        if not lst:
            return
        print(f"{'代码':<8}{'名称':<10}{'类':<3}{'现价':>8}{'PE':>7}{'PB':>6}{'股息':>7}"
              f"{'ROIC中位':>9}{'现金转化':>9}{'一美元':>10}{'净利CAGR':>9}")
        for x in lst[:30]:
            dollar_s = f"{x['dollar']:.2f}/{x['window']}y" if x["dollar"] is not None else "未验证"
            print(f"{x['code']:<8}{x['name'][:9]:<10}{x['class'] or '?':<3}"
                  f"{(x['price'] or 0):>8.2f}{(x['pe'] or 0):>7.1f}{(x['pb'] or 0):>6.1f}"
                  f"{(x['div_yield'] * 100 if x['div_yield'] else 0):>6.1f}%"
                  f"{(x['roic'] or 0) * 100:>8.0f}%"
                  f"{(x['cash_conv'] or 0) * 100:>8.0f}%"
                  f"{dollar_s:>10}"
                  f"{(x['g_ni'] * 100 if x['g_ni'] is not None else 0):>8.1f}%")

    show("甲档：无否决 + 全项约束通过 + 一美元已验证", tier_a)
    show("甲档（待验证）：约束都过，但一美元算不出来", tier_unv)
    show("乙档：无否决但有单项不达标", tier_b)
    print(f"\n      → {OUT_FINAL} / {OUT_MD}")


def write_md(tier_a, tier_unv, tier_b, fin, path):
    def pct(v, d=0):
        return "—" if v is None else f"{v * 100:.{d}f}%"

    def table(lst):
        head = ("| 代码 | 名称 | 类 | 现价 | PE | PB | 股息率 | ROIC中位 | 现金转化 | "
                "一美元 | 净利CAGR | 不达标项 |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n")
        body = ""
        for x in lst:
            dollar_s = (f"{x['dollar']:.2f}（{x['window']}年）"
                        if x["dollar"] is not None else (x.get("dollar_note") or "未验证"))
            body += (f"| {x['code']} | {x['name']} | {x['class']} | "
                     f"{x['price']:.2f} | {x['pe']:.1f} | {x['pb']:.1f} | "
                     f"{pct(x['div_yield'], 1)} | {pct(x['roic'])} | {pct(x['cash_conv'])} | "
                     f"{dollar_s} | {pct(x['g_ni'], 1)} | {'、'.join(x['fails']) or '—'} |\n")
        return head + body

    lines = ["# 全市场巴菲特式选股漏斗结果\n",
             "口径：10 年年报（东财直连）；PE 用腾讯实时 TTM，PB、股息率同为腾讯实时市值口径；"
             "一美元测试用年末市值与区间留存。\n",
             f"\n## 甲档（无否决 + 全项约束通过 + 一美元≥1）：{len(tier_a)} 只\n\n", table(tier_a),
             f"\n## 甲档·待验证（约束都过，一美元序列缺失或窗口不足）：{len(tier_unv)} 只\n\n", table(tier_unv),
             f"\n## 乙档（无否决，但有单项不达标）：{len(tier_b)} 只\n\n", table(tier_b)]
    if fin:
        lines.append(f"\n## 金融股转人工：{len(fin)} 只\n\n")
        lines.append("、".join(f"{x['name']}({x['code']})" for x in fin) + "\n")
    lines.append("\n> 名单不是买入指令：能力圈、行业周期、治理结构三项脚本不判，必须人工过一遍。\n")
    open(path, "w", encoding="utf-8").write("".join(lines))


# ---------------- 入口 ----------------
def main():
    ap = argparse.ArgumentParser(description="A 股巴菲特选股漏斗 V5.3")
    ap.add_argument("--stage", type=int, choices=[1, 2, 3], help="只跑某一段（默认全跑）")
    ap.add_argument("--report-date", default=None, help="年报报告期，默认自动探测")
    ap.add_argument("--min-roic", type=float, default=12, help="初筛 ROIC 下限（%%）")
    ap.add_argument("--max-debt", type=float, default=70, help="初筛资产负债率上限（%%）")
    ap.add_argument("--min-rev", type=float, default=20, help="初筛营收下限（亿元）")
    ap.add_argument("--min-profit-yoy", type=float, default=None,
                    help="初筛净利同比下限（%%，默认关闭：不因当年业绩下滑砍掉好生意）")
    ap.add_argument("--page-size", type=int, default=50, help="翻页大小，>50 会被服务端截断")
    ap.add_argument("--max-gate", type=int, default=0, help="只精算前 N 只，0=全部")
    ap.add_argument("--workers", type=int, default=4, help="闸门并发数，>6 易被限流")
    ap.add_argument("--out-dir", default=".", help="中间结果与报告输出目录")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    rd = a.report_date or latest_annual_report()

    if a.stage in (None, 1):
        cands = stage1(rd, a.min_roic, a.max_debt, a.min_rev, a.page_size, a.out_dir,
                       a.min_profit_yoy)
    else:
        cands = json.load(open(os.path.join(a.out_dir, OUT_CAND), encoding="utf-8"))["rows"]

    if a.stage in (None, 2):
        gated = stage2(cands, a.max_gate, a.workers, a.out_dir)
    elif a.stage == 3:
        gated = json.load(open(os.path.join(a.out_dir, OUT_GATE), encoding="utf-8"))
    else:
        return

    if a.stage in (None, 3):
        stage3(gated, a.out_dir)


if __name__ == "__main__":
    main()
