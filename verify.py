"""資金星盤：官方數據抽樣核對（第七輪 04）
對最近 5 個有效交易日，把網站資料檔的數值與官方原始端點重新抓取的數值逐一比較。
輸出 data/verify.json 與 docs/DATA_VERIFY.md：網站值｜官方值｜差異｜允許誤差｜原因｜是否通過。
核對項目：
  V1 加權指數收盤          taiex_hist.json      vs 證交所 MI_5MINS_HIST 收盤
  V2 加權指數成交金額(億)   taiex_hist.json      vs 證交所 FMTQIK 成交金額
  V3 外資現貨買賣超(上市)   data/t86 估算加總     vs 證交所 BFI82U 官方金額（估算值，允許誤差較大）
  V4 外資台指期淨未平倉     chips 月檔 tx_f[2]    vs 期交所三大法人（當日下載）
  V5 前十大交易人淨部位     chips 月檔 big        vs 期交所大額交易人（全部月份）
  V6 融資餘額(億元)         market.json（最新日） vs 證交所 MI_MARGN 融資金額
  V7 外資官方總額(上市)     flows.json bfi82u     vs 證交所 BFI82U 重新抓取（v35）
V3 為估算參考（gate=false），不影響網站是否暫停判讀。
"""
import csv, io, json, os, time, datetime as dt, urllib.request, urllib.parse
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (compatible; flow-radar-verify/1.0)'}


def get(url, data=None):
    for k in range(3):
        try:
            r = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers=UA)
            with urllib.request.urlopen(r, timeout=40) as f: return f.read()
        except Exception:
            if k == 2: raise
            time.sleep(5)


def jget(url): return json.loads(get(url).decode('utf-8'))
def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None
def load(p):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return None


def taifex_csv(url, day):
    b = get(url, {'queryStartDate': day.replace('-', '/'), 'queryEndDate': day.replace('-', '/'), 'commodityId': ''})
    for enc in ('utf-8', 'cp950'):
        try: t = b.decode(enc); break
        except Exception: continue
    rows = list(csv.reader(io.StringIO(t)))
    h = [x.strip() for x in rows[0]] if rows else []
    return [dict(zip(h, [c.strip() for c in r])) for r in rows[1:] if len(r) >= len(h) - 1]


