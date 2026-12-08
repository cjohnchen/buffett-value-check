# -*- coding: utf-8 -*-
"""
moat_value.py — 以长期国债折现替代 PE 倍数的定价脚本（V6.2）

为什么存在：
    V6.0 及以前，`pick_leaders.py` 的定价是 eps × 15/18/22，属相对估值。
    巴菲特 1996 股东大会：「我们一般参照长期国债收益率……这个估值理念纯粹是
    未来的现金流折现。不管现金来自一家高风险的企业还是一家安全的企业，
    现金都是一模一样的。」→ 折现率统一用长期国债，不用 PE 倍数当内在价值。

V6.2 修正（对照 V6.1 的四处算错，逐条可验证）：
    1) 所有者收益 = 净利 + max(0, D&A中位 − 维护性capex中位)
       维护性 capex 取 min(capex中位, D&A中位)。V6.1 把全部 capex 当维护性支出扣，
       万华 capex 326 亿 / D&A 152 亿，owner 被压到 75 亿（净利 125 亿）——扩张投资
       的回报已由 g1 体现，再扣一次是双重惩罚。改后 owner ≈ 净利，仅折旧虚高的
       重资产（水电/路产）owner 高于净利，与巴菲特「所有者收益通常接近净利」一致。
    2) 基数双向：base = (近5年中位数 + 最新年) / 2。V6.1 只在最新年 > 中位×1.5 时上调，
       从不下调 —— 五粮液 2025 净利 89.5 亿仍用 2022 年的 253 亿做基数，虚增 1.8 倍。
       分歧 >40% 时单独报警，要求人工定基数，不由模型替人判断周期。
    3) 权益 = EV − 净债务 − 少数股东权益。漏扣少数股东会把子公司的钱算给母股东
       （中国神华少数股东权益 969 亿）。
    4) 折现率 = max(Rf, 3.0%) + ERP。中国 10 年期国债 2026-10 仅 1.65%，直接用会把
       ERP 4%/5% 两档压成同一个 r（5.65%/6.65% 均被 clamp 到 6.5%），区间失去意义；
       3.0% 取 2010–2025 国债收益率中枢，属正常化处理，不含预测。

口径（全部可审计，不硬编码估值结果）：
    r      = max(Rf, 3.0%) + ERP，ERP 4%/5%/6% 三档
    owner  = 净利 + max(0, D&A中位 − min(capex中位, D&A中位))
    base   = (近5年 owner 中位数 + 最新年 owner) / 2
    g1     = min(营收CAGR, 净利CAGR)，clip 到 [0, 6%]（不线性外推高增长）
    g2     = 第 6–10 年由 g1 线性衰减至永续
    g      = 2.5%，永续乘数上限由 r 自然约束（r−g ≥ 4.5%）
    显式预测 10 年 + 永续，不搞 3 年拍脑袋。

已知局限（不掩饰）：
    - 未用扣非净利。owner 含非经常性损益，投资收益占比高的公司会偏高。
    - 少数股东权益按账面值扣，控股型公司可能低估其市值。
    - g1 上限 6% 会低估真正的高成长（宁德 45% 增长按 6% 算），属保守偏差。

用法：
    python3 moat_value.py 600900 600377 600519
    python3 moat_value.py --file watchlist.txt --erp 4.0
    python3 moat_value.py 600900 --json out.json

输出：每股内在价值（低/中/高）、现价、折价率、击球区判定、PE 交叉验证。
注意：金融股（银行/保险/券商）FCF 不适用，自动标 SKIP。
"""
import argparse
import json
import re
import statistics
import sys
from functools import lru_cache
import time
import urllib.request

HDR = {"User-Agent": "Mozilla/5.0"}
OECD_URL = ("https://sdmx.oecd.org/public/rest/data/"
            "OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/CHN.M.IRLT........"
            "?startPeriod={start}&format=csvfilewithlabels")

# 中国 10 年期国债 2010–2025 收益率中枢约 3.0–3.2%。低于此值时按中枢正常化，
# 否则「Rf 1.65% + ERP 4%」会把所有股票算成低估，折现率失去约束力。
RF_FLOOR = 3.0
G_TERM = 0.025
G1_CAP = 0.06


