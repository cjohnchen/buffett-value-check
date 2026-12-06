#!/usr/bin/env python3
"""
AI-Berkshire A20 — 巴菲特闸门 Agent（V5 新增，前置一票否决）

定位：不是打分，是**淘汰**。19 个 Agent 都是「给分」，只有 A20 有权直接判死。
依据：九条不买清单（buffett-rules.md 第 1 节）+ 四数硬门槛 + A/B/C 分类。

调用顺序：A20 先跑 → verdict=否决 则不再跑 A1—A19（省时间也省得自欺）。
"""

import sys, os, json

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.buffett_core import gate


# 数据判不了、必须人工/公告核实的四条（清单里的 2/3/6/7/8）
MANUAL_ITEMS = [
    {"no": 2, "type": "快速变化行业", "how": "技术路线两三年一换、龙头五年一换 → 查近五年行业第一是否易主"},
    {"no": 3, "type": "依赖明星 CEO", "how": "查近三年核心高管变动、创始人是否为一票否决人"},
    {"no": 6, "type": "管理层不诚实", "how": "查资金占用、违规担保、承诺兑现率（<70% 放弃）"},
    {"no": 7, "type": "靠增发活着", "how": "查近五年股本扩张速度 vs 净利增速"},
    {"no": 8, "type": "靠政策/补贴", "how": "查政府补助占利润比、牌照/批文定价权"},
]


def buffett_gate(code, name="", industry=""):
    g = gate(code, industry=industry, name=name)
    out = {
        "agent": "A20",
        "name": name,
        "code": code,
        "industry": industry,
        "gate": g,
    }

    if not g.get("ok"):
        out["verdict"] = "数据不足→放弃"
        out["summary"] = f"闸门无法判定：{g.get('error')}。按纪律视为放弃，不进入打分环节。"
        out["manual_check"] = MANUAL_ITEMS
        return out

    # 金融业：ROIC 口径不成立，只给 ROE/ROA 参考，不给 A/B/C
    if g.get("mode") == "financial":
        m = g["metrics"]
        roe, roa = m.get("roe_latest"), m.get("roa_latest")
        out["verdict"] = g["verdict"]
        out["class"] = None
        out["position_cap"] = 0.0
        out["manual_check"] = MANUAL_ITEMS
        out["metrics_line"] = (
            f"最新 ROE {'—' if roe is None else f'{roe*100:.1f}%'}"
            f"，ROA {'—' if roa is None else f'{roa*100:.2f}%'}"
        )
        out["summary"] = (
            f"闸门结论：{g['verdict']}。{out['metrics_line']}"
            f"（{g['span']} 共 {g['periods']} 期）。" + g.get("note", "") + " 仓位上限 0%。"
        )
        return out

    m, veto, cls = g["metrics"], g["veto"], g["class"]
    roic_label = "税前 ROIC" if g.get("mode") == "full" else "税后 ROIC(近似)"
    lines = []
    lines.append(f"{roic_label} 中位数 {m['roic_median']*100:.1f}%" if m["roic_median"] is not None else "ROIC 算不出")
    if m["income_median"] is not None:
        lines.append(f"现金转换率 {m['income_median']*100:.0f}%")
    if m.get("capex_to_ocf_median") is not None:
        lines.append(f"资本支出/经营现金流 {m['capex_to_ocf_median']:.2f}")
    if m["incremental_return"] is not None:
        ir = m["incremental_return"]
        lines.append("增量回报 ∞（几乎没多投钱）" if ir >= 90 else f"增量回报 {ir*100:.1f}%")

    out["verdict"] = g["verdict"]
    out["class"] = cls
    out["discount_required"] = g["discount_required"]
    out["metrics_line"] = "，".join(lines)
    out["veto"] = veto
    out["manual_check"] = MANUAL_ITEMS
    out["position_cap"] = {"A": 0.25, "B": 0.12, "C": 0.0}.get(cls, 0.0)
    out["summary"] = (
        f"闸门结论：{g['verdict']}（类{cls}）。{out['metrics_line']}。"
        + ("命中否决项：" + "；".join(f"第{v['no']}条 {v['type']}（{v['evidence']}）" for v in veto) if veto else "未命中数据可判的否决项（人工四条仍须核）。")
        + (f" 折价门槛：需低于内在价值下沿 {g['discount_required']*100:.0f}%。" if g["discount_required"] else " 类C 不打折买入，只在一流企业遇一次性重击且五折时例外。")
        + f" 仓位上限 {out['position_cap']*100:.0f}%。"
    )
    return out


if __name__ == "__main__":
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    if not code:
        print("用法: python3 agent_20_buffett_gate.py <代码> [名称]")
        sys.exit(1)
    print(json.dumps(buffett_gate(code, name), ensure_ascii=False, indent=2))
