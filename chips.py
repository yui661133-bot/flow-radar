"""資金星盤：台指期籌碼歷史（TAIFEX 官方下載檔，免費）
每月一檔 data/chips/YYYY-MM.json，每次執行補當月與上月，並往回補最多 BACKFILL 個缺漏月份（最早到 2015-01）。
欄位：
  tx_f / tx_t / tx_d  臺股期貨 外資、投信、自營 未平倉 [多, 空, 淨]（口）
  mtx / tmf           小台、微台：三大法人未平倉多空合計與全市場未平倉 → 非三大法人淨部位（估算）與比率
  opt_f               臺指選擇權 外資 CALL / PUT 未平倉 [買, 賣, 淨]（口）與契約金額淨額（千元）
  pc                  P/C 比：[成交量比 %, 未平倉比 %]
  big                 臺股期貨全部月份 前五大／前十大交易人 [買, 賣]，全市場未平倉（全部交易人）
"""
import csv, io, json, os, time, datetime as dt, urllib.request, urllib.parse
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'}
BACKFILL = int(os.environ.get('CHIPS_BACKFILL', '18')); LOG = []

def down(url, p):
    for k in range(4):  # 期交所偶爾回 520／逾時：退避重試
        try:
            r = urllib.request.Request(url, data=urllib.parse.urlencode(p).encode(), headers=UA)
            with urllib.request.urlopen(r, timeout=60) as f: b = f.read()
            break
        except Exception:
            if k == 3: raise
            time.sleep(8 * (k + 1))
    for enc in ('utf-8', 'cp950'):
        try: t = b.decode(enc); break
        except Exception: continue
    else: t = b.decode('utf-8', 'ignore')
    rows = list(csv.reader(io.StringIO(t)))
    if not rows or len(rows[0]) < 3: return []
    h = [x.strip() for x in rows[0]]
    return [dict(zip(h, [c.strip() for c in r])) for r in rows[1:] if len(r) >= len(h) - 1]

def n(x):
    try: return float(str(x).replace(',', ''))
    except Exception: return None

