#!/usr/bin/env python3
"""
AI-Berkshire ↔ em-mx-finance-data 桥接层
调用东方财富 skill 拉取财务明细数据
V2: 加入24小时缓存，避免重复subprocess调用
"""

import subprocess, json, os, re, time

EMMX_SCRIPT = os.path.expanduser("~/.openclaw/skills/em-mx-finance-data/scripts/get_data.py")
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
CACHE_TTL = 86400  # 24小时

def _ensure_cache_dir():
    os.makedirs(CACHE_DIR, exist_ok=True)

def _cache_key(query):
    """生成缓存key"""
    import hashlib
    return hashlib.md5(query.encode()).hexdigest()

def _cache_get(query):
    """读取缓存，未过期返回数据，过期返回None"""
    key = _cache_key(query)
    cache_file = os.path.join(CACHE_DIR, key + ".json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, 'r') as f:
                data = json.load(f)
            age = time.time() - data.get('ts', 0)
            if age < CACHE_TTL:
                return data.get('xlsx'), data.get('desc')
        except:
            pass
    return None, None

def _cache_set(query, xlsx, desc):
    """写入缓存"""
    _ensure_cache_dir()
    key = _cache_key(query)
    cache_file = os.path.join(CACHE_DIR, key + ".json")
    with open(cache_file, 'w') as f:
        json.dump({"ts": time.time(), "xlsx": xlsx, "desc": desc}, f)

def _call_emmx(query):
    """调用em-mx-finance-data skill（带24h缓存）"""
    # 先查缓存
    cached_xlsx, cached_desc = _cache_get(query)
    if cached_xlsx and os.path.exists(cached_xlsx):
        return cached_xlsx, cached_desc
    """调用em-mx-finance-data skill"""
    if not os.path.exists(EMMX_SCRIPT):
        return None, None
    cwd = os.path.expanduser("~/openclaw/workspace")
    if not os.path.isdir(cwd):
        cwd = os.path.dirname(EMMX_SCRIPT)
    try:
        result = subprocess.run(
            ["python3", EMMX_SCRIPT, "--query", query],
            capture_output=True, text=True, timeout=120, cwd=cwd
        )
    except Exception:
        return None, None
    output = result.stdout.strip()
    xlsx_path = None
    desc_path = None
    for line in output.split('\n'):
        if line.startswith('文件:') or line.startswith('xlsx:'):
            xlsx_path = line.split(':', 1)[1].strip()
        elif line.startswith('描述:'):
            desc_path = line.split(':', 1)[1].strip()
    
    # 写入缓存
    if xlsx_path:
        _cache_set(query, xlsx_path, desc_path)
    
    return xlsx_path, desc_path

def fetch_income_data_emmx(code):
    """用em-mx拉利润表数据"""
    import pandas as pd
    clean = code.replace("sz", "").replace("sh", "")
    query = f"{clean}.SZ最近3年的营业收入、净利润、毛利率、净资产收益率ROE"
    xlsx, desc = _call_emmx(query)
    if not xlsx or not os.path.exists(xlsx):
        return []
    
    df = pd.read_excel(xlsx)
    results = []
    # 从df中提取各期财务数据
    # 列名格式：年份+报告期
    try:
        for col in df.columns[1:]:
            report_date = col.strip()
            row_data = {}
            for _, row in df.iterrows():
                idx = str(row.iloc[0]).strip()
                val = row.iloc[list(df.columns).index(col)] if len(row) > list(df.columns).index(col) else None
                
                if "净利润" in idx and "归属于" not in idx and "单季" not in idx and "扣非" not in idx and "同比" not in idx:
                    row_data['profit'] = _parse_num(val)
                elif "营业总收入" in idx and "单季" not in idx and "同比" not in idx:
                    if 'revenue' not in row_data:
                        row_data['revenue'] = _parse_num(val)
                elif "毛利率" in idx or "销售毛利率" in idx:
                    row_data['gross_margin'] = _parse_pct(val)
                elif "净资产收益率" in idx or "ROE" in idx:
                    row_data['roe'] = _parse_pct(val)
            
            if row_data.get('profit') is not None or row_data.get('revenue') is not None:
                row_data['report_date'] = report_date
                results.append(row_data)
        
        # 计算净利率
        for r in results:
            if r.get('revenue') and r.get('profit'):
                r['net_margin'] = round(r['profit'] / r['revenue'] * 100, 2)
        
        return results
    except Exception as e:
        return []

def fetch_balance_data_emmx(code):
    """用em-mx拉资产负债表数据"""
    import pandas as pd
    clean = code.replace("sz", "").replace("sh", "")
    query = f"{clean}.SZ最近3年的总资产、总负债、流动资产、流动负债、商誉、净资产"
    xlsx, desc = _call_emmx(query)
    if not xlsx or not os.path.exists(xlsx):
        return []
    
    df = pd.read_excel(xlsx)
    results = []
    try:
        for col in df.columns[1:]:
            report_date = col.strip()
            row_data = {}
            for _, row in df.iterrows():
                idx = str(row.iloc[0]).strip()
                val = row.iloc[list(df.columns).index(col)] if len(row) > list(df.columns).index(col) else None
                
                if idx in ["资产总计", "总资产"]:
                    row_data['total_assets'] = _parse_num(val)
                elif idx in ["负债合计", "总负债"]:
                    row_data['total_liab'] = _parse_num(val)
                elif "流动资产" in idx and "合计" not in idx:
                    row_data['current_assets'] = _parse_num(val)
                elif "流动负债" in idx and "合计" not in idx:
                    row_data['current_liab'] = _parse_num(val)
                elif "商誉" in idx:
                    row_data['goodwill'] = _parse_num(val)
                elif idx in ["股东权益合计", "归属于母公司股东权益合计", "净资产"]:
                    row_data['net_assets'] = _parse_num(val)
            
            if row_data.get('total_assets') is not None:
                row_data['report_date'] = report_date
                results.append(row_data)
        return results
    except:
        return []

def fetch_cashflow_data_emmx(code):
    """用em-mx拉现金流量表数据"""
    import pandas as pd
    clean = code.replace("sz", "").replace("sh", "")
    query = f"{clean}.SZ最近3年的经营活动现金流净额、资本支出"
    xlsx, desc = _call_emmx(query)
    if not xlsx or not os.path.exists(xlsx):
        return []
    
    df = pd.read_excel(xlsx)
    results = []
    try:
        for col in df.columns[1:]:
            report_date = col.strip()
            row_data = {}
            for _, row in df.iterrows():
                idx = str(row.iloc[0]).strip()
                val = row.iloc[list(df.columns).index(col)] if len(row) > list(df.columns).index(col) else None
                
                if "经营活动" in idx and "净额" in idx:
                    row_data['operating_cf'] = _parse_num(val)
                elif "资本支出" in idx or "购建固定" in idx:
                    row_data['capex'] = abs(_parse_num(val)) if _parse_num(val) else 0
                elif "投资" in idx and "现金" in idx:
                    row_data['invest_cf'] = _parse_num(val)
            
            if row_data.get('operating_cf') is not None or row_data:
                row_data['report_date'] = report_date
                results.append(row_data)
        return results
    except:
        return []

def _parse_num(val):
    """解析数值，统一转为亿元"""
    if val is None:
        return None
    s = str(val).strip()
    if s in ['-', '', 'nan', 'NaN', 'None']:
        return 0.0
    # 去除逗号
    s = s.replace(',', '').replace('，', '')
    try:
        # 纯数字直接返回（已经是亿）
        return float(s)
    except:
        pass
    try:
        # "2656万元" → 0.2656亿
        if '万' in s:
            num = float(s.replace('万元', '').replace('万', '').strip())
            return round(num / 10000, 6)
        # "1.18亿元" → 1.18亿
        elif '亿' in s:
            return float(s.replace('亿元', '').replace('亿', '').strip())
        elif '元' in s:
            return 0.00000001
        return 0.0
    except:
        return 0.0

def _parse_pct(val):
    """解析百分比"""
    if val is None:
        return None
    s = str(val).strip()
    if s in ['-', '', 'nan', 'NaN', 'None']:
        return None
    try:
        if '%' in s:
            return float(s.replace('%', '').replace('％', '').strip())
        return float(s)
    except:
        return None

if __name__ == "__main__":
    import sys
    code = sys.argv[1] if len(sys.argv) > 1 else "300576"
    print("=== 利润表 ===")
    inc = fetch_income_data_emmx(code)
    for i in inc:
        print(i)
    print("\n=== 资产负债表 ===")
    bal = fetch_balance_data_emmx(code)
    for b in bal:
        print(b)
    print("\n=== 现金流量 ===")
    cf = fetch_cashflow_data_emmx(code)
    for c in cf:
        print(c)
