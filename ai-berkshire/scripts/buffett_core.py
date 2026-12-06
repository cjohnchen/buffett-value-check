#!/usr/bin/env python3
"""
AI-Berkshire V5 — 巴菲特闸门核心（融合 buffett-value-check）

两个口径，别混用：
  full   ：有 EBIT / 折旧 时，按原信口径算「税前 ROIC」「资本支出÷折旧」
  approx ：只有 A 股三张表摘要（净利/营收/总资产/流动负债/OCF/CAPEX）时，
           算「税后 ROIC」「现金支出强度 CAPEX÷OCF」「增量回报」，门槛按税后折算

对外只暴露 4 个函数：
  gate(code)                  → 一票否决项 + 分类 + 折价门槛（供 orchestrator / A20 用）
  compute_from_rows(rows)     → 纯算术，喂 JSON/CSV 也行（离线可测）
  classify(metrics)           → 'A' / 'B' / 'C'
  discount_for(cls)           → 0.20 / 0.30 / None（操作化口径，非原话）
"""

import os, sys, json

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ===== 门槛（操作化口径，非原话；原信只讲原则，不给阈值） =====
TH = {
    "full":   {"A": (0.20, 0.20), "B": (0.12, 0.10)},   # (ROIC 中位数, 增量回报) 税前
    "approx": {"A": (0.15, 0.15), "B": (0.08, 0.08)},   # 税后口径，已折算
}
DISCOUNT = {"A": 0.20, "B": 0.30, "C": None}


def _n(x):
    try:
        if x is None:
            return None
        v = float(x)
        return v
    except (TypeError, ValueError):
        return None


PERIOD_RANK = {"一季报": 1, "中报": 2, "三季报": 3, "年报": 4}


def _period_key(label):
    """'2024三季报' → (2024, 3)；'2023-12-31' → (2023, 4)。排序用，不改变原标签。"""
    import re
    if label is None:
        return (0, 0)
    s = str(label)
    m = re.match(r"\s*(\d{4})[-年]?(\d{1,2})?[-月]?(\d{1,2})?", s)
    year = int(m.group(1)) if m and m.group(1) else 0
    if "年报" in s:
        return (year, 4)
    for k, v in PERIOD_RANK.items():
        if k in s:
            return (year, v)
    if s.endswith("12-31"):
        return (year, 4)
    return (year, 0)


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


# ===== 口径一：完整数据（JSON/CSV：ebit/capex/depreciation 都有） =====
def compute_from_rows(rows, mode="auto"):
    """rows: [{'year','revenue','ebit','net_income','ocf','capex','depreciation',
               'receivables','inventory','payables','fixed_assets','goodwill',
               'interest_debt','equity','dividends','market_cap','price'}]，按年份升序"""
    if not rows:
        return {"error": "无数据"}
    rows = sorted(rows, key=lambda r: _period_key(r.get("year")))
    if mode == "auto":
        # 有 EBIT 才走税前完整口径；否则退到 A 股近似口径（净利/总资产-流动负债）
        has_ebit = any(_n(r.get("ebit")) is not None for r in rows)
        mode = "full" if has_ebit else "approx"

    cap_basis = {"name": "净资产(≈ROE)", "note": "缺流动负债，退化为净资产口径"}

    def ic(r):
        if mode == "full":
            nwc = (_n(r.get("receivables")) or 0) + (_n(r.get("inventory")) or 0) - (_n(r.get("payables")) or 0)
            fa = _n(r.get("fixed_assets")) or 0
            gw = _n(r.get("goodwill")) or 0
            v = nwc + fa + gw
            return v if v > 0 else None
        ta, cl, eq = _n(r.get("total_assets")), _n(r.get("current_liab")), _n(r.get("equity"))
        if ta is not None and cl is not None:
            cap_basis["name"] = "总资产−流动负债"
            cap_basis["note"] = "标准投入资本口径"
            v = ta - cl
            return v if v > 0 else None
        if eq is not None and eq > 0:
            return eq
        return None

    roics, ccs, cap_int = [], [], []
    for r in rows:
        cap = ic(r)
        base = _n(r.get("ebit")) if mode == "full" else _n(r.get("net_income"))
        if cap and base is not None and cap > 0:
            roics.append(base / cap)
        ocf, ni = _n(r.get("ocf")), _n(r.get("net_income"))
        if ocf is not None and ni and ni > 0:
            ccs.append(ocf / ni)
        capex = _n(r.get("capex"))
        if capex is not None:
            if mode == "full" and _n(r.get("depreciation")):
                cap_int.append(capex / _n(r.get("depreciation")))
            elif ocf and ocf > 0:
                cap_int.append(capex / ocf)

    a, b = rows[0], rows[-1]
    inc_ret = None
    ica, icb = ic(a), ic(b)
    ba = _n(a.get("ebit")) if mode == "full" else _n(a.get("net_income"))
    bb = _n(b.get("ebit")) if mode == "full" else _n(b.get("net_income"))
    if a.get("basis") == "mixed":
        inc_ret = None  # 季度/年报混算会得出假结论，宁可不给
    elif None not in (ica, icb, ba, bb):
        dic, deb = icb - ica, bb - ba
        if dic > 0:
            inc_ret = deb / dic
        elif dic <= 0 and deb > 0:
            inc_ret = 99.0  # 「几乎没多投钱」

    m = {
        "mode": mode,
        "capital_basis": cap_basis["name"] if mode != "full" else "投入资本(应收+存货−应付+固定+商誉)",
        "capital_note": cap_basis["note"] if mode != "full" else "",
        "periods": len(rows),
        "roic_median": _median(roics),
        "roic_series": [round(x, 4) for x in roics],
        "cash_conv_median": _median(ccs),
        "capex_intensity_median": _median(cap_int),
        "incremental_return": inc_ret,
        "span": f"{a.get('year')}…{b.get('year')}",
        "basis": a.get("basis", "unknown"),
    }
    m["class"] = classify(m)
    m["discount"] = DISCOUNT.get(m["class"])
    return m