def month(y, m):
    a = dt.date(y, m, 1); b = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    if b > NOW.date(): b = NOW.date()
    p = {'queryStartDate': f'{a:%Y/%m/%d}', 'queryEndDate': f'{b:%Y/%m/%d}'}
    D = {}; miss = []
    day = lambda d: D.setdefault(d.replace('/', '-'), {})
    try:
        R = down('https://www.taifex.com.tw/cht/3/futContractsDateDown', dict(p, commodityId=''))
        if R and not any('外資' in (r.get('身份別') or r.get('身分別') or '') for r in R): LOG.append(f'{y}-{m} 三大法人欄位：{list(R[0].items())[:4]}')
        if not R: LOG.append(f'{y}-{m} 三大法人：空檔')
        for r in R:
            nm, who, d = r.get('商品名稱'), r.get('身份別') or r.get('身分別'), r.get('日期')
            L, S = n(r.get('多方未平倉口數')), n(r.get('空方未平倉口數'))
            if L is None: continue
            if nm == '臺股期貨':
                k = 'tx_f' if '外資' in (who or '') else 'tx_t' if '投信' in (who or '') else 'tx_d' if '自營' in (who or '') else None
                if k: day(d)[k] = [L, S, L - S]
            elif nm in ('小型臺指期貨', '微型臺指期貨'):
                o = day(d).setdefault('mtx' if nm.startswith('小型') else 'tmf', {'L': 0, 'S': 0}); o['L'] += L; o['S'] += S; o['inst'] = 1
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 三大法人期貨：{e}'); miss.append(f'三大法人期貨')
    for cid, key in (('MTX', 'mtx'), ('TMF', 'tmf')):
        try:
            oi = {}
            for r in down('https://www.taifex.com.tw/cht/3/futDataDown', dict(p, down_type='1', commodity_id=cid)):
                if r.get('交易時段') != '一般' or '/' in r.get('到期月份(週別)', ''): continue
                v = n(r.get('未沖銷契約數'))
                if v is not None: oi[r['交易日期']] = oi.get(r['交易日期'], 0) + v
            for d, v in oi.items():
                o = day(d).setdefault(key, {'L': 0, 'S': 0}); o['OI'] = v
            time.sleep(3)
        except Exception as e: LOG.append(f'{y}-{m} {cid} 行情：{e}'); miss.append(f'{cid} 行情')
    try:
        for r in down('https://www.taifex.com.tw/cht/3/callsAndPutsDateDown', dict(p, commodityId='TXO')):
            if '外資' not in (r.get('身份別') or r.get('身分別') or ''): continue
            cp = 'c' if r.get('買賣權別', '').upper().startswith('C') else 'p'
            B, S, V = n(r.get('買方未平倉口數')), n(r.get('賣方未平倉口數')), n(r.get('未平倉契約金額買賣淨額(千元)'))
            day(r['日期']).setdefault('opt_f', {})[cp] = [B, S, (B or 0) - (S or 0), V]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 選擇權法人：{e}'); miss.append(f'選擇權法人')
    try:
        for r in down('https://www.taifex.com.tw/cht/3/pcRatioDown', p):
            day(r['日期'])['pc'] = [n(r.get('買賣權成交量比率%')), n(r.get('買賣權未平倉量比率%'))]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} P/C：{e}'); miss.append(f'P/C')
    try:
        for r in down('https://www.taifex.com.tw/cht/3/largeTraderFutDown', p):
            if r.get('商品(契約)', '').strip() != 'TX' or r.get('到期月份(週別)', '').strip() not in ('999999', '999912') or r.get('交易人類別', '').strip() != '0': continue
            day(r['日期'])['big'] = [n(r['前五大交易人買方']), n(r['前五大交易人賣方']), n(r['前十大交易人買方']), n(r['前十大交易人賣方']), n(r['全市場未沖銷部位數'])]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 大額交易人：{e}'); miss.append(f'大額交易人')
    for d, v in D.items():
        for k in ('mtx', 'tmf'):
            o = v.get(k)
            if o and o.get('OI') and o.get('inst'):
                net = o['S'] - o['L']  # 非三大法人淨部位 = −(法人多 − 法人空)
                v[k] = {'inst_net': o['L'] - o['S'], 'oi': o['OI'], 'retail_net': net, 'ratio': round(net / o['OI'] * 100, 2)}
            elif o: v[k] = {'inst_net': o['L'] - o['S'] if o.get('inst') else None, 'oi': o.get('OI'), 'retail_net': None, 'ratio': None}
    out = dict(sorted(D.items()))
    if miss and out: out['_miss'] = miss
    return out

def main():
    os.makedirs('data/chips', exist_ok=True)
    y, m = NOW.year, NOW.month; months = []
    for _ in range((y - 2015) * 12 + m):
        months.append((y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    done = 0
    for i, (y, m) in enumerate(months):
        f = f'data/chips/{y}-{m:02d}.json'
        if i >= 2 and os.path.exists(f):
            try: ok = '_miss' not in json.load(open(f, encoding='utf-8'))
            except Exception: ok = False
            if ok: continue
        if i >= 2:
            if done >= BACKFILL: continue
            done += 1
        D = month(y, m)
        if D: json.dump(D, open(f, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        elif i >= 2: LOG.append(f'{y}-{m:02d} 無資料')
    have = sorted(x[:7] for x in os.listdir('data/chips') if x[:4].isdigit())
    last = {}
    for k in have[-3:]: last.update({a: b for a, b in json.load(open(f'data/chips/{k}.json', encoding='utf-8')).items() if a != '_miss'})
    keys = sorted(last)[-60:]
    json.dump({'generated_at': NOW.isoformat(timespec='seconds'), 'months': have, 'latest': {k: last[k] for k in keys}, 'log': LOG,
               'source': 'TAIFEX 期貨交易所 下載專區（三大法人、期貨每日行情、P/C 比、大額交易人未沖銷部位）'},
              open('data/chips/index.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('months', len(have), 'log', LOG[:5])

if __name__ == '__main__':
    main()
