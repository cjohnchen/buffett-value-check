#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最新季报经营增速（V5.9）——供「四数后验最新经营」与六判据动态方向用。

用法：
  python3 quarter_growth.py                 # 默认 2026-09-30 三季报，输出全部匹配热代码
  python3 quarter_growth.py 600519 300628   # 只看指定代码
  python3 quarter_growth.py --date 2026-06-30 600519

两个坑（静默失败，务必按本脚本方式取数）：
  1. RPT_LICO_FN_CPD 的 pageSize 过大会被服务端截断——必须分页 pageSize<=500。
     曾传 pageSize=6000，看着请求成功，实际只回少量记录，按 CODE 匹配时
     17/18 只增速显示 0，差点把"数据没取到"当成"经营零增长"。
  2. 单只 filter=(SECURITY_CODE='600519') 返回空——此接口按代码过滤不生效。
     必须按 REPORTDATE 拉全量，再在本地按代码匹配。
"""
import argparse
import json
import sys
import time
import urllib.request

HDR = {"User-Agent": "Mozilla/5.0"}
BASE = ("https://datacenter-web.eastmoney.com/api/data/v1/get"
        "?reportName=RPT_LICO_FN_CPD"
        "&columns=SECURITY_CODE,SECURITY_NAME_ABBR,REPORTDATE,YSTZ,SJLTZ,WEIGHTAVG_ROE"
        "&filter=(REPORTDATE='{date}')"
        "&pageNumber={pn}&pageSize=500")


def fetch(report_date):
    """按报告期分页拉全量，返回 {code: row}。"""
    got = {}
    for pn in range(1, 40):          # 三季报约 5851 条 -> 12 页，40 页留足余量
        url = BASE.format(date=report_date, pn=pn)
        req = urllib.request.Request(url, headers=HDR)
        raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
        d = json.loads(raw)
        rows = ((d.get("result") or {}).get("data") or [])
        if not rows:
            break
        for r in rows:
            got[r["SECURITY_CODE"]] = r
        time.sleep(0.1)
    return got


def main():
    ap = argparse.ArgumentParser(description="最新季报经营增速 V5.9")
    ap.add_argument("--date", default="2026-09-30", help="报告期，默认 2026-09-30")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而非表格")
    ap.add_argument("codes", nargs="*", help="只看指定代码；不给则输出全部")
    a = ap.parse_args()

    data = fetch(a.date)
    want = a.codes or sorted(data)
    if a.json:
        print(json.dumps({c: data.get(c, {}) for c in want}, ensure_ascii=False, indent=1))
        return

    print("报告期 %s · 全量 %d 条" % (a.date, len(data)))
    print("%-8s %-10s %10s %10s %8s" % ("代码", "名称", "营收同比%", "净利同比%", "ROE%"))
    for c in want:
        r = data.get(c)
        if not r:
            print("%-8s %-10s %s" % (c, "未找到", "—"))
            continue
        print("%-8s %-10s %10s %10s %8s" % (
            c, (r.get("SECURITY_NAME_ABBR") or "")[:8],
            round(r.get("YSTZ") or 0, 1), round(r.get("SJLTZ") or 0, 1),
            round(r.get("WEIGHTAVG_ROE") or 0, 1)))


if __name__ == "__main__":
    main()
