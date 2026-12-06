# buffett-value-check

一个按《巴菲特致股东信（1977—2024）》原始规则做的 OpenClaw / Agent Skill：
对一只股票做「选股—持股—卖股」三段式体检，输出可执行结论（买/等/卖、仓位、安全边际价、证伪条件）。

## 里面有什么

```
buffett-value-check/
├── SKILL.md                     # 触发条件 + 八步工作流（选股四闸门、持股七问、卖出决策树）
├── references/
│   ├── rules.md                 # 原话与案例数字库（每条标年份，可回查原信）
│   └── templates.md             # 五张表：选股表、季度七问、持股卡、决策树、买卖日志
└── scripts/
    ├── buffett_check.py         # 四数计算：ROIC / 增量回报 / 现金转换 / 一美元测试 + A/B/C 分类
    └── sample.json              # 输入格式样例
```

## 安装

把 `buffett-value-check/` 放进你的 skills 目录：

```bash
# OpenClaw 全局
cp -r buffett-value-check ~/.openclaw/skills/
# 或者项目级
cp -r buffett-value-check ./skills/
```

目录里必须有 `SKILL.md`，frontmatter 只需 `name` 与 `description`。

## 直接跑算术

```bash
python3 buffett-value-check/scripts/buffett_check.py buffett-value-check/scripts/sample.json
python3 buffett-value-check/scripts/buffett_check.py my.csv --discount-A 0.20 --discount-B 0.30
```

输入字段（能填多少填多少，缺的留空/null）：

`year, revenue, ebit, net_income, ocf, capex, depreciation, receivables, inventory, payables, current_assets, current_liab, fixed_assets, goodwill, interest_debt, equity, shares, dividends, eps, price, market_cap`

口径固定，别每家公司换口径：

- 投入资本 = (应收 + 存货 − 应付) + 固定资产净额 + 商誉
- 税前 ROIC = EBIT ÷ 投入资本
- 增量回报 = (期末 EBIT − 期初 EBIT) ÷ (期末投入资本 − 期初投入资本)
- 现金转换率 = 经营现金流 ÷ 净利润

输出会给出 A/B/C 分类、安全边际门槛和红灯项。数据少于 5 期时会先警告：结论只能当草稿。

## 三条使用纪律

1. 结论必须带四件事：分类、安全边际价、仓位、证伪条件。缺一件不算结论。
2. 原话标年份，操作化口径要标明「非原话」。
3. 不做宏观预测，不预测大盘点位。

## 免责

教学与研究用途，不构成投资建议。