# ---------------- 无风险利率 ----------------
def risk_free_rate(cache="/tmp/chn_10y_cache.json"):
    """中国 10 年期国债收益率（%）。OECD 月度，取最新非空值；失败读缓存。"""
    try:
        raw = urllib.request.urlopen(
            urllib.request.Request(OECD_URL.format(start="2022-01"), headers=HDR),
            timeout=40).read().decode("utf-8", "ignore")
        rows = []
        for line in raw.splitlines()[1:]:
            parts = line.split(",")
            if len(parts) < 25:
                continue
            period, val = parts[22], parts[24]
            if period and val not in ("", None):
                try:
                    rows.append((period, float(val)))
                except ValueError:
                    pass
        if not rows:
            raise ValueError("OECD 无有效观测")
        rows.sort()
        period, val = rows[-1]
        out = {"rate": val, "period": period, "source": "OECD SDMX IRLT (China, monthly)"}
        json.dump(out, open(cache, "w"), ensure_ascii=False)
        return out
    except Exception as e:
        try:
            d = json.load(open(cache))
            d["stale"] = True
            d["note"] = "OECD 拉取失败（%s），用本地缓存" % str(e)[:60]
            return d
        except Exception:
            # 最后兜底：宁可报错，不静默用一个猜的数字
            raise RuntimeError("无法取得无风险利率：%s" % e)


# ---------------- 原始报表 ----------------
@lru_cache(maxsize=256)
def _sina_cashflow(code):
    u = ("https://money.finance.sina.com.cn/corp/go.php/vDOWN_CashFlow/"
         "displaytype/4/stockid/%s/ctrl/all.phtml" % code)
    raw = urllib.request.urlopen(urllib.request.Request(u, headers=HDR), timeout=40)\
        .read().decode("gbk", "ignore")
    return raw.splitlines()


@lru_cache(maxsize=512)
def _sina_statement(code, kind):
    u = ("https://money.finance.sina.com.cn/corp/go.php/vDOWN_%s/"
         "displaytype/4/stockid/%s/ctrl/all.phtml" % (kind, code))
    raw = urllib.request.urlopen(urllib.request.Request(u, headers=HDR),
                                 timeout=40).read().decode("gbk", "ignore")
    return raw.splitlines()


def _pick(lines, keys):
    for k in keys:
        for l in lines:
            if l.startswith(k):
                return [x.strip() for x in l.split("\t")[1:]]
    return []


def _f(arr, i):
    try:
        v = arr[i]
        return float(v) if v not in ("", "--", None) else 0.0
    except (IndexError, ValueError):
        return 0.0


def _dates(lines):
    return [x.strip() for x in lines[0].split("\t")[1:]]


# ---------------- 资产负债表科目 ----------------
def net_debt(code):
    """有息负债 − 货币资金（亿元），最新报告期。
    返回 (净债务, 少数股东权益, 吸收存款)。

    FCFF 折现得到企业价值(EV)，必须扣净债务、再扣少数股东权益，
    剩下的才是归母股东。V6.1 漏了后者：中国神华少数股东权益 969 亿，
    不扣等于把子公司少数股东的钱算给母公司股东。
    「吸收存款及同业存放」是财务公司负债，对应资产已计入货币资金，
    必须加回债务，否则格力/美的这类公司会被算成巨额净现金。"""
    L = _sina_statement(code, "BalanceSheet")
    cash = _f(_pick(L, ["货币资金"]), 0)
    debt = sum(_f(_pick(L, [k]), 0) for k in
               ("短期借款", "一年内到期的非流动负债", "长期借款", "应付债券"))
    absorb = _f(_pick(L, ["吸收存款及同业存放", "同业及其他金融机构存放款项"]), 0)
    minority = _f(_pick(L, ["少数股东权益"]), 0)
    return (round((debt + absorb - cash) / 1e8, 1),
            round(minority / 1e8, 1), round(absorb / 1e8, 1))


def revenue_series(code, years=6):
    """近 N 个年报营业收入（亿元，倒序）。"""
    L = _sina_statement(code, "ProfitStatement")
    dates = _dates(L)
    rev = _pick(L, ["一、营业总收入", "营业收入"])
    out = []
    for i, d in enumerate(dates):
        if re.fullmatch(r"\d{8}", d) and d.endswith("1231"):
            v = _f(rev, i)
            if v > 0:
                out.append(v / 1e8)
            if len(out) >= years:
                break
    return out


def revenue_cagr(code, years=6):
    """近 N 个年报的营业收入复合增速。营收比 FCF 稳定，用来约束 g1。"""
    vals = revenue_series(code, years)
    if len(vals) < 2:
        return 0.0
    return (vals[0] / vals[-1]) ** (1.0 / (len(vals) - 1)) - 1


def latest_quarter_yoy(code):
    """最新一期季报的归母净利同比（%）。返回 (期间, 同比小数) 或 (None, None)。

    为什么需要：年报要等次年 4 月才更新，moat_value 用的最新年报可能已经过期
    6–9 个月。2026 年白酒、地产链的年报数字还在高位，季报已经腰斩——只用年报
    会把「正在崩」的公司算成便宜（泸州老窖 PE_TTM 22.5 而年报口径只有 11.9）。"""
    pl = _sina_statement(code, "ProfitStatement")
    dates = _dates(pl)
    arr = _pick(pl, ["归属于母公司所有者的净利润", "五、净利润", "净利润"])
    for i, d in enumerate(dates):
        if not re.fullmatch(r"\d{8}", d) or d.endswith("1231"):
            continue
        v = _f(arr, i)
        if v <= 0:
            continue
        prev = str(int(d[:4]) - 1) + d[4:]
        if prev in dates:
            pv = _f(arr, dates.index(prev))
            return d, (v / pv - 1) if pv > 0 else None
        return d, None
    return None, None


