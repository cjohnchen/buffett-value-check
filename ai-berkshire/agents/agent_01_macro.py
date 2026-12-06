#!/usr/bin/env python3
"""
AI-Berkshire A1 — 宏观经济扫描 Agent
核心：「当前宏观环境允许什么方向？」
"""

import sys, json

def scan_macro():
    """扫描宏观环境，输出当前适合的方向"""
    
    report = []
    report.append("### 宏观环境概览")
    report.append("> 当前版本V1：内置宏观判断框架，后续接入实时数据（社融/PMI/CPI/利率）")
    report.append("")
    
    # 宏观阶段判断（硬编码当前阶段，可被实时数据覆盖）
    macro_stage = "复苏震荡期"  # 2026年7月初步判断
    policy_direction = "宽松+结构性支持"
    
    report.append(f"**宏观阶段**: {macro_stage}")
    report.append(f"**政策方向**: {policy_direction}")
    report.append("")
    report.append("**适合的方向（当前宏观）：**")
    report.append("- 科技自主可控（半导体/AI/高端装备）：政策+产业双驱动")
    report.append("- 新能源/储能：长期趋势+政策扶持")
    report.append("- 消费龙头（估值合理）：经济复苏受益")
    report.append("- 高股息/公用事业：防御配置")
    report.append("")
    report.append("**需要回避的方向：**")
    report.append("- 强周期高杠杆行业（地产/建材）：政策不支持")
    report.append("- 同质化竞争且无定价权（代工/低端制造）：利润挤压")
    report.append("")
    report.append("宏观对个股选择的影响：")
    report.append("1. 估值锚——流动性宽松期可给更高PE容忍度")
    report.append("2. 方向选择——政策支持的方向比政策压制的方向容错率高")
    report.append("3. 仓位锚——宏观风险高时降低总仓位")
    
    return {
        "macro_stage": macro_stage,
        "policy_direction": policy_direction,
        "report": "\n".join(report)
    }

if __name__ == "__main__":
    result = scan_macro()
    print(json.dumps(result, ensure_ascii=False, indent=2))
