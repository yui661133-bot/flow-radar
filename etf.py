"""ETF 專區（issue #13 第 2 步）：只讀已存檔的官方資料，不另抓。
- data/t86/YYYY-MM-DD.json（證交所 T86＋MI_INDEX、櫃買三大法人＋收盤行情）：名稱、收盤價、外資與投信買賣超股數
- data/tdcc/YYYYMMDD.json（集保結算所股權分散表，每週）：股東人數＝ETF 受益人數
輸出 data/etf.json。分類依 ETF 名稱與代號後綴（L 槓桿、R 反向、B 債券、A 主動、名稱含「高股息／高息／股息」），標「依名稱分類」。
自營商買賣超含造市與避險部位，不納入。規模、折溢價尚未串接 → 資料不足。缺值為 null，不補 0。"""
import glob, json, os, re, datetime as dt

# 主題專區（#13 第 4 步）：名單依 ETF 名稱人工選定，之後新上市的同主題 ETF 要補進來；核能目前台股無專屬 ETF
THEMES = {'國防軍工・太空': ['00965', '00910'], '電力・能源基建': ['009805', '009819', '009831', '00920', '00899'], '核能': []}
CRYPTO = {'CBBTCUSD': '比特幣', 'CBETHUSD': '以太幣'}

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)

def kind(code, name):
    if code.endswith('L') or '正2' in name: return '槓桿'
    if code.endswith('R') or '反1' in name or '反向' in name: return '反向'
    if code.endswith('B') or '債' in name: return '債券'
    if code.endswith('A') or name.startswith('主動'): return '主動式'
    if re.search(r'高股息|高息|股息|優息|息收', name): return '高股息'
    if code.endswith('U') or re.search(r'原油|黃金|白銀|期', name): return '期貨／商品'
    return '市值／主題'

def main():
    days = []
    for f in sorted(glob.glob('data/t86/*.json')):
        try: d = json.load(open(f, encoding='utf-8'))
        except Exception: continue
        if d.get('closed') or not (d.get('twse') or d.get('tpex')): continue
        days.append((os.path.basename(f)[:10], d))
    days = days[-60:]
    weeks = sorted(f for f in glob.glob('data/tdcc/[0-9]*.json'))
    status = [f't86 快取 {len(days)} 個交易日', f'集保週檔 {len(weeks)} 週']
    if not days:
        json.dump({'generated_at': NOW.isoformat(timespec='seconds'), 'as_of': None, 'status': status + ['無 t86 資料'], 'rows': []}, open('data/etf.json', 'w', encoding='utf-8'), ensure_ascii=False)
        return
    as_of, last = days[-1]
    T1 = json.load(open(weeks[-1], encoding='utf-8')) if weeks else {}
    T0 = json.load(open(weeks[-2], encoding='utf-8')) if len(weeks) > 1 else {}
    w1 = os.path.basename(weeks[-1])[:8] if weeks else None
    w0 = os.path.basename(weeks[-2])[:8] if len(weeks) > 1 else None
    fmt = lambda w: f'{w[:4]}-{w[4:6]}-{w[6:]}' if w else None
    rows = []
    for mkt in ('twse', 'tpex'):
        for c, r in (last.get(mkt) or {}).items():
            if not c.startswith('00'): continue
            name, close = r[0], r[4]
            def ssum(i, n):
                vals = [(d.get(mkt) or {}).get(c) for _, d in days[-n:]]
                if len(days) < n or any(v is None or v[i] is None for v in vals): return None
                return round(sum(v[i] for v in vals) / 1000)  # 股 → 張
            c20 = None
            if len(days) > 20:
                p = (days[-21][1].get(mkt) or {}).get(c)
                if p and p[4] and close: c20 = round((close / p[4] - 1) * 100, 2)
            h1 = T1.get(c, [None] * 4)[2] if c in T1 else None
            h0 = T0.get(c, [None] * 4)[2] if c in T0 else None
            rows.append({'code': c, 'name': name, 'mkt': '上市' if mkt == 'twse' else '上櫃', 'kind': kind(c, name), 'close': close,
                         'ret20': c20, 'holders': h1, 'holders_prev': h0,
                         'holders_chg': (h1 - h0) if h1 is not None and h0 is not None else None,
                         'holders_chg_pct': round((h1 / h0 - 1) * 100, 2) if h1 and h0 else None,
                         'f5': ssum(1, 5), 'f20': ssum(1, 20), 't5': ssum(2, 5), 't20': ssum(2, 20)})
    rows.sort(key=lambda x: -(x['holders'] or 0))
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r['kind'], {'n': 0, 'holders': 0, 'n_both': 0, 'h1': 0, 'h0': 0})
        k['n'] += 1
        if r['holders'] is not None: k['holders'] += r['holders']
        if r['holders_chg'] is not None: k['n_both'] += 1; k['h1'] += r['holders']; k['h0'] += r['holders_prev']
    for k in kinds.values():
        k['chg'] = k['h1'] - k['h0'] if k['n_both'] else None
        k['chg_pct'] = round((k['h1'] / k['h0'] - 1) * 100, 2) if k['h0'] else None
    by = {r['code']: r for r in rows}
    themes = []
    for t, codes in THEMES.items():
        mem = [by[c] for c in codes if c in by]
        themes.append({'name': t, 'codes': codes, 'rows': [{k: r[k] for k in ('code', 'name', 'close', 'ret20', 'holders', 'holders_chg', 'f20', 't20')} for r in mem],
                       'why': None if mem else ('台股目前沒有核能主題 ETF；美股鈾礦／核能 ETF 需第三方報價，未串接' if t == '核能' else '名單 ETF 本週無資料')})
    crypto = []
    try:
        X = json.load(open('data/xasset.json', encoding='utf-8'))['daily']
        for sid, nm in CRYPTO.items():
            o = (X.get(sid) or {}).get('obs') or []
            if len(o) > 30:
                last, p30 = o[-1], o[-31]
                crypto.append({'sid': sid, 'name': nm, 'date': last[0], 'v': last[1], 'chg30': round((last[1] / p30[1] - 1) * 100, 2), 'p30_date': p30[0],
                               'hi': max(x[1] for x in o), 'lo': min(x[1] for x in o), 'since': o[0][0]})
    except Exception as e: status.append(f'加密貨幣讀取失敗：{e}')
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'as_of': as_of, 'tdcc_week': fmt(w1), 'tdcc_prev_week': fmt(w0), 'grade': 'A',
           'source': '證交所 T86／MI_INDEX、櫃買中心三大法人與收盤行情（data/t86）；集保結算所股權分散表 opendata 1-5（data/tdcc，股東人數＝受益人數）',
           'method': '分類依名稱與代號後綴（L 槓桿、R 反向、B 債券、A 主動、名稱含高股息／高息／股息）；20 日漲跌＝收盤價對 20 個交易日前（未含配息）；外資、投信 5／20 日合計買賣超（張），任一日缺值即為 null；自營商含造市避險不納入',
           'missing': {'規模（資產淨值）': '尚未串接（投信投顧公會／各投信公告）', '折溢價': '尚未串接（證交所 ETF 即時淨值揭露非歷史檔）'},
           'status': status, 'themes': themes, 'crypto': crypto, 'crypto_src': 'FRED CBBTCUSD、CBETHUSD（Coinbase 報價，B 級第三方，經 data/xasset.json）', 'kinds': kinds, 'rows': rows}
    json.dump(out, open('data/etf.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(as_of, w1, w0, len(rows), {k: (v['n'], v['holders'], v['chg']) for k, v in kinds.items()})

if __name__ == '__main__': main()