def _quarter_singles(code, limit=8):
    """把累计报表拆成单季，返回 [(报告期, 单季归母净利亿元), ...] 按时间倒序。

    单季 = 本期累计 − 上期累计（Q1 直接取；Q4 = 全年 − 前三季）。
    只取能算出单季的报告期（缺上期累计的跳过）。
    """
    pl = _sina_statement(code, "ProfitStatement")
    dates = _dates(pl)
    idx = {d: i for i, d in enumerate(dates)}
    arr = _pick(pl, ["归属于母公司所有者的净利润", "五、净利润", "净利润"])
    if not arr:
        return []

    def acc(d):
        i = idx.get(d)
        if i is None:
            return None
        v = _f(arr, i)
        return v / 1e8 if v is not None else None

    out = []
    for d in dates:
        if not re.fullmatch(r"\d{8}", d):
            continue
        y, md = d[:4], d[4:]
        cur = acc(d)
        if cur is None:
            continue
        if md == "0331":
            s = cur
        else:
            pm = {"0630": "0331", "0930": "0630", "1231": "0930"}.get(md)
            prev = acc(y + pm) if pm else None
            if prev is None:
                continue
            s = cur - prev
        out.append((d, s))
        if len(out) >= limit:
            break
    return out


def ttm_net_profit(code):
    """最近四个单季之和（TTM，亿元）。返回 (值, 截止期) 或 (None, None)。

    为什么 TTM 优于「比例法年化」：TTM 是**真实发生**的四个季度，零假设；
    比例法假设「今年 Q4 与去年 Q4 同比例」，遇到季节性/周期拐点就偏。
    实测海螺 TTM 45.5 亿 vs 比例法 35.3 亿（差 28.9%，比例法把去年 Q4
    的 18.1 亿当成常态放大成悲观值）；万华反向，TTM 190.3 vs 214.2（差 −11.2%）。
    """
    qs = _quarter_singles(code, 4)
    if len(qs) < 4:
        return None, None
    return sum(v for _, v in qs), qs[0][0]


def recent_quarters(code, n=3):
    """拆出最近 n 个**单季**归母净利及同比，看趋势而不只看累计。

    为什么必须拆：中国财报是累计口径，累计同比会把最新一季的失速藏起来。
    - 格力 2026 前三季累计 −19.5%，看着还行；拆开 Q3 单季 **−43.3%**，
      Q1 +3.0%、Q2 −15.4%、Q3 −43.3%，是逐季恶化。
    - 五粮液累计 **+50%**，拆开 Q3 单季 **−48.2%**，低基数反弹已经结束。
    只报累计，等于把「正在变差」说成「在恢复」。

    单季 = 本期累计 − 上一期累计（Q1 直接取；Q4 = 全年 − 前三季）。
    返回按时间正序的列表；数据不全返回 []。
    """
    singles = dict(_quarter_singles(code, max(n + 4, 8)))
    if not singles:
        return []

    def acc_of(d):
        """某报告期的累计归母净利（亿元），只用于算累计同比。"""
        pl = _sina_statement(code, "ProfitStatement")
        dates = _dates(pl)
        arr = _pick(pl, ["归属于母公司所有者的净利润", "五、净利润", "净利润"])
        if d not in dates:
            return None
        v = _f(arr, dates.index(d))
        return v / 1e8 if v is not None else None

    qs = []
    for d, s in sorted(singles.items(), reverse=True):
        if len(qs) >= n:
            break
        py = str(int(d[:4]) - 1) + d[4:]
        ps = singles.get(py)
        yoy = (s / ps - 1) if (ps is not None and ps > 0) else None
        a_now, a_prev = acc_of(d), acc_of(py)
        acc_yoy = (a_now / a_prev - 1) if (a_now and a_prev and a_prev > 0) else None
        qs.append({
            "quarter": "%sQ%d" % (d[:4], {"0331": 1, "0630": 2, "0930": 3, "1231": 4}[d[4:]]),
            "single_yi": round(s, 2),
            "prev_single_yi": round(ps, 2) if ps is not None else None,
            "yoy": yoy, "acc_yoy": acc_yoy,
        })

    return list(reversed(qs))       # 时间正序：旧 → 新