# ===== 分类 =====
def classify(m):
    if not m or m.get("roic_median") is None:
        return "?"
    a_th, b_th = TH[m["mode"]]["A"], TH[m["mode"]]["B"]
    roic = m["roic_median"]
    inc = m["incremental_return"]
    if roic >= a_th[0] and (inc is None or inc >= a_th[1]):
        return "A"
    if roic >= b_th[0] and (inc is None or inc >= b_th[1]):
        return "B"
    return "C"


def discount_for(cls):
    return DISCOUNT.get(cls)


# ===== 口径二：从 A 股三张表摘要取数 =====
def loads_from_fetcher(code):
    """从 data_fetcher 拉三张表摘要 → 统一 rows（单位：亿元）"""
    from scripts.data_fetcher import fetch_income_data, fetch_balance_data, fetch_cashflow_data
    inc = fetch_income_data(code) or []
    bal = fetch_balance_data(code) or []
    cf = fetch_cashflow_data(code) or []

    def key(r):
        return str(r.get("report_date", ""))[:10]

    merged = {}
    for src, tag in ((inc, "i"), (bal, "b"), (cf, "c")):
        for r in src:
            k = key(r)
            if not k:
                continue
            merged.setdefault(k, {"year": k})[tag] = r

    def is_annual(k):
        return "年报" in str(k) or str(k).endswith("12-31")

    rows = []
    for k in sorted(merged, key=_period_key):
        d = merged[k]
        i, b, c = d.get("i", {}), d.get("b", {}), d.get("c", {})
        rows.append({
            "year": k,
            "revenue": _n(i.get("revenue")),
            "net_income": _n(i.get("profit")),
            "gross_margin": _n(i.get("gross_margin")),
            "roe": _n(i.get("roe")),
            "ocf": _n(c.get("operating_cf")),
            "capex": _n(c.get("capex")),
            "total_assets": _n(b.get("total_assets")),
            "total_liab": _n(b.get("total_liab")),
            "current_liab": _n(b.get("current_liab")),
            "current_assets": _n(b.get("current_assets")),
            "goodwill": _n(b.get("goodwill")),
            "equity": _n(b.get("net_assets")),
        })
    annual = [r for r in rows if is_annual(r["year"])]
    # 年报 ≥2 期就用年报（同口径可比）；否则退回全期并在 gate 里标注 period_mix
    if len(annual) >= 2:
        for r in annual:
            r["basis"] = "annual"
        return annual
    for r in rows:
        r["basis"] = "mixed"
    return rows


# ===== 九条不买清单里「数据能判」的部分（其余靠人工/券商查证） =====
FIN_WORDS = ("银行", "保险", "证券", "金融", "信托", "租赁", "券商")


def is_financial(industry="", name=""):
    t = f"{industry}{name}"
    return any(w in t for w in FIN_WORDS)


