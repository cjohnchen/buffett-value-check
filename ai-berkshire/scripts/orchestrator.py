#!/usr/bin/env python3
"""
AI-Berkshire A股版 — Orchestrator 主调度器 V5
V4：加权评分体系 + 动态区分度降权 + 李录五分钟估值法嵌入
V5：前置「巴菲特闸门 A20」一票否决 + 卖出决策树（A15 重写）+ 分类决定仓位上限
    命否决项则不再跑 A1—A19：排除器先于打分器。
"""

import sys, os, json
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.data_fetcher import fetch_company_basic, fetch_valuation_data

# ===== V4 加权体系 =====
# 基于五大师方法论：巴菲特(护城河+财务+估值) > 李录(增长) > 段永平(商模+议价) > 管理层+回报
CORE_WEIGHTS = {
    "A6": 20,   # 护城河 — 巴菲特核心
    "A8": 20,   # 财务健康 — 巴菲特核心
    "A9": 15,   # 估值安全边际 — 巴菲特
    "A10": 15,  # 增长逻辑 — 李录
    "A5": 10,   # 商业模式 — 段永平
    "A12": 10,  # 议价力 — 段永平
    "A7": 5,    # 管理层 — 段+芒格(数据源差，降权)
    "A13": 5,   # 股东回报 — 巴菲特(同质化高，降权)
}

# 动态区分度阈值：如果多只股票在同一维度的分数差异 < 此值，该维度降权
LOW_DISCRIMINATION_THRESHOLD = 8

