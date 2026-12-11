"""外資持股市值比（上市，月底）：
- 計算：證交所 MI_QFIIS（各股發行股數、全體外資及陸資持有股數）× MI_INDEX 同日收盤價
  外資持股比 = Σ(外資持有股數 × 收盤價) ÷ Σ(發行股數 × 收盤價)，排除 ETF（代號 00 開頭）；當日無成交（無收盤價）的個股不列入。
  屬計算衍生（C 級），用金管會證期局「外資持有股票占總市值比重」（月，A 級）重疊月份核對差距。
- 官方：讀 data/twhist.json 的 fsc_qfii_arch（金管會只公開最近幾期，twhist.py 累積存檔）。
輸出 data/qfii.json；每次最多 QFII_MAX 個請求，可分次回補；缺值不補 0，抓取失敗保留舊值並寫 status。"""
import json, os, time, datetime as dt
from fetch import get, NOW

OUT = 'data/qfii.json'; MAX = int(os.environ.get('QFII_MAX', '40')); START = (2015, 1)
LOG = []; N = 0


def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None


def load():
    try: return json.load(open(OUT, encoding='utf-8'))
    except Exception: return {}


def calc_at(d):
    """回傳該日計算結果；非交易日或資料未出回 None。"""
    global N
    N += 1
    q = json.loads(get(f'https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS?date={d:%Y%m%d}&selectType=ALLBUT0999&response=json', timeout=40))
    time.sleep(2.5)
    if q.get('stat') != 'OK' or not q.get('data'): return None
    N += 1
    p = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json', timeout=40))
    time.sleep(2.5)
    tb = [t for t in (p.get('tables') or []) if '收盤價' in (t.get('fields') or [])]
    if p.get('stat') != 'OK' or not tb: return None
    t = tb[0]; ci = t['fields'].index('收盤價'); px = {str(r[0]).strip(): num(r[ci]) for r in t['data']}
    f = q['fields']
    iss = f.index('發行股數'); hold = next(i for i, x in enumerate(f) if '全體外資' in x and '持有股數' in x)
    F = T = 0.0; n = miss = 0
    for r in q['data']:
        c = str(r[0]).strip()
        if c.startswith('00'): continue  # ETF
        pr, s, h = px.get(c), num(r[iss]), num(r[hold])
        if not pr or s is None or h is None: miss += 1; continue
        F += h * pr; T += s * pr; n += 1
    if n < 500 or T <= 0: return None
    return {'ratio': round(F / T * 100, 2), 'mv_foreign': round(F / 1e8), 'mv_total': round(T / 1e8), 'n': n, 'n_noprice': miss}


def month_end_try(y, m):
    last = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    if last > NOW.date(): last = NOW.date()
    for i in range(16):  # 農曆年假可能占掉整個月底（例：2025-01 最後交易日 1/22）
        d = last - dt.timedelta(days=i)
        if d.weekday() >= 5: continue
        if N + 2 > MAX: return 'budget'
        try: v = calc_at(d)
        except Exception as e: LOG.append(f'{d} {type(e).__name__} {str(e)[:80]}'); time.sleep(3); continue
        if v: v['date'] = d.isoformat(); return v
    return None


def main():
    o = load(); S = o.get('series') or {}; miss = set(o.get('miss') or [])
    cur = f'{NOW.year}-{NOW.month:02d}'
    yms = []; y, m = START
    while (y, m) <= (NOW.year, NOW.month):
        yms.append((y, m)); m += 1
        if m > 12: y, m = y + 1, 1
    for y, m in sorted(yms, reverse=True):  # 先補最近，再往回
        k = f'{y}-{m:02d}'
        if k != cur and (k in S and not S[k].get('partial') or k in miss): continue
        r = month_end_try(y, m)
        if r == 'budget': LOG.append('本次請求額度用完，下次續補'); break
        if r is None:
            if k != cur and (dt.date(y, m, 1) < NOW.date().replace(day=1)): miss.add(k)
            LOG.append(f'{k} 無資料'); continue
        r['partial'] = k == cur  # 當月尚未結束＝本月至今，下次執行會更新
        S[k] = r
    # 官方金管會（A 級）
    off = []
    try:
        T = json.load(open('data/twhist.json', encoding='utf-8')); A = {}
        for r in (T.get('fsc_qfii_arch') or []) + (T.get('fsc_qfii') or []): A[r['年月']] = r
        for ym in sorted(A):
            r = A[ym]
            off.append({'ym': f'{ym[:4]}-{ym[4:6]}', 'listed': num(r.get('全體外資上市比率')), 'otc': num(r.get('全體外資上櫃比率')), 'announced': r.get('公告日期')})
    except Exception as e: LOG.append(f'金管會官方讀取失敗：{e}')
    val = []
    for r in off:
        c = S.get(r['ym'])
        if c and r['listed'] is not None and not c.get('partial'):
            val.append({'ym': r['ym'], 'calc': c['ratio'], 'fsc': r['listed'], 'diff': round(c['ratio'] - r['listed'], 2)})
    ks = sorted(S)
    o.update({
        'generated_at': NOW.isoformat(timespec='seconds'),
        'as_of': S[ks[-1]]['date'] if ks else None,
        'grade': 'C',
        'source': '臺灣證券交易所 MI_QFIIS 外資及陸資投資持股統計、MI_INDEX 每日收盤行情（計算）；金管會證期局 外資持有股票占總市值比重（官方月資料，核對用）',
        'url': 'https://www.twse.com.tw/zh/trading/foreign/mi-qfiis.html',
        'formula': 'Σ(全體外資及陸資持有股數×收盤價) ÷ Σ(發行股數×收盤價)；上市普通股、排除 ETF；無收盤價個股不列入',
        'status': (['OK'] if ks else ['尚無資料']) + LOG[-20:],
        'series': {k: S[k] for k in ks}, 'miss': sorted(miss),
        'range': [ks[0], ks[-1]] if ks else None,
        'official': off, 'validation': val,
        'max_abs_diff': max((abs(v['diff']) for v in val), default=None),
    })
    tmp = OUT + '.tmp'; json.dump(o, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, OUT)
    print('requests', N, 'months', len(ks), 'validation', val[-3:], LOG[-5:])


if __name__ == '__main__': main()