def veto_items(rows, m, industry="", name=""):
    hits = []
    fin = is_financial(industry, name)
    last = rows[-1] if rows else {}
    # 4 号：高成长但烧钱（CAPEX/OCF > 1，或经营现金流为负）
    ci = m.get("capex_intensity_median")
    if ci is not None and ci > 1.0 and not fin:
        hits.append({"no": 4, "type": "增长吞现金", "evidence": f"资本支出/经营现金流中位数 {ci:.2f} > 1.0"})
    if not fin and _n(last.get("ocf")) is not None and _n(last.get("ocf")) < 0:
        hits.append({"no": 4, "type": "经营现金流为负", "evidence": f"最近期 OCF {last.get('ocf')} 亿元"})
    # 5 号：高杠杆。金融业的负债是原料不是风险，跳过（改用李录五分钟法看 PB/PE）
    ta, tl = _n(last.get("total_assets")), _n(last.get("total_liab"))
    if fin:
        pass
    elif ta and tl and ta > 0:
        ratio = tl / ta
        if ratio > 0.70:
            hits.append({"no": 5, "type": "高杠杆", "evidence": f"资产负债率 {ratio*100:.0f}% > 70%"})
    # 1 号：现金转换崩（连续两期 OCF/NI < 0.7）
    ccs = [x for x in (_n(r.get("ocf")) / _n(r.get("net_income"))
                       if (_n(r.get("ocf")) is not None and _n(r.get("net_income"))) else None
                       for r in rows) if x is not None]
    if not fin and len(ccs) >= 2 and ccs[-1] < 0.7 and ccs[-2] < 0.7:
        hits.append({"no": 1, "type": "利润不含金", "evidence": f"OCF/净利 连续两期 {ccs[-2]:.2f}、{ccs[-1]:.2f}"})
    # 9 号：增量资本回报 < 8%（增长毁损价值）
    inc = m.get("incremental_return")
    if inc is not None and inc < 0.08 and inc < 90:
        hits.append({"no": 9, "type": "增量回报过低", "evidence": f"增量回报 {inc*100:.1f}% < 8%"})
    return hits


def gate(code, mode="approx", industry="", name=""):
    """一票否决 + 分类 + 折价门槛。返回 dict，调用方据此决定是否继续跑 19 个 Agent。"""
    try:
        rows = loads_from_fetcher(code)
    except Exception as e:
        return {"code": code, "ok": False, "error": f"取数失败: {e}"}
    if len(rows) < 2:
        return {"code": code, "ok": False, "error": "财务数据不足 2 期，闸门无法判定（结论应视为放弃）"}

    m = compute_from_rows(rows, mode=mode)
    veto = veto_items(rows, m, industry, name)
    mixed = m.get("basis") == "mixed"
    if mixed:
        # 只有混期数据时，增量回报不成立 → 撤掉基于它的否决
        veto = [v for v in veto if v["no"] != 9]
    cls = m.get("class")
    if m["periods"] < 3:
        verdict = "数据不足→放弃"
    elif veto:
        verdict = "否决"
    elif cls in ("A", "B"):
        verdict = "通过"
    else:
        verdict = "观察（类C）"
    return {
        "code": code,
        "ok": True,
        "mode": mode,
        "periods": m["periods"],
        "span": m["span"],
        "basis": m.get("basis"),
        "capital_basis": m.get("capital_basis"),
        "financial": is_financial(industry, name),
        "period_mix_warning": mixed,
        "metrics": {
            "roic_median": None if m["roic_median"] is None else round(m["roic_median"], 4),
            "income_median": None if m["cash_conv_median"] is None else round(m["cash_conv_median"], 4),
            "capex_intensity_median": None if m["capex_intensity_median"] is None else round(m["capex_intensity_median"], 3),
            "incremental_return": None if m["incremental_return"] is None else round(m["incremental_return"], 4),
        },
        "class": cls,
        "discount_required": discount_for(cls),
        "veto": veto,
        "verdict": verdict,
        "note": ("⚠ 仅有混期数据（季度/年报混排），增量回报已停算，结论只能当草稿；请补齐年报。" if mixed else "")
                + "approx 口径为税后 ROIC 近似，门槛 15%/8%；full 口径为税前 20%/12%。折价为操作化口径，非原信原话。",
    }


if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    if code:
        print(json.dumps(gate(code), ensure_ascii=False, indent=2))
    else:
        print(__doc__)
