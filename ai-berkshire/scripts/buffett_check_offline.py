#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
buffett_check_offline.py — 离线版四数计算（完整口径：需 EBIT/折旧）
用途：手里有完整报表时用这个；只有 A 股三张表摘要时用 scripts/buffett_core.py

用途：把一家公司的多年财务数据喂进来，直接算出：
  1) 税前 ROIC（逐年 + 中位数）
  2) 增量资本回报（期末 vs 期初）
  3) 现金转换率（经营现金流 / 净利润）
  4) 资本支出 / 折旧
  5) 一美元测试（留存收益 → 市值）
  6) 有息负债 / 有形资产
并给出 A/B/C 分类与安全边际判定。

用法：
  python3 buffett_check.py sample.json
  python3 buffett_check.py my.json --discount-A 0.20 --discount-B 0.30
  python3 buffett_check.py my.csv          # 首行为字段名，每行一年

字段（能填多少填多少，缺的用 null；名称大小写不敏感）：
  year, revenue, ebit, net_income, ocf, capex, depreciation,
  receivables, inventory, payables, current_assets, current_liab,
  fixed_assets, goodwill, interest_debt, equity, shares, dividends,
  eps, price, market_cap

口径说明（固定，不要每家公司换口径）：
  投入资本 = (应收 + 存货 − 应付) + 固定资产净额 + 商誉
            若缺应收/存货/应付，退化为 净营运资本≈0，只用固定资产+商誉
  税前 ROIC = EBIT / 投入资本
  增量回报   = (期末 EBIT − 期初 EBIT) / (期末投入资本 − 期初投入资本)
  现金转换率 = OCF / 净利润
