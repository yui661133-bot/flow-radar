"""資金星盤：台股上市大盤估值（自行彙總，C 類）
來源（證交所 OpenAPI，免費）：
  BWIBBU_ALL      個股本益比、殖利率、股價淨值比（當日）
  STOCK_DAY_ALL   個股收盤價（當日）
  t187ap03_L      上市公司已發行普通股數
彙總方法（市值加權，不使用個股本益比簡單平均）：
  大盤本益比   = Σ市值(本益比>0) ÷ Σ(市值 ÷ 本益比)        ← 虧損或本益比未計算的公司排除
  大盤股價淨值比 = Σ市值(淨值比>0) ÷ Σ(市值 ÷ 淨值比)
  大盤殖利率   = Σ(市值 × 殖利率) ÷ Σ市值（有殖利率資料者，0 為合法值）
  盈餘殖利率   = 1 ÷ 大盤本益比
  市值＝收盤價 × 目前已發行普通股數（股數為最新值，回溯歷史會有偏差，因此只做每日往後累積）
限制：與證交所月報公布的「大盤本益比」方法可能不同；排除虧損公司會使本益比偏低；僅上市普通股（代號 4 碼、非 00 開頭）。
輸出 data/valuation.json：rows = [日期, 本益比, 股價淨值比, 殖利率%, 盈餘殖利率%, 計入本益比家數, 樣本家數, 總市值(兆元)]
"""
import json, os, time, datetime as dt, urllib.request
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'}
OUT = 'data/valuation.json'


def jget(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as f:
                return json.loads(f.read().decode('utf-8'))
        except Exception:
            if k == 2: raise
            time.sleep(6 * (k + 1))


def num(x):
    try:
        v = float(str(x).replace(',', '').strip())
        return v
    except Exception: return None


def pick(r, *keys):
    for k in keys:
        if k in r: return r[k]
    for k in r:
        if any(x in k for x in keys): return r[k]
    return None


def roc_date(s):
    s = str(s or '').strip()
    if len(s) == 7 and s.isdigit(): return f'{int(s[:3]) + 1911}-{s[3:5]}-{s[5:]}'
    if len(s) == 8 and s.isdigit(): return f'{s[:4]}-{s[4:6]}-{s[6:]}'
    return None


def main():
    try: H = json.load(open(OUT, encoding='utf-8'))
    except Exception: H = {'rows': []}
    err = []
    try: bw = jget('https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL')
    except Exception as e: bw = []; err.append(f'BWIBBU_ALL {e}')
    try: px = jget('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL')
    except Exception as e: px = []; err.append(f'STOCK_DAY_ALL {e}')
    try: co = jget('https://openapi.twse.com.tw/v1/opendata/t187ap03_L')
    except Exception as e: co = []; err.append(f't187ap03_L {e}')
    date = None
    close = {}
    for r in px:
        c = str(pick(r, 'Code', '證券代號') or '').strip()
        close[c] = num(pick(r, 'ClosingPrice', '收盤價'))
        date = date or roc_date(pick(r, 'Date', '日期'))
    bdate = None
    for r in bw[:1]: bdate = roc_date(pick(r, 'Date', '日期'))
    shares = {}
    for r in co:
        c = str(pick(r, '公司代號') or '').strip()
        shares[c] = num(pick(r, '已發行普通股數或TDR原股發行股數', '已發行普通股數'))
    S = dict(mc=0.0, pe_mc=0.0, pe_e=0.0, pb_mc=0.0, pb_b=0.0, dy_mc=0.0, dy_w=0.0, n=0, n_pe=0)
    for r in bw:
        c = str(pick(r, 'Code', '證券代號') or '').strip()
        if len(c) != 4 or c.startswith('00'): continue
        p, sh = close.get(c), shares.get(c)
        if not p or not sh: continue
        mc = p * sh
        pe, pb, dy = num(pick(r, 'PEratio', '本益比')), num(pick(r, 'PBratio', '股價淨值比')), num(pick(r, 'DividendYield', '殖利率'))
        S['n'] += 1; S['mc'] += mc
        if pe and pe > 0: S['pe_mc'] += mc; S['pe_e'] += mc / pe; S['n_pe'] += 1
        if pb and pb > 0: S['pb_mc'] += mc; S['pb_b'] += mc / pb
        if dy is not None: S['dy_mc'] += mc; S['dy_w'] += mc * dy
    rows = {r[0]: r for r in H.get('rows', [])}
    d = bdate or date
    if d and S['n'] > 500 and S['pe_e'] > 0:
        pe = S['pe_mc'] / S['pe_e']
        rows[d] = [d, round(pe, 2), round(S['pb_mc'] / S['pb_b'], 3) if S['pb_b'] else None,
                   round(S['dy_w'] / S['dy_mc'], 3) if S['dy_mc'] else None, round(100 / pe, 3),
                   S['n_pe'], S['n'], round(S['mc'] / 1e12, 2)]
    elif not err:
        err.append(f'樣本不足：{S["n"]} 家（BWIBBU {len(bw)}、收盤 {len(close)}、股數 {len(shares)}）')
    srt = sorted(rows)
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'status': 'C',
           'fields': ['date', 'pe', 'pb', 'dividend_yield_pct', 'earnings_yield_pct', 'n_pe', 'n', 'mcap_trillion'],
           'method': '市值加權彙總：本益比＝Σ市值÷Σ(市值÷本益比)，排除本益比未計算（虧損）公司；淨值比同法；殖利率以市值加權；市值＝收盤價×目前已發行普通股數',
           'limits': ['自行彙總，可能與證交所月報公布的大盤本益比不同', '排除虧損公司會使本益比偏低', '股數採最新值，因此只做每日往後累積、不回溯歷史', '僅上市普通股'],
           'source': '證交所 OpenAPI BWIBBU_ALL、STOCK_DAY_ALL、t187ap03_L',
           'range': [srt[0], srt[-1]] if srt else None, 'n': len(srt), 'err': err,
           'rows': [rows[k] for k in srt]}
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print('valuation', d, rows.get(d), err)


if __name__ == '__main__':
    main()
