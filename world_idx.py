"""首頁地球：各國主要股價指數當天收盤與漲跌幅。
台灣用證交所官方（data/taiex_hist.json）；其他市場用 Yahoo Finance 公開圖表資料（第三方，B 類），失敗改用 Stooq。
只記錄已收盤的交易日；缺值不補 0。輸出 data/world_idx.json"""
import json, csv, io, datetime as dt, time, urllib.parse
from fetch import get, NOW
M = [  # 名稱（對應地圖節點）, 指數名稱, Yahoo 代碼, Stooq 代碼, 緯度, 經度, 標籤位置
    ('美國', 'S&P 500', '^GSPC', '^spx', 40.7, -74, 't'), ('加拿大', 'S&P/TSX', '^GSPTSE', '^tsx', 43.65, -79.4, 'l'),
    ('巴西', 'Bovespa', '^BVSP', '^bvp', -23.5, -46.6, 'b'), ('英國', 'FTSE 100', '^FTSE', '^ftm', 51.5, -.1, 'l'),
    ('歐洲', 'Euro Stoxx 50', '^STOXX50E', '^stx', None, None, ''), ('德國', 'DAX', '^GDAXI', '^dax', 50.1, 8.7, 't'), ('法國', 'CAC 40', '^FCHI', '^cac', 48.85, 2.35, 'b'), ('瑞士', 'SMI', '^SSMI', '^smi', 46.9, 7.4, 'b'),
    ('日本', '日經 225', '^N225', '^nkx', 35.7, 139.7, 'r'), ('韓國', 'KOSPI', '^KS11', '^kospi', 37.5, 127, 't'),
    ('中國', '上證綜指', '000001.SS', '^shc', 39.9, 116.4, 'l'), ('香港', '恒生指數', '^HSI', '^hsi', 22.3, 114.2, 'l'),
    ('印度', 'Sensex', '^BSESN', '^sens', 19, 72.8, 'b'), ('新加坡', '海峽時報指數', '^STI', '^sti', 1.3, 103.8, 'r'),
    ('澳洲', 'S&P/ASX 200', '^AXJO', '^aor', -33.9, 151.2, 'b'),
    ('紐西蘭', 'S&P/NZX 50', '^NZ50', '^nz50', -36.85, 174.76, 'r'), ('菲律賓', 'PSEi', 'PSEI.PS', '^psei', 14.6, 121, 'r'), ('土耳其', 'BIST 100', 'XU100.IS', '^xu100', 41.0, 29.0, 'b'),
    ('印尼', '雅加達綜合指數', '^JKSE', '^jci', -6.2, 106.8, 'b'), ('越南', '越南 ETF（VNM，美國掛牌；越南指數無免費來源）', 'VNM', 'vnm.us', 10.8, 106.7, 'r'),
    ('新興市場', 'MSCI 新興市場 ETF（EEM）', 'EEM', 'eem.us', None, None, ''),
    ('小那斯達克', '微型那斯達克 100 期貨（CME MNQ，連續近月；備援 NQ）', ['MNQ=F', 'NQ=F'], 'nq.f', None, None, '')]
LOG = []

def yahoo(code):
    j = json.loads(get('https://query1.finance.yahoo.com/v8/finance/chart/' + urllib.parse.quote(code) + '?range=6mo&interval=1d', timeout=20))
    r = j['chart']['result'][0]; off = r['meta'].get('gmtoffset', 0); q = r['indicators']['quote'][0]['close']
    rows = [(dt.datetime.utcfromtimestamp(ts + off).date().isoformat(), c) for ts, c in zip(r['timestamp'], q) if c is not None]
    # 盤中未收盤的當天不採用：最後一筆若是今天且市場狀態為交易中則剔除
    if r['meta'].get('currentTradingPeriod', {}).get('regular', {}).get('end', 0) > time.time() and rows and rows[-1][0] == (dt.datetime.utcnow() + dt.timedelta(seconds=off)).date().isoformat():
        rows = rows[:-1]
    return rows, 'Yahoo Finance'

def stooq(code):
    txt = get(f'https://stooq.com/q/d/l/?s={urllib.parse.quote(code)}&i=d', timeout=20)
    rows = [(r['Date'], float(r['Close'])) for r in csv.DictReader(io.StringIO(txt)) if r.get('Close') not in (None, '', 'N/D')]
    return rows[-130:], 'Stooq'

def main():
    out = {}
    for name, idx, y, s, lat, lon, a in M:
        rows, src = None, None
        ys = y if isinstance(y, list) else [y]
        for fn, code in [(yahoo, c) for c in ys] + [(stooq, s)]:
            try:
                rows, src = fn(code)
                if len(rows) >= 2: break
            except Exception as e: LOG.append(f'{name} {fn.__name__} 失敗：{e}')
            rows = None; time.sleep(1)
        if not rows: continue
        (d0, c0), (d1, c1) = rows[-2], rows[-1]
        out[name] = {'idx': idx, 'close': round(c1, 2), 'prev': round(c0, 2), 'pct': round((c1 / c0 - 1) * 100, 2), 'date': d1, 'prev_date': d0,
                     'src': src, 'cls': 'B', 'lat': lat, 'lon': lon, 'a': a, 'obs': [[x[0], round(x[1], 2)] for x in rows[-60:]]}
        time.sleep(0.5)
    try:  # 台灣：證交所官方
        H = json.load(open('data/taiex_hist.json', encoding='utf-8')); R = [r for r in H['rows'] if r[4] is not None][-61:]
        (d0, *_, c0, _v0), (d1, *_, c1, _v1) = R[-2], R[-1]
        out['台灣'] = {'idx': '加權指數', 'close': c1, 'prev': c0, 'pct': round((c1 / c0 - 1) * 100, 2), 'date': d1, 'prev_date': d0,
                      'src': '證交所', 'cls': 'A', 'lat': 25.03, 'lon': 121.5, 'a': 'b', 'obs': [[r[0], r[4]] for r in R[-60:]]}
    except Exception as e: LOG.append(f'台灣失敗：{e}')
    json.dump({'generated_at': NOW.isoformat(timespec='seconds'), 'markets': out, 'log': LOG,
               'note': '各市場最近一個已收盤交易日；台灣為證交所官方，其他為 Yahoo Finance／Stooq 公開資料（第三方）。漲跌幅＝收盤相對前一交易日收盤，價格指數不含股利。'},
              open('data/world_idx.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(len(out), 'markets', LOG)

if __name__ == '__main__': main()
