"""ETF 與代表性資產的日價格歷史（研究助理：ETF 工具箱、HRP 組合用）

來源：Yahoo Finance 還原收盤價（adjclose，含配息與分割調整；第三方，B 級）。
理由：證交所日成交資料未做除權息與分割還原（例如 0050 於 2025 年 1 拆 4），直接算報酬會失真；
       還原價才能正確計算含息報酬、波動與相關係數。每檔同時存原始收盤價，方便對照證交所。
輸出 data/px.json：{dates:[...], s:{代號:{n 名稱, cat 類別, a 還原價序列, c 原始收盤序列}}}，最多 5 年。
抓不到的標的寫入 status，保留舊資料，不補值。
"""
import json, os, time, urllib.request, urllib.parse, ssl, datetime as dt

OUT = 'data/px.json'
UA = {'User-Agent': 'Mozilla/5.0'}
# (代號, Yahoo 代碼, 類別)：類別是研究分類，名稱以 Yahoo 回傳為準
U = [
    ('0050', '0050.TW', '市值型'), ('006208', '006208.TW', '市值型'),
    ('0056', '0056.TW', '高股息'), ('00878', '00878.TW', '高股息'), ('00919', '00919.TW', '高股息'),
    ('00713', '00713.TW', '低波動／高息低波'), ('00692', '00692.TW', '公司治理'), ('00850', '00850.TW', 'ESG'),
    ('0052', '0052.TW', '科技'), ('00881', '00881.TW', '科技主題'),
    ('00646', '00646.TW', '美股市值'), ('00662', '00662.TW', '美股科技'),
    ('00679B', '00679B.TWO', '美債長天期'), ('00687B', '00687B.TWO', '美債長天期'),
    ('00635U', '00635U.TW', '黃金'),
    ('2330', '2330.TW', '個股'), ('2317', '2317.TW', '個股'), ('2454', '2454.TW', '個股'), ('2882', '2882.TW', '個股'), ('2412', '2412.TW', '個股'),
]


def yahoo(sym):
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/' + urllib.parse.quote(sym) + '?range=5y&interval=1d&events=div,split'
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30, context=ssl.create_default_context()) as r:
                j = json.loads(r.read())
            break
        except Exception as e:
            last = e; time.sleep(3 + 3 * i)
    else:
        raise last
    r = j['chart']['result'][0]; off = r['meta'].get('gmtoffset', 28800)
    q = r['indicators']['quote'][0]['close']; adj = (r['indicators'].get('adjclose') or [{}])[0].get('adjclose') or q
    name = r['meta'].get('longName') or r['meta'].get('shortName') or sym
    out = {}
    for ts, c, a in zip(r['timestamp'], q, adj):
        if c is None or a is None: continue
        out[dt.datetime.utcfromtimestamp(ts + off).date().isoformat()] = (round(a, 4), round(c, 4))
    # 盤中未收盤的當天不採用
    today = (dt.datetime.utcnow() + dt.timedelta(seconds=off)).date().isoformat()
    if r['meta'].get('currentTradingPeriod', {}).get('regular', {}).get('end', 0) > time.time(): out.pop(today, None)
    return name, out


def zh_names(st):
    N = {}
    for url, kc, kn in (('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL', 'Code', 'Name'),
                        ('https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes', 'SecuritiesCompanyCode', 'CompanyName')):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60, context=ssl.create_default_context()) as r:
                for x in json.loads(r.read()): N[str(x.get(kc, '')).strip()] = str(x.get(kn, '')).strip()
        except Exception as e: st.append(f'中文名稱失敗：{e}')
    return N


def fix_splits(code, m, st):
    """台股單日漲跌幅上限 10%，單日變動超過 40% 視為分割或合併未還原：把之前的價格乘上比例。"""
    ds = sorted(m); fac = 1.0; adj = {}
    for i in range(len(ds) - 1, -1, -1):
        d = ds[i]; a, c = m[d]
        adj[d] = (round(a * fac, 4), c)
        if i > 0:
            prev = m[ds[i - 1]][0]
            if prev and abs(a / prev - 1) > .4:
                fac *= a / prev; st.append(f'{code} {d} 偵測到分割（{prev}→{a}），之前價格乘 {a / prev:.4f}')
    return adj


def main():
    st = []; S = {}; ZH = zh_names(st)
    old = {}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding='utf-8'))
        except Exception: old = {}
    for code, sym, cat in U:
        try:
            name, m = yahoo(sym); m = fix_splits(code, m, st); S[code] = (ZH.get(code) or name, cat, m); st.append(f'{code} {len(m)} 日')
        except Exception as e:
            st.append(f'{code} 失敗：{e}')
            o = (old.get('s') or {}).get(code)
            if o: S[code] = (o['n'], cat, {d: (a, c) for d, a, c in zip(old['dates'], o['a'], o['c']) if a is not None})
        time.sleep(1)
    dates = sorted(set(d for _, _, m in S.values() for d in m))
    dates = [d for d in dates if sum(1 for _, _, m in S.values() if d in m) >= max(3, len(S) // 3)]  # 只留多數標的有交易的日子
    s = {c: {'n': n, 'cat': cat, 'a': [m[d][0] if d in m else None for d in dates], 'c': [m[d][1] if d in m else None for d in dates]} for c, (n, cat, m) in S.items()}
    out = {'generated_at': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes'), 'grade': 'B',
           'source': 'Yahoo Finance 還原收盤價（含息、分割調整）', 'note': '類別為研究分類；名稱以來源為準；空值代表該日無交易或尚未上市',
           'dates': dates, 's': s, 'status': st}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(st)); print('dates', len(dates), dates[:1], dates[-1:])


if __name__ == '__main__':
    main()
