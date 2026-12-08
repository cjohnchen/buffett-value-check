# -*- coding: utf-8 -*-
"""
moat_reverse.py — 机制反查通道（V6.1 第一入口）

干什么：
    1) 读 references/moat-watchlist.md（机制出发的候选集），拉实时价，算折价，
       输出"谁进了击球区"。
    2) 可选 --scan-file：读 pick_leaders.py 的输出，列出「扫描池里有、清单里没有」的票，
       提示人工复核——这是补漏，防止纯财务扫描漏掉机制型生意。
    3) 可选 --extra：临时加代码核价，不写回清单（用于研究新标的）。

为什么这样设计：
    旧流程 pick_leaders.py 先扫 ROE>18 再补机制，发现层是财务，与 V5.7「机制优先」相反。
    本脚本让"机制清单"成为发现层，全市场扫描降为补漏。两条并集，才不漏。

用法：
    python3 moat_reverse.py
    python3 moat_reverse.py --scan-file /path/leaders_final.json
    python3 moat_reverse.py --extra 600036,000651
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from moat_value import realtime  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
WATCH = os.path.normpath(os.path.join(HERE, "..", "references", "moat-watchlist.md"))
LINE_RE = re.compile(r"^\|\s*(\d{6})\s*\|")


def parse_watchlist(path=WATCH):
    """解析 markdown 表格行，返回 [dict]。列：代码|名称|机制|证伪点|动态|合理价|状态"""
    rows = []
    for line in open(path, encoding="utf-8"):
        if not LINE_RE.match(line):
            continue
        parts = [p.strip() for p in line.strip().strip("|").split("|")]
        if len(parts) < 7:
            continue
        code, name, mech, refute, dyn, prange, status = parts[:7]
        m = re.findall(r"[\d.]+", prange)
        if len(m) < 3:
            rows.append({"code": code, "name": name, "mech": mech, "refute": refute,
                         "dyn": dyn, "lo": None, "mid": None, "hi": None, "status": status})
            continue
        lo, mid, hi = (float(m[0]), float(m[1]), float(m[2]))
        rows.append({"code": code, "name": name, "mech": mech, "refute": refute,
                     "dyn": dyn, "lo": lo, "mid": mid, "hi": hi, "status": status})
    return rows


def judge(price, mid):
    if not mid or not price:
        return None, "无法判定"
    mos = (mid - price) / mid * 100
    if mos >= 30:
        return mos, "击球区"
    if mos >= 15:
        return mos, "接近"
    if mos >= 0:
        return mos, "合理偏上"
    return mos, "高估"


def action_of(zone, dyn, status):
    """价格便宜不等于能买。V5.9：变窄/停滞即使便宜也不进核心仓。

    V6.2：清单里标了「仅参考 / 待确认 / 不适用」的，价格再便宜也不许给行动信号——
    资源型的永续假设不成立、季报崩的基数已过期、创新药的 DCF 失效，这三种
    「折价」都是算法产物，不是安全边际。"""
    if "排除" in status:
        return "不买（已排除）"
    if any(k in status for k in ("仅参考", "待确认", "不适用")):
        return "不给行动信号（口径失效，见状态）"
    if zone not in ("击球区", "接近"):
        return "不动作"
    if "观察" in status:
        return "只观察（机制未过关）"
    if dyn == "变宽":
        return "可研究"
    if dyn == "停滞":
        return "研究但须答增长从哪来"
    if dyn == "变窄":
        return "研究但须答为何没被侵蚀"
    return "研究"


def main():
    ap = argparse.ArgumentParser(description="机制反查：清单核价 + 与扫描池并集补漏")
    ap.add_argument("--watch", default=WATCH)
    ap.add_argument("--scan-file", help="pick_leaders.py 输出的 json（leaders_final.json）")
    ap.add_argument("--extra", help="临时加代码，逗号分隔，不写回清单")
    ap.add_argument("--min-mos", type=float, default=30.0, help="击球区阈值（默认 30%%）")
    args = ap.parse_args()

    rows = parse_watchlist(args.watch)
    codes = [r["code"] for r in rows]
    if args.extra:
        extra = [c.strip() for c in args.extra.split(",") if re.fullmatch(r"\d{6}", c.strip())]
        for c in extra:
            if c not in codes:
                codes.append(c)
                rows.append({"code": c, "name": "", "mech": "（临时）", "refute": "（临时）",
                             "dyn": "-", "lo": None, "mid": None, "hi": None, "status": "临时"})
    if not codes:
        print("清单为空"); sys.exit(1)

    rt = realtime(codes)
    for r in rows:
        q = rt.get(r["code"], {})
        r["price"] = q.get("price")
        r["pe"] = q.get("pe")
        if not r["name"]:
            r["name"] = q.get("name", "")
        r["mos"], r["zone"] = judge(r["price"], r["mid"])
        r["action"] = action_of(r["zone"], r["dyn"], r["status"])
        # 判定列必须与状态列一致：清单已标「待确认 / 仅参考」的，
        # 不许在判定列继续显示「击球区」——两列矛盾会让人只看前者。
        r["zone_disp"] = r["zone"]
        if "待确认" in r["status"]:
            r["zone_disp"] = "待确认"
        elif "仅参考" in r["status"] or "不适用" in r["status"]:
            r["zone_disp"] = "仅参考"

    print("机制清单核价（%d 只，清单：%s）" % (len(rows), os.path.basename(args.watch)))
    print("=" * 118)
    print("%-8s %-8s %7s %7s %8s %-6s %-6s %-22s %s" %
          ("代码", "名称", "现价", "合理中", "折价%", "判定", "动态", "行动", "状态"))
    print("-" * 118)

    order = {"击球区": 0, "接近": 1, "待确认": 2, "仅参考": 3, "合理偏上": 4, "高估": 5, "无法判定": 6}
    for r in sorted(rows, key=lambda x: (order.get(x["zone_disp"], 9), -(x["mos"] or -999))):
        if r["mos"] is None:
            print("%-8s %-8s %s" % (r["code"], r["name"], "无合理价（见清单说明）"))
            continue
        print("%-8s %-8s %7.2f %7.1f %+8.1f %-6s %-6s %-22s %s" % (
            r["code"], r["name"], r["price"], r["mid"], r["mos"],
            r["zone_disp"], r["dyn"], r["action"], r["status"]))

    # 口径失效的（资源型/待确认/不适用）不进「击球区」统计——它们的折价是算法产物
    hits = [r for r in rows if r["zone"] == "击球区" and not r["action"].startswith("不给")]
    if hits:
        print("\n【价格进入击球区】%d 只：" % len(hits))
        for r in hits:
            print("  - %s %s（折价 %.1f%%，动态：%s）→ 行动：%s" % (
                r["code"], r["name"], r["mos"], r["dyn"], r["action"]))
            print("    机制：%s" % r["mech"])
            print("    先回答证伪点：%s" % r["refute"])
        print("\n  → 价格触发只是「值得开始研究」，还需过 机制关 → 六判据 → 落地四问。")

    # 反向补漏：扫描池里有、清单里没有
    if args.scan_file and os.path.exists(args.scan_file):
        scan = json.load(open(args.scan_file, encoding="utf-8"))
        scan_rows = scan.get("stable") or scan.get("rows") or scan if isinstance(scan, list) else scan.get("rows", [])
        if isinstance(scan, dict):
            scan_rows = scan.get("stable") or scan.get("rows") or []
        known = {r["code"] for r in rows}
        extra = [x for x in scan_rows if x.get("code") not in known]
        print("\n【扫描池有、清单没有】%d 只 —— 逐只问：是漏了机制型标的，还是扫描误收？" % len(extra))
        for x in extra[:60]:
            print("  %s %s  ROE=%s 毛利=%s" % (
                x.get("code"), x.get("name"), x.get("roe", "-"), x.get("gm", "-")))
        if len(extra) > 60:
            print("  …（共 %d 只，只列前 60）" % len(extra))


if __name__ == "__main__":
    main()
