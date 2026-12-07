#!/usr/bin/env python3
"""
正面挑选一流生意（V5.6）—— 回答「真正的好股票是哪些」，不是「哪个能买」

与 screen_funnel.py 的区别（两者并存，用途不同）：
  screen_funnel.py：排除法。先砍（ROIC/负债/否决项），再从剩下的挑便宜的。
                    适合「体检已知标的」「找烟蒂/深度折价」。历史教训：越砍越少，
                    最后把喜诗、可口可乐这类伟大公司也砍没了。
  pick_leaders.py ：正面法。先用一流生意硬指标往上挑，再验证十年稳定性，
                    最后才看现价。适合「全市场找真正的好生意」。

巴菲特的方法论顺序（1992 信）：「以合理价格买优秀公司，远胜于以优秀价格买平庸公司。」
先认出优秀，再谈价格——本脚本按这个顺序实现。

三段：
  1) 正面筛   —— 全市场按「定价权+赚钱能力+低杠杆+规模」硬指标往上挑（服务端下推）
  2) 稳定验证 —— 逐只拉十年年报，剔「一年好」的周期股与一次性暴利
  3) 定价     —— 用最新 TTM 盈利（不是静态年报）+ 合理价区间（15/18/22×）判现价

用法：
  python3 pick_leaders.py                    # 全流程
  python3 pick_leaders.py --stage 1          # 只做正面筛
  python3 pick_leaders.py --min-roe 20       # 抬高 ROE 门槛
  python3 pick_leaders.py --out-dir /path    # 指定输出目录
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.screen_funnel import _get_json, _paged, BASE, HEADERS, latest_annual_report  # noqa: E402

OUT_CAND = "leaders_candidates.json"
OUT_STABLE = "leaders_stable.json"
OUT_FINAL = "leaders_final.json"
OUT_MD = "leaders_report.md"

# 一流生意的正面硬指标（操作化口径，非手册原话；阈值可命令行覆盖）
DEFAULTS = {
    "min_roe": 18,      # 加权 ROE 下限——赚钱能力
    "min_gm": 40,       # 毛利率下限——定价权
    "min_nm": 15,       # 净利率下限——定价权变现
    "max_debt": 50,     # 资产负债率上限——低杠杆
    "min_rev": 20,      # 营收下限（亿元）——规模
}


# ---------------- 第一段：正面筛（往上挑，不是往下砍） ----------------
def stage1(report_date, th, out_dir):
    cols = ("SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,ORG_TYPE,REPORT_DATE,ROIC,ROEJQ,"
            "XSMLL,ZCFZL,PARENTNETPROFIT,TOTALOPERATEREVE,PARENTNETPROFITTZ,TOTALOPERATEREVETZ")
    # 只下推「一流生意」的正向特征；不做「净利同比≥0」这类暗藏排除（会误杀当年微降的好生意）
    flt = (f"(REPORT_DATE='{report_date}')"
           f"(ROEJQ>{th['min_roe']})(XSMLL>{th['min_gm']})(ZCFZL<{th['max_debt']})"
           f"(PARENTNETPROFIT>0)(TOTALOPERATEREVE>{int(th['min_rev'] * 1e8)})")
    print(f"[1/3] 正面筛：{report_date} 年报，ROE>{th['min_roe']}、毛利>{th['min_gm']}%、"
          f"负债<{th['max_debt']}%、营收>{th['min_rev']}亿 —— 往上挑一流生意")
    raw = _paged("RPT_F10_FINANCE_MAINFINADATA", cols, flt, page_size=50)
    print(f"      粗筛命中 {len(raw)} 只")

    seen, rows = {}, []
    for d in raw:
        code, secu, name = d.get("SECURITY_CODE"), d.get("SECUCODE", ""), d.get("SECURITY_NAME_ABBR") or ""
        if not re.fullmatch(r"\d{6}", code or ""):
            continue
        if code.startswith(("900", "200", "83", "87", "88", "43", "42")):
            continue
        if not name or any(t in name for t in ("ST", "退", "*")):
            continue
        try:
            rev, np_ = float(d.get("TOTALOPERATEREVE") or 0), float(d.get("PARENTNETPROFIT") or 0)
            if rev <= 0 or np_ <= 0:
                continue
            nm = np_ / rev * 100
            if nm < th["min_nm"]:
                continue
        except (TypeError, ValueError):
            continue
        rank = 0 if secu.endswith(".SH") else 1 if secu.endswith(".SZ") else 2
        if code in seen and seen[code] <= rank:
            continue
        seen[code] = rank
        rows.append({
            "code": code, "secucode": secu, "name": name,
            "roe": d.get("ROEJQ"), "gm": d.get("XSMLL"), "nm": round(nm, 1),
            "roic": d.get("ROIC"), "debt": d.get("ZCFZL"),
            "rev_yi": round(rev / 1e8, 1), "np_yi": round(np_ / 1e8, 1),
            "rev_yoy": d.get("TOTALOPERATEREVETZ"), "np_yoy": d.get("PARENTNETPROFITTZ"),
        })

    # 综合分：ROE + 毛利 + 净利率 + 低杠杆（都是生意质量表征，不含价格）
    def score(r):
        try:
            return (float(r["roe"] or 0) + float(r["gm"] or 0) * 0.5
                    + float(r["nm"]) * 0.8 + (50 - float(r["debt"] or 0)) * 0.3)
        except (TypeError, ValueError):
            return 0
    rows.sort(key=score, reverse=True)
    print(f"      净利率>{th['min_nm']}% 后剩 {len(rows)} 只")
    json.dump({"report_date": report_date, "count": len(rows), "rows": rows},
              open(os.path.join(out_dir, OUT_CAND), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"      → {OUT_CAND}")
    return rows


# ---------------- 第二段：十年稳定性验证（剔周期/一次性） ----------------
def ten_year_stability(code, cols):
    # 东财该报表不支持组合过滤，只按代码拉全量再本地筛年报
    flt = f'(SECURITY_CODE="{code}")'
    raw = _paged("RPT_F10_FINANCE_MAINFINADATA", cols, flt, page_size=50)
    rs = sorted([r for r in raw if str(r.get("REPORT_DATE") or "")[:10].endswith("12-31")],
                key=lambda x: str(x.get("REPORT_DATE"))[:10])
    # 同一年可能有多条（原报+调整报），按年份取最后一条，避免重复年份干扰序列
    byyear = {}
    for r in rs:
        byyear[str(r["REPORT_DATE"])[:4]] = r
    rs = [byyear[k] for k in sorted(byyear)]
    roes = [float(r["ROEJQ"]) for r in rs if r.get("ROEJQ") is not None]
    gms = [float(r["XSMLL"]) for r in rs if r.get("XSMLL") is not None]
    nps = [float(r["PARENTNETPROFIT"]) for r in rs if r.get("PARENTNETPROFIT") is not None]
    if not roes:
        return None
    srt = sorted(roes)
    mid = srt[len(srt) // 2]
    low = min(roes)
    gm_lo, gm_hi = (min(gms), max(gms)) if gms else (None, None)
    # 周期/一次性判定（V5.5④ 的具体化）
    flags = []
    if low < 8:
        flags.append(f"ROE 最低 {low:.1f}%（底部塌，疑似周期/景气驱动）")
    if nps and min(nps) <= 0:
        flags.append("十年有亏损年")
    # V5.6 修订：持续成长（净利年年上台阶）≠ 周期。旧逻辑 max/min>10 会把
    # 亿联 0.9→26.5亿(14年29倍)、海天 7.1→70.4亿 这类成长股当成强周期误杀。
    # 真周期的特征是「涨上去又跌下来」——改用单年净利下滑>30% 判定。
    drops = [nps[i] / nps[i - 1] - 1 for i in range(1, len(nps)) if nps[i - 1] > 0]
    if drops and min(drops) < -0.30:
        flags.append(f"净利单年下滑 {-min(drops) * 100:.0f}%（周期波动）")
    if gm_hi is not None and gm_hi - gm_lo > 40:
        flags.append(f"毛利率 {gm_lo:.0f}→{gm_hi:.0f} 剧变（业务不稳定）")
    return {"roe_mid": round(mid, 1), "roe_low": round(low, 1),
            "gm_lo": round(gm_lo, 1) if gm_lo is not None else None,
            "gm_hi": round(gm_hi, 1) if gm_hi is not None else None,
            "periods": len(rs), "flags": flags}


def stage2(cands, out_dir):
    cols = "SECURITY_CODE,REPORT_DATE,ROEJQ,XSMLL,PARENTNETPROFIT"
    print(f"[2/3] 十年稳定性验证：逐只拉年报，剔周期股与一次性暴利（{len(cands)} 只）")
    out = []
    for i, r in enumerate(cands, 1):
        st = ten_year_stability(r["code"], cols)
        if st is None:
            continue
        r["stability"] = st
        r["stable"] = not st["flags"]
        out.append(r)
        if i % 10 == 0:
            print(f"      已验证 {i}/{len(cands)}")
        time.sleep(0.12)
    stable = [r for r in out if r["stable"]]
    print(f"      稳定一流生意 {len(stable)} 只，剔周期/一次性 {len(out) - len(stable)} 只")
    json.dump({"stable": stable, "rejected": [r for r in out if not r["stable"]]},
              open(os.path.join(out_dir, OUT_STABLE), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"      → {OUT_STABLE}")
    return stable


# ---------------- 第三段：TTM 定价（最新盈利 + 合理价区间） ----------------
def ttm(net_profit_fy25, np_9m26, yoy_9m26):
    """用 2025 年报 + 2026 三季报还原 TTM 净利（同比口径还原 2025 前三季）。
    V5.6 纠错：定价必须用最新 TTM，不用静态年报净利——后者会系统性低估伟大公司。
    注意：东财 PARENTNETPROFITTZ 单位是【百分数】（-4.956 = -4.956%），不是小数。"""
    try:
        if yoy_9m26 is None:
            return None
        yoy = float(yoy_9m26) / 100.0          # 百分数 → 小数
        if yoy <= -0.99:                        # 同比跌超 99%（净利近归零），还原失真
            return None
        q1q3_25 = float(np_9m26) / (1 + yoy)
        q4_25 = float(net_profit_fy25) - q1q3_25
        return q4_25 + float(np_9m26)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def realtime(codes):
    """腾讯实时行情：现价、PE_TTM、PB、总市值。"""
    out = {}
    gs = [codes[i:i + 30] for i in range(0, len(codes), 30)]
    for grp in gs:
        prefixed = [("sh" if c.startswith(("6", "9")) else "sz" if c.startswith(("0", "3"))
                     else "bj") + c for c in grp]
        url = "http://qt.gtimg.cn/q=" + ",".join(prefixed)
        try:
            import urllib.request
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                text = r.read().decode("gbk", errors="replace")
        except Exception as e:
            print(f"  ! 行情失败：{e}", file=sys.stderr)
            continue
        for line in text.split(";"):
            m = re.search(r'v_\w+="([^"]+)"', line)
            if not m:
                continue
            f = m.group(1).split("~")
            if len(f) < 47:
                continue
            out[f[2]] = {"price": f[3], "pe_ttm": f[39], "pb": f[46], "mktcap": f[45]}
    return out


def stage3(cands, out_dir, report_date):
    print(f"[3/3] TTM 定价：最新盈利 + 合理价区间（15/18/22×，伟大公司不打八折）")
    # 拉 2025 年报净利与 2026 三季报净利/同比，用于还原 TTM
    rt = realtime([r["code"] for r in cands])
    out = []
    cols = "SECURITY_CODE,REPORT_DATE,PARENTNETPROFIT,PARENTNETPROFITTZ"
    for r in cands:
        code = r["code"]
        flt = f'(SECURITY_CODE="{code}")'
        raw = _paged("RPT_F10_FINANCE_MAINFINADATA", cols, flt, page_size=50)
        # 东财日期带时间后缀（"2025-12-31 00:00:00"），必须截前 10 位再比
        annual = [x for x in raw if str(x.get("REPORT_DATE") or "")[:10] == "2025-12-31"]
        q3 = [x for x in raw if str(x.get("REPORT_DATE") or "")[:10] == "2026-09-30"]
        q = rt.get(code, {})
        try:
            price = float(q.get("price") or 0)
            mktcap_yi = float(q.get("mktcap") or 0)   # 腾讯行情字段45：总市值，单位【亿元】
            # 市值(亿元) ÷ 现价(元) = 股数(亿股)，V5.3 口径，不用 SHARE_CAPITAL
            shares_yi = mktcap_yi / price if price else 0
        except (TypeError, ValueError, ZeroDivisionError):
            price = mktcap_yi = shares_yi = 0
        t = None
        if annual and q3:
            t = ttm(annual[0].get("PARENTNETPROFIT"), q3[0].get("PARENTNETPROFIT"),
                    q3[0].get("PARENTNETPROFITTZ"))   # 东财净利单位：元
        rec = dict(r)
        rec["price"] = price
        rec["shares_yi"] = round(shares_yi, 2) if shares_yi else None
        if t and shares_yi:
            ttm_np_yi = t / 1e8                        # 元 → 亿元
            eps = ttm_np_yi / shares_yi                # 亿元 ÷ 亿股 = 元/股
            rec.update({"ttm_np_yi": round(ttm_np_yi, 2), "ttm_eps": round(eps, 2),
                        "pe_calc": round(price / eps, 1) if eps else None,
                        "px_15x": round(eps * 15, 1), "px_18x": round(eps * 18, 1),
                        "px_22x": round(eps * 22, 1)})
        else:
            rec.update({"ttm_np_yi": None, "ttm_eps": None, "pe_calc": None,
                        "px_15x": None, "px_18x": None, "px_22x": None})
        out.append(rec)
        time.sleep(0.12)

    out.sort(key=lambda r: (r.get("ttm_np_yi") or 0), reverse=True)
    json.dump(out, open(os.path.join(out_dir, OUT_FINAL), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    write_md(out, os.path.join(out_dir, OUT_MD))
    print(f"      → {OUT_FINAL}\n      → {OUT_MD}")
    return out


def write_md(rows, path):
    lines = ["# 正面挑选一流生意 · 报告", "",
             "> 一流生意的正面硬指标往上挑 → 十年稳定性剔周期 → 最新 TTM 定价。",
             "> 整买倍数与分档为操作化口径·非手册原话；不构成投资建议。", "",
             "| 代码 | 名称 | ROE中位/最低 | 毛利区间 | TTM净利 | 现价 | PE | 15× | 18× | 22× |",
             "|:--|:--|:--|:--|--:|--:|--:|--:|--:|--:|"]
    for r in rows:
        st = r.get("stability", {})
        lines.append(
            f"| {r['code']} | {r['name']} | {st.get('roe_mid','-')}/{st.get('roe_low','-')}% "
            f"| {st.get('gm_lo','-')}→{st.get('gm_hi','-')}% | {r.get('ttm_np_yi') or '-'}亿 "
            f"| {r.get('price') or '-'} | {r.get('pe_calc') or r.get('pe_ttm') or '-'} "
            f"| {r.get('px_15x') or '-'} | {r.get('px_18x') or '-'} | {r.get('px_22x') or '-'} |")
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="正面挑选一流生意 V5.6")
    ap.add_argument("--stage", type=int, choices=[1, 2, 3])
    ap.add_argument("--report-date", default=None)
    ap.add_argument("--min-roe", type=float, default=DEFAULTS["min_roe"])
    ap.add_argument("--min-gm", type=float, default=DEFAULTS["min_gm"])
    ap.add_argument("--min-nm", type=float, default=DEFAULTS["min_nm"])
    ap.add_argument("--max-debt", type=float, default=DEFAULTS["max_debt"])
    ap.add_argument("--min-rev", type=float, default=DEFAULTS["min_rev"])
    ap.add_argument("--out-dir", default=".")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    rd = a.report_date or latest_annual_report()
    th = {"min_roe": a.min_roe, "min_gm": a.min_gm, "min_nm": a.min_nm,
          "max_debt": a.max_debt, "min_rev": a.min_rev}

    if a.stage in (None, 1):
        cands = stage1(rd, th, a.out_dir)
    else:
        cands = json.load(open(os.path.join(a.out_dir, OUT_CAND), encoding="utf-8"))["rows"]
    if a.stage in (None, 2):
        stable = stage2(cands, a.out_dir)
    elif a.stage == 3:
        stable = json.load(open(os.path.join(a.out_dir, OUT_STABLE), encoding="utf-8"))["stable"]
    else:
        return
    if a.stage in (None, 3):
        stage3(stable, a.out_dir, rd)


if __name__ == "__main__":
    main()