def main():
    th = load('data/taiex_hist.json') or {}
    rows = {r[0]: r for r in th.get('rows', [])}
    days = sorted(rows)[-5:]
    out = []
    def rec(item, day, site, off, tol, why='', gate=True):
        # gate=False：估算值與官方的差距只是參考（例如 V3），不影響「是否暫停判讀」
        diff = None if site is None or off is None else round(site - off, 4)
        ok = None if diff is None else abs(diff) <= tol
        out.append({'item': item, 'date': day, 'site': site, 'official': off, 'diff': diff, 'tol': tol, 'pass': ok, 'note': why, 'gate': gate})
    fl = load('data/flows.json') or {}
    bfi_site = {r['d']: r for r in ((fl.get('bfi82u') or {}).get('rows') or [])}
    chips = {}
    for d in days:
        m = d[:7]
        if m not in chips: chips[m] = load(f'data/chips/{m}.json') or {}
    for d in days:
        ymd = d.replace('-', '')
        # V1 V2
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={ymd}&response=json')
            c = None
            for r in j.get('data') or []:
                a = r[0].split('/'); rd = f'{int(a[0]) + 1911}-{int(a[1]):02d}-{int(a[2]):02d}'
                if rd == d: c = num(r[4])
            rec('V1 加權指數收盤（點）', d, rows[d][4], c, 0.01)
        except Exception as e: rec('V1 加權指數收盤（點）', d, rows[d][4], None, 0.01, f'官方抓取失敗：{e}')
        time.sleep(3)
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={ymd}&response=json')
            v = None; iv = [i for i, x in enumerate(j['fields']) if '成交金額' in x][0]
            for r in j.get('data') or []:
                a = r[0].split('/'); rd = f'{int(a[0]) + 1911}-{int(a[1]):02d}-{int(a[2]):02d}'
                if rd == d: v = round(num(r[iv]) / 1e8, 2)
            rec('V2 成交金額（億元）', d, rows[d][5], v, 0.01)
        except Exception as e: rec('V2 成交金額（億元）', d, rows[d][5], None, 0.01, f'官方抓取失敗：{e}')
        time.sleep(3)
        # V3 外資（上市、不含外資自營商）：估算 vs 官方
        t86 = load(f'data/t86/{d}.json') or {}
        tw = t86.get('twse') or {}
        est = None
        if tw:
            vals = [v[1] * v[4] / 1e8 for v in tw.values() if v[1] is not None and v[4] is not None]
            est = round(sum(vals), 2) if vals else None
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={ymd}&response=json')
            off = None
            for r in j.get('data') or []:
                if '外資及陸資' in r[0] and '不含' in r[0]: off = round(num(r[3]) / 1e8, 2)
            rec('V3 外資現貨買賣超・上市（億元）', d, est, off, max(5.0, abs(off or 0) * 0.08),
                '估算參考：網站產業估算值為「個股買賣超股數 × 當日收盤價」，官方為實際成交金額；不影響判讀', gate=False)
            # V7 網站顯示的官方總額（flows.json bfi82u，外資＝不含外資自營商＋外資自營商）vs 重新抓取的官方值
            offf = None
            for r in j.get('data') or []:
                if r[0].strip().startswith('外資'): offf = (offf or 0) + num(r[3])
            sv = (bfi_site.get(d) or {}).get('f')
            rec('V7 外資買賣超官方總額・上市（億元）', d, sv, None if offf is None else round(offf / 1e8, 2), 0.01,
                '' if sv is not None else '網站沒有這一天的官方值')
        except Exception as e:
            rec('V3 外資現貨買賣超・上市（億元）', d, est, None, 5, f'官方抓取失敗：{e}', gate=False)
            rec('V7 外資買賣超官方總額・上市（億元）', d, (bfi_site.get(d) or {}).get('f'), None, 0.01, f'官方抓取失敗：{e}')
        time.sleep(3)
        # V4 V5 期交所
        cd = chips.get(d[:7], {}).get(d) or {}
        try:
            R = taifex_csv('https://www.taifex.com.tw/cht/3/futContractsDateDown', d)
            off = None
            for r in R:
                if r.get('商品名稱') == '臺股期貨' and '外資' in (r.get('身份別') or r.get('身分別') or ''):
                    off = num(r.get('多方未平倉口數')) - num(r.get('空方未平倉口數'))
            rec('V4 外資台指期淨未平倉（口）', d, (cd.get('tx_f') or [None] * 3)[2], off, 0)
        except Exception as e: rec('V4 外資台指期淨未平倉（口）', d, (cd.get('tx_f') or [None] * 3)[2], None, 0, f'官方抓取失敗：{e}')
        time.sleep(3)
        try:
            R = taifex_csv('https://www.taifex.com.tw/cht/3/largeTraderFutDown', d)
            off = None
            for r in R:
                if r.get('商品(契約)', '').strip() == 'TX' and r.get('到期月份(週別)', '').strip() == '999999' and r.get('交易人類別', '').strip() == '0':
                    off = num(r['前十大交易人買方']) - num(r['前十大交易人賣方'])
            b = cd.get('big')
            rec('V5 前十大交易人淨部位・全部月份（口）', d, (b[2] - b[3]) if b and b[2] is not None and b[3] is not None else None, off, 0)
        except Exception as e: rec('V5 前十大交易人淨部位・全部月份（口）', d, None, None, 0, f'官方抓取失敗：{e}')
        time.sleep(3)
    # V6 融資（market.json 只存最新一日）
    mk = load('data/market.json') or {}
    mg = mk.get('margin') or {}
    md = mg.get('date')
    if md:
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={md}&selectType=MS&response=json')
            off = None
            for t in j.get('tables') or []:
                for r in t.get('data') or []:
                    if '融資金額' in r[0]: off = round(num(r[5]) * 1000 / 1e8, 1)
            rec('V6 融資餘額（億元）', f'{md[:4]}-{md[4:6]}-{md[6:]}', mg.get('margin_amt'), off, 0.1)
        except Exception as e: rec('V6 融資餘額（億元）', md, mg.get('margin_amt'), None, 0.1, f'官方抓取失敗：{e}')
    n_ok = sum(1 for x in out if x['pass']); n_bad = sum(1 for x in out if x['pass'] is False); n_na = sum(1 for x in out if x['pass'] is None)
    G = [x for x in out if x.get('gate', True)]
    g_bad = [x for x in G if x['pass'] is False]
    res = {'generated_at': NOW.isoformat(timespec='seconds'), 'days': days, 'pass': n_ok, 'fail': n_bad, 'unverified': n_na,
           'gate': {'checked': sum(1 for x in G if x['pass'] is not None), 'pass': sum(1 for x in G if x['pass']), 'fail': len(g_bad),
                    'unverified': sum(1 for x in G if x['pass'] is None), 'latest_day': days[-1] if days else None,
                    'blocked': bool(g_bad), 'failed_items': sorted({x['item'] for x in g_bad})},
           'rule': '核對項目（gate=true）任一未通過 → 網站暫停市場結論；估算參考（gate=false）只顯示差距', 'rows': out}
    json.dump(res, open('data/verify.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    L = [f'# 官方數據抽樣核對（{NOW:%Y-%m-%d %H:%M} 台北）', '', f'最近 5 個有效交易日：{", ".join(days)}｜通過 {n_ok}、未通過 {n_bad}、無法核對 {n_na}', '',
         '| 項目 | 日期 | 網站值 | 官方值 | 差異 | 允許誤差 | 結果 | 說明 |', '|---|---|---:|---:|---:|---:|---|---|']
    for x in out:
        L.append(f"| {x['item']} | {x['date']} | {x['site'] if x['site'] is not None else '—'} | {x['official'] if x['official'] is not None else '—'} | {x['diff'] if x['diff'] is not None else '—'} | {x['tol']} | {'通過' if x['pass'] else '未通過' if x['pass'] is False else '無法核對'} | {x['note']} |")
    os.makedirs('docs', exist_ok=True)
    open('docs/DATA_VERIFY.md', 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('verify', n_ok, n_bad, n_na)


if __name__ == '__main__':
    main()