def quarter_trend(code, n=3):
    """把最近 n 个单季同比压成一个趋势标签 + 一句可读说明。

    只描述事实，不替人判断「周期还是衰退」：
      单季急跌  最新单季同比 < −30%，且比累计同比还差 10 个点以上
      连续下滑  三个单季同比全为负
      加速      最新单季同比 > +20% 且高于上一季
      连续增长  三个单季同比全为正
      波动      其余
    """
    qs = recent_quarters(code, n)
    if len(qs) < 2:
        return {"label": "数据不足", "detail": "", "qs": qs,
                "last_yoy": None, "last_drop": False, "decel": False}

    yoys = [q["yoy"] for q in qs if q["yoy"] is not None]
    if not yoys:
        return {"label": "无同比", "detail": "", "qs": qs,
                "last_yoy": None, "last_drop": False, "decel": False}

    last = qs[-1]["yoy"]
    last_acc = qs[-1]["acc_yoy"]
    detail = " · ".join(
        "%s %+.0f%%" % (q["quarter"], q["yoy"] * 100) if q["yoy"] is not None
        else "%s n/a" % q["quarter"] for q in qs)

    if last is None:
        label, drop = "无同比", False
    else:
        gap = (last_acc - last) if last_acc is not None else 0.0
        # 单季跌破 −30%，或跌破 −25% 且比累计差 15 个点以上（累计在掩盖失速）
        drop = last < -0.30 or (last < -0.25 and gap >= 0.15)
        if last < -0.30 and gap >= 0.10:
            label = "单季急跌"
        elif all(y < 0 for y in yoys):
            label = "连续下滑"
        elif last > 0.20 and len(yoys) >= 2 and last > yoys[-2]:
            label = "单季加速"
        elif all(y > 0 for y in yoys):
            label = "连续增长"
        else:
            label = "波动"

    return {"label": label, "detail": detail, "qs": qs,
            "last_yoy": last, "last_drop": drop,
            # 减速：最新单季同比比上一季低 30 个点以上。还没跌到「急跌」阈值，
            # 但动能已经掉头（吉比特 +83%→+59%→−13%、涛涛 +105%→+42%→+2%）。
            # 不降级，只标注——这类公司常常是「还没坏，但已经在坏的路上」。
            "decel": bool(len(yoys) >= 2 and (yoys[-2] - yoys[-1]) > 0.30)}


def quarter_annualize(code):
    """用最新季报把「当年」归母净利年化，替代滞后的年报基数。

    为什么必须做：年报次年 4 月才披露，12 月定价时最新年报已滞后 9 个月。
    格力 2025 年报净利 290 亿，2026 三季报年化只有 233 亿——用年报算，
    折价从 49.6% 虚增到 54.5%；福耀反向差 8 个点（17.8%→9.3%）。

    年化方法（优先保留季节性）：
      比例法  est = 当年累计 × (去年全年 / 去年同期累计)
              去年 Q4 盈利、四季分布稳定的公司用这个，最贴近真实
      加Q4法  est = 当年累计 + 去年 Q4
              去年 Q4 亏损（大秦 2025Q4 = −3.2 亿）或比例异常时用，
              避免把负值当比例外推
      季均摊  est = 当年累计 × 12 / 月数
              上面两种算出与季均摊偏离 >50%（季节结构断了）时兜底

    返回 None（无需年化：年报已覆盖该年 / 数据不足）或 dict。
    """
    pl = _sina_statement(code, "ProfitStatement")
    dates = _dates(pl)
    idx = {d: i for i, d in enumerate(dates)}
    arr = _pick(pl, ["归属于母公司所有者的净利润", "五、净利润", "净利润"])

    # 最新一期非年报（dates 倒序，第一个即是）
    cur = None
    for d in dates:
        if re.fullmatch(r"\d{8}", d) and not d.endswith("1231"):
            cur = d
            break
    if not cur:
        return None

    y = cur[:4]
    if (y + "1231") in idx:          # 该年年报已出，季报不再领先，无需年化
        return None

    f_key = str(int(y) - 1) + "1231"
    q_key = str(int(y) - 1) + cur[4:]
    if f_key not in idx or q_key not in idx:
        return None

    q_now = _f(arr, idx[cur]) / 1e8
    q_prev = _f(arr, idx[q_key]) / 1e8
    f_prev = _f(arr, idx[f_key]) / 1e8
    if q_now <= 0 or q_prev <= 0 or f_prev <= 0:
        return None

    q4_prev = f_prev - q_prev
    ratio = f_prev / q_prev
    est, method = q_now * ratio, "比例法"
    if q4_prev <= 0 or not (0.85 <= ratio <= 1.60):
        est, method = q_now + max(0.0, q4_prev), "加Q4法"

    months = int(cur[4:6])
    flat = q_now * 12.0 / months
    if est > 0 and abs(est / flat - 1) > 0.50:
        est, method = flat, "季均摊（季节异常）"

    # 上年年报同比：用来识别「崩盘年」，这类年份的年化基数不可靠
    f2_key = str(int(y) - 2) + "1231"
    yoy_annual = None
    if f2_key in idx:
        f_prev2 = _f(arr, idx[f2_key]) / 1e8
        if f_prev2 > 0:
            yoy_annual = f_prev / f_prev2 - 1

    return {"span": cur, "est_yi": round(est, 1), "q_now_yi": round(q_now, 1),
            "q_prev_yi": round(q_prev, 1), "f_prev_yi": round(f_prev, 1),
            "q4_prev_yi": round(q4_prev, 1), "method": method,
            "months": months, "yoy_annual": yoy_annual}