"""

import sys, json, csv, statistics


def num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(",", "")
    if s in ("", "-", "null", "None", "NA", "n/a"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


FIELDS = ["year", "revenue", "ebit", "net_income", "ocf", "capex", "depreciation",
          "receivables", "inventory", "payables", "current_assets", "current_liab",
          "fixed_assets", "goodwill", "interest_debt", "equity", "shares",
          "dividends", "eps", "price", "market_cap"]


def load(path):
    if path.lower().endswith(".json"):
        raw = json.load(open(path, encoding="utf-8"))
        rows = raw["years"] if isinstance(raw, dict) and "years" in raw else raw
        name = raw.get("name", "") if isinstance(raw, dict) else ""
    else:
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
        name = ""
    out = []
    for r in rows:
        d = {}
        for k, v in r.items():
            if k is None:
                continue
            d[k.strip().lower()] = v
        out.append({f: num(d.get(f)) for f in FIELDS})
    out = [r for r in out if r.get("year") is not None]
    out.sort(key=lambda r: r["year"])
    return name, out


def invested_capital(r):
    nwc = 0.0
    have_nwc = False
    if r["receivables"] is not None or r["inventory"] is not None or r["payables"] is not None:
        ar = r["receivables"] or 0.0
        inv = r["inventory"] or 0.0
        ap = r["payables"] or 0.0
        nwc = ar + inv - ap
        have_nwc = True
    fa = r["fixed_assets"] or 0.0
    gw = r["goodwill"] or 0.0
    if not have_nwc and fa == 0.0 and gw == 0.0:
        return None
    return nwc + fa + gw


def fmt(x, pct=False, nd=1):
    if x is None:
        return "—"
    if pct:
        return f"{x*100:.{nd}f}%"
    return f"{x:,.{nd}f}"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = {}
    for a in sys.argv[1:]:
        if a.startswith("--") and "=" in a:
            k, v = a[2:].split("=", 1)
            opts[k] = float(v)
        elif a.startswith("--"):
            pass
    # 兼容 --discount-A 0.2 这种写法
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a in ("--discount-A", "--discount-B") and i + 1 < len(argv):
            opts[a[2:]] = float(argv[i + 1])
    if not args:
        print(__doc__)
        sys.exit(1)

    name, rows = load(args[0])
    if len(rows) < 2:
        print("至少需要两年数据。")
        sys.exit(1)
    if len(rows) < 5:
        print("⚠ 数据期数 <5：中位数与增量回报都不可靠，结论只能当草稿。请补到 8—10 期。\n")

    print("=" * 74)
    print(f"公司：{name or '(未命名)'}    年份：{rows[0]['year']:.0f} — {rows[-1]['year']:.0f}    {len(rows)} 期")
    print("=" * 74)
    print(f"{'年份':>6} {'税前ROIC':>10} {'现金转换':>10} {'资本支出/折旧':>13} {'净利率':>9} {'有息负债/有形资产':>16}")
    roics, ccs, capds = [], [], []
    for r in rows:
        ic = invested_capital(r)
        roic = (r["ebit"] / ic) if (ic and r["ebit"] is not None and ic > 0) else None
        cc = (r["ocf"] / r["net_income"]) if (r["ocf"] is not None and r["net_income"]) else None
        capd = (r["capex"] / r["depreciation"]) if (r["capex"] is not None and r["depreciation"]) else None
        nm = (r["net_income"] / r["revenue"]) if (r["net_income"] is not None and r["revenue"]) else None
        ta = None
        if r["interest_debt"] is not None:
            base = r["equity"]
            if base is None and ic is not None:
                base = ic
            if base:
                ta = r["interest_debt"] / base
        if roic is not None:
            roics.append(roic)
        if cc is not None:
            ccs.append(cc)
        if capd is not None:
            capds.append(capd)
        print(f"{r['year']:>6.0f} {fmt(roic, True):>10} {fmt(cc, True):>10} "
              f"{fmt(capd, False, 2):>13} {fmt(nm, True):>9} {fmt(ta, True):>16}")

    med = lambda xs: statistics.median(xs) if xs else None
    print("-" * 74)
    print(f"中位数：ROIC {fmt(med(roics), True)}   现金转换 {fmt(med(ccs), True)}   资本支出/折旧 {fmt(med(capds), False, 2)} 倍")
    print(f"均值  ：ROIC {fmt(sum(roics)/len(roics) if roics else None, True)}   现金转换 {fmt(sum(ccs)/len(ccs) if ccs else None, True)}")

    # 增量资本回报
    a, b = rows[0], rows[-1]
    ica, icb = invested_capital(a), invested_capital(b)
    inc = None
    if ica is not None and icb is not None and a["ebit"] is not None and b["ebit"] is not None:
        dic = icb - ica
        deb = b["ebit"] - a["ebit"]
        if dic > 0:
            inc = deb / dic
        elif dic <= 0 and deb > 0:
            inc = float("inf")
    print("-" * 74)
    print(f"增量资本回报（{a['year']:.0f}→{b['year']:.0f}）："
          f"增量资本 {fmt(None if ica is None or icb is None else icb-ica, False, 0)}，"
          f"增量EBIT {fmt(None if a['ebit'] is None or b['ebit'] is None else b['ebit']-a['ebit'], False, 0)}，"
          f"回报 {'∞（几乎没多投钱）' if inc == float('inf') else fmt(inc, True)}")

    # 一美元测试
    od = None
    if all(r["eps"] is not None for r in rows) or all(r["net_income"] is not None for r in rows):
        key = "eps" if all(r["eps"] is not None for r in rows) else "net_income"
        cum = sum(r[key] for r in rows[1:])
        div = sum((r["dividends"] or 0.0) for r in rows[1:])
        retained = cum - div
        mc_a, mc_b = a["market_cap"], b["market_cap"]
        if retained and retained > 0 and mc_a and mc_b:
            od = (mc_b - mc_a) / retained
    if od is not None:
        print(f"一美元测试：留存 {fmt(retained, False, 0)}，市值增加 {fmt(mc_b-mc_a, False, 0)}，"
              f"每 1 元留存创造 {od:.2f} 元市值 → {'合格' if od >= 1 else ('偏低，应考虑加大分红/回购' if od < 0.8 else '边缘')}")
    else:
        print("一美元测试：数据不足（需 net_income/eps、dividends、market_cap）")

    # 分类
    rmed, imed = med(roics), (inc if inc != float("inf") else 1.0)
    if rmed is None:
        cls, why = "数据不足", "ROIC 算不出来"
    elif rmed >= 0.20 and (imed is None or imed >= 0.20):
        cls, why = "类A 伟大生意", f"ROIC 中位数 {rmed*100:.0f}%，增量回报 {'∞' if imed is None else f'{imed*100:.0f}%'}"
    elif rmed >= 0.12 and (imed is None or imed >= 0.10):
        cls, why = "类B 良好生意", f"ROIC 中位数 {rmed*100:.0f}%，增量回报 {'—' if imed is None else f'{imed*100:.0f}%'}"
    else:
        cls, why = "类C 糟糕生意", f"ROIC 中位数 {rmed*100:.0f}%，增量回报 {'—' if imed is None else f'{imed*100:.0f}%'}"

    dA = opts.get("discount-A", 0.20)
    dB = opts.get("discount-B", 0.30)
    need = dA if cls.startswith("类A") else dB
    price = b["price"]
    print("-" * 74)
    print(f"分类：{cls}  （{why}）")
    print(f"安全边际门槛：需相对内在价值下沿折价 ≥ {need*100:.0f}%")
    if price:
        print(f"当前价 {price:.2f} → 允许最高买入价 = 内在价值下沿 × {1-need:.2f}；即下沿需 ≥ {price/(1-need):.2f}")
    print("-" * 74)
    flags = []
    if med(ccs) is not None and med(ccs) < 0.70:
        flags.append("⚠ 现金转换率中位数 <70%：利润含金量低，查应收/存货")
    # capex/折旧 只反映「资产更新压力」；轻资产公司折旧极少，单看倍数会误报
    # （如茅台 capex 31 亿/折旧 22 亿 = 1.4 倍，但只占营收 1.8%，并非吞现金）。
    # 因此加一道绝对强度约束：资本支出占营收 ≥5% 才视为「要不断投钱」。
    capex_rev = (b["capex"] / b["revenue"]) if (b["capex"] is not None and b["revenue"]) else None
    if med(capds) is not None and med(capds) > 1.5 and (capex_rev is None or capex_rev >= 0.05):
        flags.append("⚠ 资本支出/折旧 >1.5 倍且占营收 ≥5%：赚的钱要不断投回去，扣分")
    if inc is not None and inc != float("inf") and inc < 0.10:
        flags.append("⚠ 增量资本回报 <10%：增长在毁损价值（1992 年信）")
    if od is not None and od < 0.80:
        flags.append("⚠ 一美元测试 <0.8：留存收益没变成市值，应加大分红/回购")
    if b["interest_debt"] is not None and b["equity"] and b["interest_debt"] / b["equity"] > 1.0:
        flags.append("⚠ 有息负债 > 权益：高杠杆行业要算最坏情况（1990 年信）")
    print("红灯检查：")
    print("\n".join("  " + f for f in flags) if flags else "  无")
    print("=" * 74)
    print("下一步：把结果填进 references/templates.md 的「一页纸选股表」，再走卖出决策树。")


if __name__ == "__main__":
    main()
