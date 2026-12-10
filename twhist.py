"""台股月資料歷史（市場鐘擺、巴菲特指標用）：
- margin：上市融資金額月底餘額（證交所 MI_MARGN，2001 起，億元）
- pe_med：上市個股本益比中位數（證交所 BWIBBU_d 月底，2005-09 起；虧損股無本益比不列入）
- fsc_ratio：上市總市值占 GDP（金管會證期局 t33 年資料；t24 月資料）、上市本益比（t24 月）
輸出 data/twhist.json；每次最多 TWH_MAX 個請求，可分次回補。缺值不補 0。"""
import json, os, re, csv, io, time, statistics, datetime as dt
from fetch import get, NOW
OUT = 'data/twhist.json'; MAX = int(os.environ.get('TWH_MAX', '40')); LOG = []; N = 0

def load():
    try: return json.load(open(OUT, encoding='utf-8'))
    except Exception: return {}

def merge_remote(o):
    import subprocess
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], timeout=60, check=False)
        r = subprocess.run(['git', 'show', 'origin/main:' + OUT], capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            rem = json.loads(r.stdout)
            for k in ('margin', 'pe_med'):
                for kk, v in (rem.get(k) or {}).items(): o.setdefault(k, {}).setdefault(kk, v)
                o[k + '_miss'] = sorted(set(o.get(k + '_miss', [])) | set(rem.get(k + '_miss', [])))
            for ak in ('fsc_t24_arch', 'fsc_qfii_arch', 'fsc_t17_arch'):
                A = {r['年月']: r for r in rem.get(ak) or []}
                for r in o.get(ak) or []: A[r['年月']] = r
                if A: o[ak] = [A[k] for k in sorted(A)]
    except Exception as e: LOG.append(f'merge {e}')

def save(o):
    o['generated_at'] = NOW.isoformat(timespec='seconds'); o['log'] = LOG[-30:]
    for k in ('margin', 'pe_med'):
        d = o.get(k) or {}; ks = sorted(d); o[k + '_range'] = [ks[0], ks[-1]] if ks else None
    tmp = OUT + '.tmp'; json.dump(o, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, OUT)

def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None

def months(start):
    y, m = start; cur = (NOW.year, NOW.month)
    while (y, m) <= cur:
        yield y, m; m += 1
        if m > 12: y, m = y + 1, 1

def month_end_try(y, m, fn):
    """從月底往前找最近的交易日（最多 8 天）"""
    global N
    last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    if last > NOW.date(): last = NOW.date()
    for i in range(9):
        d = last - dt.timedelta(days=i)
        if d.weekday() >= 5: continue
        if N >= MAX: return 'budget'
        N += 1
        try: v = fn(d)
        except Exception as e: LOG.append(f'{fn.__name__} {d} {e}'); time.sleep(1); continue
        time.sleep(0.6)
        if v is not None: return (d.isoformat(), v)
    return None

def margin_at(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d:%Y%m%d}&selectType=MS&response=json', timeout=25))
    if j.get('stat') != 'OK': return None
    for t in j.get('tables') or []:
        f = t.get('fields') or []
        if '今日餘額' in f:
            for r in t.get('data') or []:
                if str(r[0]).startswith('融資金額'): v = num(r[f.index('今日餘額')]); return None if v is None else round(v / 1e5, 2)
    return None

def pe_at(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={d:%Y%m%d}&selectType=ALL&response=json', timeout=30))
    if j.get('stat') != 'OK' or not j.get('data'): return None
    f = j['fields']; pi = next(i for i, x in enumerate(f) if '本益比' in x)
    pb = next((i for i, x in enumerate(f) if '淨值比' in x), None)
    pes = [v for v in (num(r[pi]) for r in j['data']) if v and 0 < v < 1000]
    pbs = [v for v in (num(r[pb]) for r in j['data']) if v and 0 < v < 100] if pb is not None else []
    if len(pes) < 100: return None
    return [round(statistics.median(pes), 2), round(statistics.median(pbs), 3) if pbs else None, len(pes)]

def backfill(o, key, fn, start):
    d = o.setdefault(key, {}); miss = o.setdefault(key + '_miss', [])
    cur = f'{NOW.year}-{NOW.month:02d}'
    for y, m in sorted(months(start), reverse=True):
        k = f'{y}-{m:02d}'
        if (k in d and k != cur) or (k in miss and k != cur): continue
        r = month_end_try(y, m, fn)
        if r == 'budget': return
        if r is None: miss.append(k); continue
        d[k] = [r[0]] + (r[1] if isinstance(r[1], list) else [r[1]])
        if N % 20 == 0: save(o)

def fsc(o):
    for ds, key in (('103952', 'fsc_t33'), ('104039', 'fsc_t24'), ('129360', 'fsc_qfii'), ('104026', 'fsc_t17')):
        try:
            txt = get(f'https://stat.fsc.gov.tw/api/v1/public/datasets/{ds}/export', timeout=30)
            rows = list(csv.DictReader(io.StringIO(txt)))
            if rows:
                o[key] = rows; LOG.append(f'金管會 {ds}：{len(rows)} 列')
                if key in ('fsc_t24', 'fsc_qfii', 'fsc_t17') and rows and '年月' in rows[0]:  # 月資料只公開最近幾期：累積存檔，新公告覆蓋同月
                    A = {r['年月']: r for r in o.get(key + '_arch') or []}
                    for r in rows: A[r['年月']] = r
                    o[key + '_arch'] = [A[k] for k in sorted(A)]
        except Exception as e: LOG.append(f'金管會 {ds} 失敗：{e}')

def main():
    o = load(); fsc(o)
    o['src'] = {'margin': 'TWSE MI_MARGN 融資金額今日餘額（月底，億元）', 'pe_med': 'TWSE BWIBBU_d 個股本益比／股價淨值比中位數（月底）',
                'fsc_t33': '金管會證期局 各國證券市場市值總額佔 GDP 比率表 t33（年）', 'fsc_t24': '金管會證期局 上市股票每股市值、本益比、週轉率之比較 t24（月）', 'fsc_qfii': '金管會證期局 外資持有股票占總市值比重（月）', 'fsc_t17': '金管會證期局 集中交易市場成交金額投資人類別比例表 t17'}
    backfill(o, 'margin', margin_at, (2001, 1))
    backfill(o, 'pe_med', pe_at, (2005, 9))
    merge_remote(o); save(o); print('requests', N, 'margin', len(o.get('margin', {})), 'pe', len(o.get('pe_med', {})), LOG[-5:])

if __name__ == '__main__': main()
