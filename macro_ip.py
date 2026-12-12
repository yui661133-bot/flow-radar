"""通膨、生產力與美債殖利率（總經頁「通膨與生產力」「美債殖利率比較」）。
台灣：主計總處 CPI（總指數、核心＝不含蔬果及能源）、實質 GDP（季）、人力資源調查就業人數（年）→ 勞動生產力＝實質 GDP ÷ 就業人數（計算衍生）。
美國：FRED CPI、核心 CPI、PCE、核心 PCE、非農業勞動生產力（OPHNFB）、單位勞動成本（ULCNFB）、公債殖利率 3 個月／2／10／30 年。
缺值不補 0；輸出 data/macro_ip.json"""
import json, os, re, urllib.parse, xml.etree.ElementTree as ET
from fetch import get, NOW, FRED_KEY
LOG = []

def obs_xml(url):
    """主計總處 SDMX 風格 XML：每筆 Obs 有 Item、TIME_PERIOD、TYPE、Item_VALUE（子元素或屬性）"""
    root = ET.fromstring(get(url, timeout=60).encode('utf-8'))
    out = []
    for e in root.iter():
        d = {k.split('}')[-1]: v for k, v in e.attrib.items()}
        for c in e: d[c.tag.split('}')[-1]] = (c.text or '').strip()
        if 'TIME_PERIOD' in d and 'Item' in d: out.append(d)
    return out

def num(x):
    try: return float(str(x).replace(',', ''))
    except Exception: return None

def per(p):
    """1981M01→1981-01；2025Q3→2025-07（季首月）"""
    m = re.match(r'(\d{4})M(\d{2})', p)
    if m: return f'{m[1]}-{m[2]}'
    m = re.match(r'(\d{4})Q(\d)', p)
    if m: return f'{m[1]}-{(int(m[2]) - 1) * 3 + 1:02d}'
    return None

def pick(rows, item_pat, typ):
    s = {}
    for r in rows:
        if re.search(item_pat, r['Item']) and r.get('TYPE', '') == typ:
            k, v = per(r['TIME_PERIOD']), num(r.get('Item_VALUE'))
            if k and v is not None: s[k] = v
    return sorted(s.items())

def fred(sid, start='2000-01-01'):
    if not FRED_KEY: LOG.append(f'{sid}：缺 FRED 金鑰'); return []
    u = 'https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode({'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json', 'observation_start': start})
    try:
        return [[o['date'], float(o['value'])] for o in json.loads(get(u, timeout=40))['observations'] if o['value'] not in ('.', '')]
    except Exception as e: LOG.append(f'{sid} 失敗：{e}'); return []

def yoy(a, lag):
    return [[a[i][0][:7], round((a[i][1] / a[i - lag][1] - 1) * 100, 2)] for i in range(lag, len(a)) if a[i - lag][1]]

