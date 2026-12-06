#!/usr/bin/env python3
"""
A 股巴菲特初筛 · 第二层：对初筛名单跑完整闸门 + 位置判断

输出分三组：
  可以看（类A/类B + 站上 MA60 + 现金转换达标）
  观察（类A/类B 但位置在 MA60 下方，等企稳）
  放弃（类C 或命中否决项）

用法：python3 screen_deep.py [N=50]
"""

import json, sys, os, math, time
from concurrent.futures import ThreadPoolExecutor
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.buffett_core import gate
from scripts.eastmoney_fundamentals import normalize_code


def klines(sym, n=250):
    """250 日日线。优先前复权；被腾讯 WAF 拦（回 HTML / 501）就退回不复权端点。

    两个坑：requests 默认 UA 会被 waf.tencent.com 直接 501；
    web.ifzq.gtimg.cn 反复调用后会被封，ifzq.gtimg.cn/appstock/app/kline/kline 仍可用。
    不复权在除权日有缺口，MA 偏差 1~3%，只作位置参考，不参与闸门判定。
    """
    urls = [
        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{n},qfq",
        f"https://ifzq.gtimg.cn/appstock/app/kline/kline?param={sym},day,,,{n}",
    ]
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
           "Referer": "https://gu.qq.com/"}
    for u in urls:
        for _ in range(2):
            try:
                r = requests.get(u, timeout=12, headers=hdr)
                if r.status_code != 200 or not r.text.lstrip().startswith("{"):
                    break                      # WAF 页面，换下一个端点
                d = r.json()["data"][sym]
                k = d.get("qfqday") or d.get("day")
                if k:
                    return [(x[0], float(x[1]), float(x[2]), float(x[3]), float(x[4])) for x in k]
            except Exception:
                time.sleep(0.6)
    return []


def position(code, mkt="", price=None):
    # 别自己猜前缀：北交所 4/8 开头会被错拼成 sz，导致 K 线永远取不到
    sym = code if code.startswith(("sh", "sz", "bj")) else normalize_code(code)[2]
    ks = klines(sym)
    if len(ks) < 60:
        return {}
    c = [x[2] for x in ks]
    last = c[-1]
    ma20, ma60, ma120 = sum(c[-20:]) / 20, sum(c[-60:]) / 60, sum(c[-120:]) / 120
    hi = max(x[3] for x in ks)
    lo = min(x[4] for x in ks)
    return {
        "close": last,
        "ma20": round(ma20, 2), "ma60": round(ma60, 2), "ma120": round(ma120, 2),
        "vs_ma60": round((last / ma60 - 1) * 100, 1),
        "from_high": round((last / hi - 1) * 100, 1),
        "from_low": round((last / lo - 1) * 100, 1),
        "r20": round((c[-1] / c[-21] - 1) * 100, 1),
        "r60": round((c[-1] / c[-61] - 1) * 100, 1),
        "above_ma60": last > ma60,
        "above_ma20": last > ma20,
    }


def one(r):
    try:
        g = gate(r["code"], industry="", name=r["name"])
    except Exception as e:
        return {**r, "gate_error": str(e)}
    pos = position(r["code"])
    return {**r, "gate": g, "pos": pos}


def main(n=50):
    rows = json.load(open("screen_out.json", encoding="utf-8"))[:n]
    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, res in enumerate(ex.map(one, rows)):
            out.append(res)
            print(f"  [{i+1}/{len(rows)}] {res['name']} {res['code']}", flush=True)

    good, watch, drop = [], [], []
    for r in out:
        g = r.get("gate") or {}
        pos = r.get("pos") or {}
        cls = g.get("class")
        m = g.get("metrics") or {}
        inc = m.get("income_median")
        verdict = g.get("verdict")
        item = {
            "code": r["code"], "name": r["name"], "class": cls, "verdict": verdict,
            "pe": r["pe"], "pb": r["pb"], "cap": r["mkt_cap"],
            "roe_ann": r["roe_ann"], "gm": r["gross_margin"], "yoy": r["profit_yoy"],
            "roic": m.get("roic_median"), "cash_conv": inc,
            "capex_intensity": m.get("capex_intensity_median"),
            "inc_ret": m.get("incremental_return"),
            "veto": [v["type"] for v in g.get("veto", [])],
            **{k: pos.get(k) for k in ("close", "ma60", "vs_ma60", "from_high", "r20", "r60", "above_ma60")},
        }
        if verdict in ("否决", "数据不足→放弃") or cls == "C":
            drop.append(item)
        elif pos.get("above_ma60"):
            good.append(item)
        else:
            watch.append(item)

    for lst in (good, watch, drop):
        lst.sort(key=lambda x: (x["class"] != "A", -(x["inc_ret"] or 0), x["pe"]))

    def show(title, lst, limit=20):
        print(f"\n===== {title}（{len(lst)} 只）=====")
        if not lst:
            return
        hdr = f"{'代码':<8}{'名称':<9}{'类':<3}{'PE':>6}{'PB':>6}{'市值亿':>8}{'ROE年化':>8}{'现金转换':>9}{'增量回报':>9}{'vs MA60':>9}{'距年高':>8}"
        print(hdr)
        def f1(v, w=6, d=1):
            return f"{'—':>{w}}" if v is None else f"{v:>{w}.{d}f}"
        def pct(v, w=9):
            if v is None:
                return f"{'—':>{w}}"
            return f"{('∞' if abs(v) >= 50 else f'{v*100:.0f}%'):>{w}}"
        for x in lst[:limit]:
            print(f"{x['code']:<8}{x['name']:<9}{x['class'] or '?':<3}{f1(x['pe'],6)}{f1(x['pb'],6,2)}"
                  f"{f1(x['cap'],8,0)}{f1(x['roe_ann'],8)}{pct(x['cash_conv'])}{pct(x['inc_ret'])}"
                  f"{f1(x.get('vs_ma60'),9)}{f1(x.get('from_high'),8)}")

    show("可看（类A/B + 站上MA60）", good)
    show("观察（类A/B 但在MA60下方）", watch)
    show("放弃（类C/否决/数据不足）", drop, 10)

    json.dump({"good": good, "watch": watch, "drop": drop},
              open("screen_deep_out.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 50)