class AIBerkshireOrchestrator:
    def __init__(self, code, name="", industry=""):
        self.code = code
        self.name = name
        self.industry = industry
        self.results = {}
        
    def run_all(self):
        report = []
        report.append(f"# AI-Berkshire 完整投研报告（20 Agents · V5 闸门+加权版）")
        report.append(f"**标的**: {self.name}({self.code})")
        if self.industry:
            report.append(f"**行业**: {self.industry}")
        report.append(f"**时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        report.append("")
        
        basic = fetch_company_basic(self.code)
        val = fetch_valuation_data(self.code)
        if basic:
            pe = val.get('pe_dynamic') if val else None
            mkt_cap = val.get('mkt_cap') if val else None
            price = basic.get('price')
            pct = basic.get('pct_change')
            report.append(f"现价: {price} | 涨跌: {pct}% | PE: {pe} | 市值: {mkt_cap}亿")
            report.append("")
        
        # ===== V5 第零步：巴菲特闸门（一票否决） =====
        gate_res = {}
        try:
            from agents.agent_20_buffett_gate import buffett_gate
            gate_res = buffett_gate(self.code, self.name, self.industry)
            self.results['A20'] = gate_res
            report.append("## 零、巴菲特闸门（V5 前置否决）")
            disc = gate_res.get('discount_required')
            disc_s = f"{disc*100:.0f}%" if disc else "—（类C 不适用）"
            report.append(f"**{gate_res.get('verdict','?')}** | 类{gate_res.get('class','?')} | 仓位上限 {gate_res.get('position_cap',0)*100:.0f}% | 折价门槛 {disc_s}")
            if gate_res.get('metrics_line'):
                report.append(f"- {gate_res['metrics_line']}")
            for v in gate_res.get('veto', []):
                report.append(f"- ❌ 第{v['no']}条 {v['type']}：{v['evidence']}")
            if gate_res.get('summary'):
                report.append(f"_{gate_res['summary']}_")
            report.append("")
        except Exception as e:
            report.append(f"## 零、巴菲特闸门：err {e}")
            report.append("")

        if gate_res.get('verdict') in ("否决", "数据不足→放弃"):
            report.append("## 结论：闸门否决，不进入打分环节")
            report.append("> 九条不买清单是排除器，不是打分器。命中即止——继续跑 19 个 Agent，只会给一只不该买的票找理由。")
            report.append("")
            report.append("---")
            report.append("AI-Berkshire A股版 V5 | 闸门否决，0/19 Agents | OpenClaw")
            return {
                "code": self.code,
                "name": self.name,
                "agent_count": 1,
                "avg_score": 0,
                "old_avg": 0,
                "gate": gate_res,
                "report": "\n".join(report),
            }

        # ===== Phase I: Industry Screening =====
        report.append("## 一、行业筛选")
        
        for a_id, a_mod, a_title, a_fn, a_args in [
            ("A1", "agent_01_macro", "宏观扫描", "scan_macro", (None,)),
            ("A2", "agent_02_industry_trend", "产业趋势（李录视角）", "analyze_industry_trend", (self.industry,)),
            ("A3", "agent_03_policy", "政策方向映射", "analyze_policy", (self.industry,)),
            ("A4", "agent_04_contrarian_scan", "逆向扫描（芒格视角）", "contrarian_scan", (self.code, self.name)),
        ]:
            try:
                mod = __import__(f"agents.{a_mod}", fromlist=[a_fn])
                fn = getattr(mod, a_fn)
                result = fn(*a_args[:fn.__code__.co_argcount])
                self.results[a_id] = result
                report.append(f"### {a_id}. {a_title}")
                if isinstance(result, dict):
                    for k, v in result.items():
                        if k in ("report", "summary"):
                            continue
                        if isinstance(v, list):
                            for item in v[:3]:
                                report.append(f"- {item if isinstance(item, str) else item.get('trend', item.get('name',''))}")
                        elif isinstance(v, (int, float)) and k in ("contrarian_score", "policy_score"):
                            report.append(f"评分: {v}")
                        elif isinstance(v, str) and k == "matched_trends":
                            continue
                rm = result.get('summary') or result.get('report', '')
                if rm and isinstance(rm, str):
                    report.append(f"_{rm}_")
                report.append("")
            except Exception as e:
                report.append(f"  {a_id} err: {e}")
                report.append("")
        
        # ===== Phase II: Company Deep-Eval =====
        report.append("## 二、公司深度评估")
        
        for a_id, a_mod, a_title, a_fn, a_args in [
            ("A5", "agent_05_business_model", "商业模式诊断（段永平）", "analyze_business_model", (self.code, self.name, self.industry)),
            ("A6", "agent_06_moat", "护城河评估（巴菲特）", "analyze_moat", (self.code, self.name, self.industry)),
            ("A7", "agent_07_management", "管理层定性（段+芒格）", "analyze_management", (self.code, self.name)),
            ("A8", "agent_08_financial_health", "财务健康检查（巴菲特）", "analyze_financial_health", (self.code, self.name)),
            ("A9", "agent_09_valuation", "估值安全边际（巴菲特）", "analyze_valuation", (self.code, self.name)),
            ("A10", "agent_10_growth_logic", "增长逻辑（李录+费雪）", "verify_growth_logic", (self.code, self.name, self.industry)),
            ("A11", "agent_11_competition", "竞争格局（巴菲特）", "analyze_competition", (self.code, self.name, self.industry)),
            ("A12", "agent_12_bargaining_power", "上下游议价力（段永平）", "analyze_bargaining_power", (self.code, self.name)),
            ("A13", "agent_13_shareholder_return", "股东回报（巴菲特）", "analyze_shareholder_return", (self.code, self.name)),
            ("A14", "agent_14_risk_checklist", "风险清单（芒格）", "analyze_risks", (self.code, self.name)),
        ]:
            try:
                mod = __import__(f"agents.{a_mod}", fromlist=[a_fn])
                fn = getattr(mod, a_fn)
                result = fn(*a_args[:fn.__code__.co_argcount])
                self.results[a_id] = result
                report.append(f"### {a_id}. {a_title}")
                sc = result.get('score')
                if sc is not None:
                    report.append(f"评分: {sc}/100 | {result.get('grade','')}")
                
                for key, prefix in [("strengths", "✓"), ("good_signals", "✓"), ("upstream_signals", "↑"), 
                                    ("downstream_signals", "↓"), ("weaknesses", "⚠"), ("bad_signals", "⚠"),
                                    ("red_flags", "🚨"), ("warnings", "⚠"), ("green_flags", "✓"),
                                    ("cognitive_biases", "🧠"), ("signals", ""), ("risks", "⚠")]:
                    items = result.get(key, [])
                    for item in items[:5]:
                        report.append(f"  - {prefix} {item}")
                
                if a_id == "A10" and result.get('fisher_factors'):
                    for ff in result['fisher_factors'][:4]:
                        report.append(f"  - {ff}")
                
                if a_id == "A6" and result.get('details'):
                    d = result['details']
                    report.append(f"  品牌{d['brand_moat_score']}/25 | 效率{d['efficiency_moat_score']}/25 | 转换{d['switching_cost_moat_score']}/20 | 特许{d['franchise_moat_score']}/20 | 稳定性+{d['stability_bonus']}")
                if a_id == "A8" and result.get('dimensions'):
                    d8 = result['dimensions']
                    report.append(f"  盈利{d8['profit_quality']['score']}/28 | 安全{d8['safety']['score']}/35 | 现金流{d8['cashflow_quality']['score']}/25 | 资产{d8['asset_quality']['score']}/12")
                if a_id == "A9" and result.get('dimension_scores'):
                    ds = result['dimension_scores']
                    report.append(f"  PE:{ds.get('pe_grade','')} | PB:{ds.get('pb_grade','')} | {ds.get('peg_grade','')} | 股息:{ds.get('dividend_grade','')}")
                    report.append(f"  安全边际: {result.get('margin_of_safety','N/A')}")
                if a_id == "A11" and result.get('industry_profile'):
                    report.append(f"  阶段:{result.get('stage','')} | 集中度:{result.get('concentration','')} | 议价力:{result.get('pricing_power','')}")
                
                sm = result.get('summary', '')
                if sm:
                    report.append(f"  _{sm}_")
                report.append("")
            except Exception as e:
                report.append(f"  {a_id} err: {e}")
                report.append("")
        
        # ===== Phase III: Decision Output =====
        report.append("## 三、决策输出")
        
        # 收集评分（V4：加权平均）
        scores = {}
        for aid in ["A5","A6","A7","A8","A9","A10","A12","A13"]:
            r = self.results.get(aid, {})
            sc = r.get('score')
            if sc is not None:
                scores[aid] = sc
        
        # V4 加权计算
        weighted_score, weight_details = self._calc_weighted_score(scores)
        
        risk_level = self.results.get('A14', {}).get('risk_level', '未知')
        
        # A15 - Exit conditions
        try:
            from agents.agent_15_exit_conditions import build_exit_plan
            a9m = (self.results.get('A9') or {}).get('metrics') or {}
            cls = gate_res.get('class', 'B')
            a15 = build_exit_plan(self.code, self.name, cls,
                                  price=basic.get('price') if basic else None,
                                  value_high=None)
            self.results['A15'] = a15
            report.append("### A15. 卖出决策（V5 四问决策树）")
            report.append(f"**结论: {a15['verdict']}** —— {a15['action']}")
            for step in a15['path']:
                report.append(f"  - {step}")
            report.append(f"- 止损政策：{a15['stop_loss_policy']}")
            report.append("- 不合法卖出理由：涨多了落袋为安／持有久了／听说利空／大盘要跌／想追涨得快的／已经亏了")
            report.append("")
        except Exception as e:
            report.append(f"  A15 err: {e}")
        
        # A16 - Position
        try:
            from agents.agent_16_position import suggest_position
            a16 = suggest_position(scores, risk_level, self.code, self.name)
            self.results['A16'] = a16
            report.append("### A16. 仓位建议")
            gate_cap = gate_res.get('position_cap')
            try:
                a16_cap = float(str(a16.get('current_position_cap','0')).replace('%',''))
            except Exception:
                a16_cap = 0.0
            if gate_cap is not None:
                final_cap = min(a16_cap, gate_cap * 100) if gate_cap else 0.0
                if final_cap < a16_cap:
                    report.append(f"⚖ 闸门压缩：A16 建议 {a16_cap:.0f}% → 按类{gate_res.get('class','?')} 上限压到 {final_cap:.0f}%")
                a16['gate_capped_position'] = final_cap
            report.append(f"仓位上限: {a16.get('current_position_cap','N/A')} | 信: {a16.get('confidence','N/A')}")
            for t in a16.get('triggers',{}).get('add',[]):
                report.append(f"- {t}")
            report.append("")
        except Exception as e:
            report.append(f"  A16 err: {e}")
        
        # A17 - Buy signal
        try:
            from agents.agent_17_buy_signal import analyze_buy_signal
            a17 = analyze_buy_signal(self.code, self.name, scores)
            self.results['A17'] = a17
            report.append("### A17. 买点信号")
            for sn, sd in a17.get('scenarios',{}).items():
                trigger = sd.get('触发条件')
                if trigger is None:
                    trigger = "暂不满足条件"
                report.append(f"**{sn}**: {str(trigger)[:60]}")
                if sd.get('参考买价'):
                    report.append(f"  参考价: {sd['参考买价']}")
                stop = sd.get('止损')
                report.append(f"  止损: {str(stop)[:40] if stop else 'N/A'}")
            report.append("")
        except Exception as e:
            report.append(f"  A17 err: {e}")
        
        # A18 - Monitor
        try:
            from agents.agent_18_monitor import generate_monitor
            a18 = generate_monitor(self.code, self.name, self.industry)
            self.results['A18'] = a18
            report.append("### A18. 监控指标")
            for m in a18.get('monitors',[]):
                report.append(f"- {m['category']}({m['frequency']}): {'|'.join(m['items'][:2])}")
            report.append("")
        except Exception as e:
            report.append(f"  A18 err: {e}")
        
        # A19 - Portfolio risk
        try:
            from agents.agent_19_portfolio_risk import single_stock_risk_check
            a16_result = self.results.get('A16', {})
            pos_s = a16_result.get('current_position_cap', '0%')
            pos_pct = float(pos_s.replace('%',''))
            a19 = single_stock_risk_check(self.code, self.name, weighted_score, pos_pct, self.industry)
            self.results['A19'] = a19
            report.append("### A19. 组合风控（单票检查）")
            for w in a19.get('warnings',[]):
                report.append(f"- {w}")
            if a19.get('safe'):
                report.append("- ✓ 单票风险可控")
            report.append("")
        except Exception as e:
            report.append(f"  A19 err: {e}")
        
        # ===== Summary (V4 weighted) =====
        report.append("## 四、综合评分（V4加权体系）")
        report.append("")
        
        if weighted_score > 0:
            report.append(f"**加权综合分**: {weighted_score:.1f}/100")
            report.append(f"  （旧版简单平均: {sum(scores.values())/len(scores):.1f}/100）" if scores else "")
            report.append("")
            
            # 权重详情表
            report.append("| Agent | 维度 | 评分 | 权重 | 贡献 |")
            report.append("|:------|:-----|:----|:-----|:-----|")
            label_map = {"A5":"商模","A6":"护城河","A7":"管理层","A8":"财务",
                         "A9":"估值","A10":"增长","A12":"议价力","A13":"回报"}
            for aid in ["A6","A8","A9","A10","A5","A12","A7","A13"]:
                sc = scores.get(aid)
                if sc is None:
                    continue
                wt = weight_details.get(aid, {}).get('effective_weight', CORE_WEIGHTS.get(aid, 0))
                contrib = weight_details.get(aid, {}).get('contribution', 0)
                disc = " ⚠降权" if weight_details.get(aid, {}).get('discounted') else ""
                lbl = label_map.get(aid, aid)
                bar = "█" * int(sc // 10) + "░" * int(10 - sc // 10)
                report.append(f"| {lbl}{disc} | {sc}/100 | {wt}% | {contrib:.1f} |")
            
            # 李录五分钟估值法额外检查
            li_lu_bonus = self._li_lu_5min_check()
            if li_lu_bonus:
                report.append("")
                report.append("### 🔍 李录五分钟估值法附加检查")
                for item in li_lu_bonus:
                    report.append(f"- {item}")
            
            report.append("")
            if weighted_score >= 80:
                report.append("**综合**: 质量优秀。可考虑建仓。")
            elif weighted_score >= 65:
                report.append("**综合**: 质量中上。深入后再决策。")
            elif weighted_score >= 45:
                report.append("**综合**: 质量一般。注意短板，谨慎。")
            else:
                report.append("**综合**: 质量偏弱。不推荐。")
        else:
            report.append("**综合**: 数据不足，无法评分")
        
        risk = self.results.get('A14', {}).get('risk_level', '')
        if risk:
            report.append(f"**风险**: {risk}")

        cls_final = gate_res.get('class', '?')
        report.append("")
        report.append(f"**读法**：闸门（类{cls_final}）决定「能不能买」，加权分决定「先看谁」。两者冲突时以闸门为界——类C 不管多少分都不买；类A/类B 分数低通常只说明当下贵或数据缺，不改变资格。")
        
        report.append("---")
        report.append("AI-Berkshire A股版 V5（闸门+加权+决策树）| OpenClaw")
        
        output = {
            "code": self.code,
            "name": self.name,
            "agent_count": len([k for k in self.results if k[0]=='A']),
            "avg_score": weighted_score,
            "old_avg": sum(scores.values())/len(scores) if scores else 0,
            "gate": self.results.get('A20', {}),
            "report": "\n".join(report)
        }
        return output
    
    def _calc_weighted_score(self, scores):
        """V4 加权评分体系：标准权重 + 动态区分度降权"""
        weights = dict(CORE_WEIGHTS)
        weight_details = {}
        
        for aid, wt in list(weights.items()):
            sc = scores.get(aid)
            disc = False
            effective_wt = wt
            
            # 动态区分度检查：分数落在45-53区间且只有一个数据点时标记
            # 多票对比由外部调用，单票无法判断区分度，默认不降
            # 但如果分数恰好是常见模板分(48-52)，标记但只降10%
            if sc is not None and 46 <= sc <= 54 and aid in ("A5","A7","A12","A13"):
                # 低区分度维度 —— 降权25%
                effective_wt = int(wt * 0.75)
                disc = True
            
            contrib = (sc * effective_wt / 100) if sc is not None else 0
            total_wt = sum(
                (CORE_WEIGHTS.get(a, 0) * 0.75 if (46 <= scores.get(a, 0) <= 54 and a in ("A5","A7","A12","A13"))
                 else CORE_WEIGHTS.get(a, 0))
                for a in scores if scores.get(a) is not None
            )
            
            weight_details[aid] = {
                'weight': wt,
                'effective_weight': effective_wt,
                'discounted': disc,
                'contribution': contrib
            }
        
        # 加权总分
        total_weight = sum(d['effective_weight'] for d in weight_details.values())
        if total_weight > 0:
            weighted = sum(
                (scores.get(aid, 0) * weight_details[aid]['effective_weight'])
                for aid in scores
            ) / total_weight
        else:
            weighted = 0
        
        return weighted, weight_details
    
    def _li_lu_5min_check(self):
        """李录五分钟估值法额外检查（基于今天学的文章）"""
        bonuses = []
        val = fetch_valuation_data(self.code)
        if not val:
            return bonuses
        
        mkt_cap = val.get('mkt_cap')  # 亿元
        pe = val.get('pe_dynamic')
        pb = val.get('pb')
        
        # 检查1：市值/税前利润 < 5 倍 → 极度低估
        # 税前利润 ≈ 净利润 / (1 - 有效税率)，这里用净利润近似
        # 如果 PE < 5，近似于市值/利润 < 5
        if pe is not None and pe > 0:
            if pe < 5:
                bonuses.append(f"✅ 李录信号：PE{pe:.1f} < 5倍，市值/利润极低，属于'便宜得离谱'区间")
            elif pe < 8:
                bonuses.append(f"✅ 李录信号：PE{pe:.1f} < 8倍，市值/利润很低，值得深挖资产质量")
            elif pe < 12:
                bonuses.append(f"⚡ 李录信号：PE{pe:.1f} < 12倍，有估值吸引力，但要进一步看资产构成")
        
        # 检查2：P/B < 0.5 → 账面价值可能被严重低估
        if pb is not None and pb > 0:
            if pb < 0.3:
                bonuses.append(f"✅ 李录信号：PB{pb:.2f} < 0.3 —— 市值不到账面价值1/3！必须拆解账面价值构成")
            elif pb < 0.5:
                bonuses.append(f"⚡ 李录信号：PB{pb:.2f} < 0.5 —— 市净率极低，需检查净资产真实性")
            elif pb < 1:
                bonuses.append(f"📌 李录信号：PB{pb:.2f} < 1 —— 破净，资产价值有折价")
        
        # 检查3：小市值 + 极度低估 = 可能被市场忽视
        if mkt_cap is not None and pe is not None and pe > 0:
            if mkt_cap < 100 and pe < 10:
                bonuses.append(f"⚡ 李录信号：小市值({mkt_cap:.0f}亿) + 低PE({pe:.1f})，符合'华尔街不看的地方'特征")
        
        return bonuses

def main():
    if len(sys.argv) < 2:
        sys.stderr.write("用法: orchestrator.py <代码> [名称] [行业]\n")
        sys.exit(1)
    code = sys.argv[1]
    name = sys.argv[2] if len(sys.argv) > 2 else ""
    industry = sys.argv[3] if len(sys.argv) > 3 else ""
    o = AIBerkshireOrchestrator(code, name, industry)
    r = o.run_all()
    if 'report' in r:
        print(r['report'])

if __name__ == "__main__":
    main()