# ---------------- 所有者收益 ----------------
def owner_earnings(code, years=6):
    """所有者收益 = 净利 + max(0, D&A中位 − 维护性capex中位)，维护性capex = min(capex中位, D&A中位)

    为什么这样定：
      1) 巴菲特 1986 信的定义是「净利 + 折旧摊销 − 维持竞争地位所需的资本开支」。
         扩张性 capex 不在扣减范围——它的回报体现在增长率 g 里。V6.1 用全部 capex 中位
         数扣减，等于既给增长又扣投资，双重惩罚（万华 owner 75 亿 / 净利 125 亿）。
      2) capex < D&A 说明折旧虚高（大坝、路产按年限折完但实际寿命更长），
         此时 owner 应高于净利，差额就是「账面折旧超过真实重置需求」的部分。
      3) 用中位数而非当年值，抗单年扩建与单年停摆。
    返回 [(年, 净利亿, D&A亿, 维护性capex亿, owner亿)]，年报口径，最新在前。"""
    cf = _sina_cashflow(code)
    pl = _sina_statement(code, "ProfitStatement")
    cdates = _dates(cf)
    pidx = {d: i for i, d in enumerate(_dates(pl))}
    dep = _pick(cf, ["固定资产折旧、油气资产折耗、生产性物资折旧",
                     "固定资产折旧、油气资产折耗、生产性生物资产折旧", "固定资产折旧"])
    amort = _pick(cf, ["无形资产摊销"])
    ltp = _pick(cf, ["长期待摊费用摊销"])
    capex = _pick(cf, ["购建固定资产、无形资产和其他长期资产所支付的现金"])
    np_ = _pick(pl, ["归属于母公司所有者的净利润", "五、净利润", "净利润"])

    raw = []
    for i, d in enumerate(cdates):
        if not re.fullmatch(r"\d{8}", d) or not d.endswith("1231"):
            continue
        j = pidx.get(d)
        if j is None:
            continue
        n = _f(np_, j)
        if n <= 0:                        # 亏损年不进基数（会污染中位数）
            continue
        da = (_f(dep, i) + _f(amort, i) + _f(ltp, i)) / 1e8
        raw.append((d[:4], n / 1e8, da, _f(capex, i) / 1e8))
        if len(raw) >= years:
            break

    if not raw:
        return []
    win = raw[:5]
    da_med = statistics.median([r[2] for r in win])
    cap_med = statistics.median([r[3] for r in win])
    maint = min(cap_med, da_med)          # 维护性 capex 不超过折旧摊销
    out = []
    for y, n, da, _cx in raw:
        owner = n + max(0.0, da_med - maint)
        out.append((y, n, da, maint, owner))
    return out


# ---------------- 行情 ----------------
def realtime(codes):
    def sym(c):
        return ("sh" if c.startswith("6") else "sz") + c
    q = ",".join(sym(c) for c in codes)
    raw = urllib.request.urlopen(
        urllib.request.Request("https://qt.gtimg.cn/q=" + q, headers=HDR),
        timeout=20).read().decode("gbk", "ignore")
    out = {}
    for line in raw.strip().split(";"):
        if "=" not in line:
            continue
        f = line.split("~")
        if len(f) < 46:
            continue
        try:
            price = float(f[3])
            mktcap = float(f[45])          # 亿元
            out[f[2]] = {"name": f[1], "price": price, "mktcap_yi": mktcap,
                         "shares_yi": mktcap / price if price else 0,
                         "pe": f[39]}
        except (ValueError, IndexError, ZeroDivisionError):
            continue
    return out


# ---------------- DCF ----------------
def dcf(base, g1, r, g_term, years_hi=5, years_total=10):
    """两阶段 FCFF 折现（简化，单位与 base 一致）。返回企业价值。"""
    pv = 0.0
    fcf = base
    for t in range(1, years_total + 1):
        if t <= years_hi:
            g = g1
        else:
            # 第 6–10 年线性衰减到永续
            step = (years_total - t) / float(years_total - years_hi)
            g = g_term + (g1 - g_term) * step
        fcf *= (1 + g)
        pv += fcf / (1 + r) ** t
    tv = fcf * (1 + g_term) / (r - g_term)
    pv += tv / (1 + r) ** years_total
    return pv