def main():
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'tw': {}, 'us': {}, 'src': {}}
    # ---- 台灣 CPI ----
    for url, key, pat in (('https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230555/pr0101a1m.xml', 'cpi', r'^總指數[（(]指數基期'), ('https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230544/pr0103a1m.xml', 'core', r'【即核心物價】')):
        try:
            R = obs_xml(url); items = sorted({r['Item'] for r in R}); LOG.append(f'{url.rsplit("/",1)[1]}：{len(R)} 筆，項目 {items[:12]}')
            a = pick(R, pat, '年增率(%)')
            if a: out['tw'][key] = a
        except Exception as e: LOG.append(f'CPI {url} 失敗：{e}')
    out['src']['tw_cpi'] = '行政院主計總處 消費者物價指數（年增率）'
    # ---- 台灣 勞動生產力（年）＝ 實質 GDP ÷ 就業人數 ----
    try:
        G = obs_xml('https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/230514/na8102a6q.xml')
        gi = sorted({r['Item'] for r in G if '國內生產毛額' in r['Item'] or 'GDP' in r['Item']}); LOG.append(f'GDP 項目：{gi[:8]}')
        real = [i for i in gi if '連鎖實質' in i or '實質' in i]
        q = pick(G, re.escape(real[0]) + '$', '原始值') if real else []
        gy = {}
        for k, v in q: gy.setdefault(k[:4], []).append(v)
        gy = {y: sum(v) for y, v in gy.items() if len(v) == 4}
        E = ET.fromstring(get('https://ws.dgbas.gov.tw/001/Upload/461/relfile/11525/236096/mp04013.xml', timeout=60).encode('utf-8'))
        ey = {}
        for e in E.iter():
            d = {c.tag.split('}')[-1]: (c.text or '').strip() for c in e}
            ym = next((v for k, v in d.items() if k.startswith('年月別')), None); emp = next((v for k, v in d.items() if '就業者_小計' in k), None)
            if ym and emp and '平均' in ym:
                m = re.search(r'(19|20)\d\d', ym)
                if m and num(emp): ey[m.group(0)] = num(emp)
        ys = sorted(set(gy) & set(ey)); lp = [[y, gy[y] / ey[y]] for y in ys]
        out['tw']['prod'] = [[lp[i][0], round((lp[i][1] / lp[i - 1][1] - 1) * 100, 2)] for i in range(1, len(lp))]
        out['src']['tw_prod'] = f'計算衍生：主計總處實質 GDP（{real[0] if real else "—"}，四季合計）÷ 人力資源調查就業人數（年平均）'
        LOG.append(f'台灣生產力：{len(out["tw"]["prod"])} 年')
    except Exception as e: LOG.append(f'台灣生產力失敗：{e}')
    # ---- 美國 ----
    for k, sid, lag in (('cpi', 'CPIAUCSL', 12), ('core', 'CPILFESL', 12), ('pce', 'PCEPI', 12), ('core_pce', 'PCEPILFE', 12)):
        a = fred(sid, '1999-01-01')
        if a: out['us'][k] = yoy(a, lag)
    for k, sid in (('prod', 'OPHNFB'), ('ulc', 'ULCNFB')):
        a = fred(sid, '1999-01-01')
        if a: out['us'][k] = yoy(a, 4)
    out['us']['yields'] = {k: [[d, v] for d, v in fred(sid, '2018-01-01')] for k, sid in (('3m', 'DGS3MO'), ('2y', 'DGS2'), ('10y', 'DGS10'), ('30y', 'DGS30'))}
    out['src']['us'] = 'FRED（美國勞工統計局、經濟分析局、財政部）'
    # ---- 通膨預期（#13 第 1 步）：市場隱含（損益平衡＝名目公債 − 抗通膨公債 TIPS 殖利率）與調查（密西根大學消費者 1 年通膨預期） ----
    # 日資料改存月平均（當月有資料的交易日平均，最後一個月為月初至今），另存最新一日值；缺值不補
    exp = {}
    for k, sid in (('be10', 'T10YIE'), ('be5', 'T5YIE'), ('fwd5', 'T5YIFR')):
        a = fred(sid, '2003-01-01')
        if not a: continue
        mm = {}
        for d, v in a: mm.setdefault(d[:7], []).append(v)
        exp[k] = [[m, round(sum(v) / len(v), 3)] for m, v in sorted(mm.items())]
        exp[k + '_last'] = a[-1]
        exp[k + '_n_last_month'] = len(mm[max(mm)])
    a = fred('MICH', '1978-01-01')
    if a: exp['mich'] = [[d[:7], v] for d, v in a]
    if exp:
        exp['src'] = {'be10': 'FRED T10YIE（10 年期損益平衡通膨率，日資料月平均）', 'be5': 'FRED T5YIE（5 年期損益平衡通膨率，日資料月平均）',
                      'fwd5': 'FRED T5YIFR（5 年後起算 5 年期遠期通膨預期，日資料月平均）', 'mich': 'FRED MICH（密西根大學消費者調查：未來 1 年通膨預期中位數，月）'}
        exp['as_of'] = max([exp[k + '_last'][0] for k in ('be10', 'be5', 'fwd5') if k + '_last' in exp] + [exp['mich'][-1][0] if 'mich' in exp else ''])
        exp['tw_forecast'] = None
        exp['tw_forecast_why'] = '主計總處 CPI 預測只見於「國民所得統計及國內經濟情勢展望」新聞稿，無可自動讀取的序列，尚未串接'
        out['us']['exp'] = exp
    else:
        LOG.append('通膨預期：FRED 四個序列全部取得失敗，保留前端「資料不足」')
    out['log'] = LOG
    json.dump(out, open('data/macro_ip.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print({k: len(v) for k, v in out['tw'].items()}, {k: len(v) for k, v in out['us'].items() if k != 'yields'}, LOG[-6:])

if __name__ == '__main__': main()