def cagr(vals):
    vals = [v for v in vals if v is not None]
    if len(vals) < 2:
        return 0.0
    first, last = vals[-1], vals[0]     # 列表按时间倒序
    if first <= 0 or last <= 0:
        return 0.0
    return (last / first) ** (1.0 / (len(vals) - 1)) - 1


FINANCIAL_HINT = ("银行", "保险", "证券", "信托", "租赁", "券商")
# 特许经营权有到期日，永续增长假设不成立 —— 宁沪高速用通用 DCF 会算出 2 元
CONCESSION_HINT = ("高速", "公路", "机场", "港口")
# 资源型：可采年限有限，永续增长假设不成立。中国海油折价 53%、紫金折价 3%，
# 都是「把油价/金价按 2.5% 永续」算出来的假精确。不当 SKIP（数据仍有参考价值），
# 但绝不给「击球区」这种行动信号。
RESOURCE_HINT = ("煤", "石油", "海油", "矿业", "黄金", "有色", "稀土")


def value_one(code, rt, rf, erp_list=(4.0, 5.0, 6.0)):
    q = rt.get(code)
    if not q:
        return {"code": code, "status": "SKIP", "why": "无行情"}
    name = q["name"]
    if any(k in name for k in FINANCIAL_HINT):
        return {"code": code, "name": name, "status": "SKIP", "why": "金融股，FCF 折现不适用"}
    if any(k in name for k in CONCESSION_HINT):
        return {"code": code, "name": name, "status": "SKIP",
                "why": "特许经营权有到期日，永续 DCF 不适用（改按剩余年限现金流/股息率判断）"}

    flows = owner_earnings(code)
    if len(flows) < 3:
        return {"code": code, "name": name, "status": "SKIP", "why": "所有者收益数据不足"}

    owners = [f[4] for f in flows]
    mid5 = statistics.median(owners[:5])
    latest = owners[0]
    base = (mid5 + latest) / 2.0          # 双向：既不迷信最新年，也不无视它
    div = abs(latest / mid5 - 1) if mid5 else 0.0

    # ★ 季报叠加：年报滞后 9 个月，用「最近四个单季之和（TTM）」替换最新年。
    # 优先 TTM（真实发生、零假设），TTM 不足时退回比例法年化。
    ann = quarter_annualize(code)
    ttm, ttm_span = ttm_net_profit(code)
    base_mode, latest_eff = "年报%s" % flows[0][0], latest
    adj = latest - flows[0][1]            # owner − 净利（D&A 调整项，年度固定值）
    if ttm and ttm > 0:
        cand = ttm + adj
        if cand > 0:
            latest_eff, base_mode = cand, "TTM至%s" % ttm_span[:6]
    elif ann and ann["est_yi"] > 0:
        cand = ann["est_yi"] + adj
        if cand > 0:
            latest_eff, base_mode = cand, "比例年化%s" % ann["span"][:6]
    if latest_eff > 0 and not base_mode.startswith("年报"):
        base = (mid5 + latest_eff) / 2.0
        div = abs(latest_eff / mid5 - 1) if mid5 else 0.0

    if base <= 0:
        return {"code": code, "name": name, "status": "SKIP", "why": "所有者收益非正"}

    # g1 = min(营收CAGR, 净利CAGR)，上限 6%（2001 原话：任何 15% 都不可持续）
    g_rev = revenue_cagr(code)
    g_np = cagr([f[1] for f in flows[:5]])
    g1 = max(0.0, min(G1_CAP, min(g_rev, g_np)))

    shares = q["shares_yi"]
    if not shares:
        return {"code": code, "name": name, "status": "SKIP", "why": "股数无法推算"}

    nd, minority, absorb = net_debt(code)

    rf_used = max(rf, RF_FLOOR)
    vals, ev = {}, 0.0
    for erp in erp_list:
        r = rf_used / 100.0 + erp / 100.0
        ev = dcf(base, g1, r, G_TERM)
        eq = ev - nd - minority            # 扣净债务，再扣少数股东
        vals["%.0f%%" % erp] = round(eq / shares, 2) if eq > 0 else None

    ok_vals = [v for v in vals.values() if v]
    if not ok_vals:
        return {"code": code, "name": name, "status": "SKIP",
                "why": "净债务+少数股东吞噬权益（EV %.0f 亿 < 净债 %.0f + 少数 %.0f）"
                       % (ev, nd, minority), "net_debt": nd}

    mid = vals.get("5%") or ok_vals[len(ok_vals) // 2]
    lo, hi = min(ok_vals), max(ok_vals)
    price = q["price"]
    mos = round((mid - price) / mid * 100, 1) if mid else None

    qtr, qyoy = latest_quarter_yoy(code)
    stale = qyoy is not None and qyoy < -0.25
    # 上年崩盘年（净利腰斩 40%+）：年化基准建立在异常低（或异常高）的基数上，
    # 五粮液 2025 净利 −71.9%，2026 年化 134 亿看似恢复，但只有 2024 年 318 亿的 42%。
    # 这种情况模型不给行动信号，交给人判断是「一次性出清」还是「中枢下移」。
    crash = bool(ann and ann.get("yoy_annual") is not None and ann["yoy_annual"] < -0.40)

    # ★ 最近三季单季拆解：累计同比会把最新一季的失速藏起来
    # （格力累计 −19.5%，Q3 单季 −43.3%；五粮液累计 +50%，Q3 单季 −48.3%）。
    qt = quarter_trend(code, 3)
    shock = bool(qt.get("last_drop"))

    def degrade_why():
        """降级理由，只作用于「便宜」的两档。按严重程度取最高优先级一条。"""
        if crash:
            return "上年 %+.0f%%，年化基准不可靠" % (ann["yoy_annual"] * 100)
        if stale:
            return "累计季报 -%.0f%%，基数过期" % (-qyoy * 100)
        if shock:
            q_last = qt["qs"][-1]
            return "单季 %s %+.0f%%，累计在掩盖失速" % (q_last["quarter"], qt["last_yoy"] * 100)
        return None

    why = degrade_why()
    if mos is None:
        zone = "无法判定"
    elif mos >= 30:
        # 只有「便宜」的结论才需要降级：折价是拿异常/过期基数算出来的，不给行动信号。
        zone = ("待确认（%s）" % why) if why else "击球区（折价≥30%）"
    elif mos >= 15:
        zone = ("待确认（%s）" % why) if why else "接近（折价15-30%）"
    elif mos >= 0:
        zone = "合理偏上"
    else:
        zone = "高估"

    # 诚实报警：模型不替人判断是周期底还是永久衰退，只把分歧摆出来
    cautions = []
    if div > 0.40:
        cautions.append("基数分歧 %.0f%%（最新 %.1f 亿 vs 5年中位 %.1f 亿），"
                        "须人工判定是周期波动、趋势变化还是一次性损益"
                        % (div * 100, latest_eff, mid5))
    if base_mode.startswith("TTM"):
        cautions.append("基准=%s（最近四季合计 %.1f 亿，零假设；比例法年化 %.1f 亿、去年Q4 %.1f 亿作对照）"
                        % (base_mode, latest_eff - adj,
                           ann["est_yi"] if ann else 0,
                           ann["q4_prev_yi"] if ann else 0))
    elif ann:
        cautions.append("基准=%s（%s：%d 月累计 %.1f 亿 → 年化 %.1f 亿，去年Q4 %.1f 亿）"
                        % (base_mode, ann["method"], ann["months"],
                           ann["q_now_yi"], ann["est_yi"], ann["q4_prev_yi"]))
    if qt.get("detail"):
        cautions.append("单季走势 %s（%s%s）" % (
            qt["detail"], qt["label"],
            "，动能在减速" if qt.get("decel") else ""))
    if stale:
        cautions.append("最新季报 %s 累计同比 %.0f%%，年化后仍可能高估，结论打折看"
                        % (qtr, qyoy * 100))
    caution = "；".join(cautions)

    if any(k in name for k in RESOURCE_HINT) and zone.startswith(("击球区", "接近")):
        zone = "资源型·仅参考（永续假设不成立）"

    return {"code": code, "name": name, "status": "OK", "price": price,
            "shares_yi": round(shares, 2), "base_owner_yi": round(base, 1),
            "base_mode": base_mode, "latest_eff_yi": round(latest_eff, 1),
            "ann_method": ann["method"] if ann else None,
            "ann_span": ann["span"] if ann else None,
            "ann_est_yi": ann["est_yi"] if ann else None,
            "ttm_yi": round(ttm, 1) if ttm else None,
            "ttm_span": ttm_span,
            "ann_yoy": round(ann["yoy_annual"] * 100, 1) if (ann and ann.get("yoy_annual") is not None) else None,
            "mid5_owner_yi": round(mid5, 1), "latest_owner_yi": round(latest, 1),
            "divergence": round(div * 100, 1), "caution": caution,
            "net_debt": nd, "minority": minority, "absorb_deposit": absorb,
            "q_span": qtr, "q_yoy": round(qyoy * 100, 1) if qyoy is not None else None,
            "q_trend": qt.get("label"), "q_detail": qt.get("detail"),
            "q_decel": bool(qt.get("decel")),
            "q_last": round(qt["last_yoy"] * 100, 1) if qt.get("last_yoy") is not None else None,
            "q_series": [{"q": x["quarter"], "single_yi": x["single_yi"],
                          "yoy": round(x["yoy"] * 100, 1) if x["yoy"] is not None else None,
                          "acc_yoy": round(x["acc_yoy"] * 100, 1) if x["acc_yoy"] is not None else None}
                         for x in qt.get("qs", [])],
            "g1": round(g1 * 100, 1), "g_rev": round(g_rev * 100, 1),
            "g_np": round(g_np * 100, 1), "rf_used": rf_used,
            "val_erp4": vals.get("4%"), "val_mid": mid, "val_erp6": vals.get("6%"),
            "lo": lo, "hi": hi, "mos": mos, "zone": zone,
            "pe": q.get("pe"), "owner5": [round(x, 1) for x in owners]}


def main():
    ap = argparse.ArgumentParser(description="长期国债折现定价（替代 PE 倍数）")
    ap.add_argument("codes", nargs="*")
    ap.add_argument("--file", help="每行一个代码，或 代码,名称")
    ap.add_argument("--json", help="结果写入 json")
    args = ap.parse_args()

    codes = list(args.codes)
    if args.file:
        for line in open(args.file, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#"):
                codes.append(line.split(",")[0].strip())
    codes = [c for c in dict.fromkeys(codes) if re.fullmatch(r"\d{6}", c)]
    if not codes:
        print("没有有效代码"); sys.exit(1)

    rf_info = risk_free_rate()
    rf = rf_info["rate"]
    rf_used = max(rf, RF_FLOOR)
    note = "" if rf >= RF_FLOOR else "  → 按 %.1f%% 正常化（2010–2025 中枢）" % RF_FLOOR
    print("无风险利率：%.2f%%（%s，来源 %s）%s%s" % (
        rf, rf_info["period"], rf_info["source"],
        "  ⚠ 缓存" if rf_info.get("stale") else "", note))
    print("折现率 = max(Rf, 3.0%%) + ERP，ERP 取 4%%/5%%/6%% → r = %.1f%%/%.1f%%/%.1f%%；"
          "永续增长 2.5%%\n" % (rf_used + 4, rf_used + 5, rf_used + 6))

    rt = realtime(codes)
    rows = []
    for c in codes:
        try:
            rows.append(value_one(c, rt, rf))
        except Exception as e:
            rows.append({"code": c, "status": "ERR", "why": str(e)[:80]})
        time.sleep(0.25)

    hdr = "%-8s %-8s %8s %8s %8s %8s %7s  %s"
    print(hdr % ("代码", "名称", "现价", "内在低", "内在中", "内在高", "折价%", "判定"))
    print("-" * 104)
    for r in rows:
        if r["status"] != "OK":
            print("%-8s %-10s %s" % (r["code"], r.get("name", ""), r.get("why", r["status"])))
            continue
        print(hdr % (r["code"], r["name"], "%.2f" % r["price"],
                     "%.1f" % r["lo"], "%.1f" % r["val_mid"], "%.1f" % r["hi"],
                     "%+.1f" % r["mos"], r["zone"]))

    print("\n口径明细（PE 仅交叉验证，不作内在价值）：")
    for r in rows:
        if r["status"] == "OK":
            print("  %s %s  PE=%s  owner近5年=%s亿  base=%.1f亿 [%s]"
                  " (中位%.1f/年报最新%.1f/本次采用%.1f)  净债=%.1f 少数=%.1f"
                  "  g1=%.1f%%(营收%.1f%%/净利%.1f%%)" % (
                      r["code"], r["name"], r["pe"], r["owner5"], r["base_owner_yi"],
                      r.get("base_mode", "年报"), r["mid5_owner_yi"],
                      r["latest_owner_yi"], r.get("latest_eff_yi", r["latest_owner_yi"]),
                      r["net_debt"], r["minority"], r["g1"], r["g_rev"], r["g_np"]))
            if r.get("caution"):
                print("     ⚠ %s" % r["caution"])
            if r.get("q_series"):
                seq = " · ".join(
                    "%s %+.0f%%(%+.1f亿)" % (x["q"], x["yoy"], x["single_yi"])
                    if x["yoy"] is not None else "%s n/a(%+.1f亿)" % (x["q"], x["single_yi"])
                    for x in r["q_series"])
                print("     ↳ 单季 %s" % seq)

    if args.json:
        json.dump({"rf": rf_info, "rf_used": rf_used, "rows": rows},
                  open(args.json, "w"), ensure_ascii=False, indent=1)
        print("\n已写入 %s" % args.json)


if __name__ == "__main__":
    main()
