"""台股市場廣度（上市）：證交所 MI_INDEX「漲跌證券數合計」每日上漲／下跌／持平家數。
每日增量，並向前回補歷史（BREADTH_MAX_NEW 天／輪，最早 2004-02）。缺值不補 0。輸出 data/breadth.json"""
import json, os, re, time, datetime as dt
from fetch import get, NOW
OUT = 'data/breadth.json'; START = dt.date(2004, 2, 11)
MAX_NEW = int(os.environ.get('BREADTH_MAX_NEW', '60'))

def load():
    try: o = json.load(open(OUT, encoding='utf-8'))
    except Exception: o = {'days': {}, 'tried': {}}
    o.setdefault('days', {}); o.setdefault('tried', {})
    if o.get('tried_v') != 2: o['tried'] = {}
    return o

def merge_remote(o):
    """與遠端最新版合併（回補與每日更新同時進行時避免互相覆蓋）"""
    import subprocess
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], timeout=60, check=False)
        r = subprocess.run(['git', 'show', 'origin/main:' + OUT], capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            rem = json.loads(r.stdout)
            for k, v in rem.get('days', {}).items(): o['days'].setdefault(k, v)
            if rem.get('tried_v') == 2:
                for k, v in rem.get('tried', {}).items(): o['tried'].setdefault(k, v)
    except Exception as e: print('merge_remote', e)

def save(o):
    d = o['days']; ks = sorted(d)
    o['tried_v'] = 2
    o.update({'source': 'TWSE MI_INDEX 漲跌證券數合計（股票）', 'url': 'https://www.twse.com.tw/zh/trading/historical/mi-index.html',
              'unit': '家', 'scope': '上市股票', 'range': [ks[0], ks[-1]] if ks else None, 'n': len(ks),
              'generated_at': NOW.isoformat(timespec='seconds'),
              'note': '每日上漲、下跌、持平家數（括號內漲跌停不另計）；休市日不列；缺值不補 0'})
    tmp = OUT + '.tmp'; json.dump(o, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, OUT)

def n0(s):
    m = re.match(r'\s*([\d,]+)', str(s)); return int(m.group(1).replace(',', '')) if m else None

def day_all(d):
    """舊年份沒有「漲跌證券數合計」表：改用當日全部收盤行情逐檔數漲跌（一般股票：4 碼、非 0 開頭）"""
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json', timeout=40))
    if j.get('stat') != 'OK': return 'closed'
    for t in j.get('tables') or []:
        f = t.get('fields') or []
        if '證券代號' in f and any('漲跌' in x and '+' in x for x in f):
            ci, si = f.index('證券代號'), next(i for i, x in enumerate(f) if '漲跌' in x and '+' in x)
            up = dn = fl = 0
            for r in t.get('data') or []:
                c = str(r[ci]).strip()
                if not re.fullmatch(r'[1-9]\d{3}', c): continue
                sg = re.sub(r'<[^>]+>', '', str(r[si])).strip()
                if sg == '+': up += 1
                elif sg == '-': dn += 1
                else: fl += 1
            return [up, dn, fl] if up + dn > 0 else None
    return None

def day(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=MS&response=json', timeout=25))
    if j.get('stat') != 'OK': return 'closed'
    for t in j.get('tables') or []:
        if '漲跌證券數' in (t.get('title') or ''):
            f = t.get('fields') or []; ci = next((i for i, x in enumerate(f) if '股票' in x), 2)
            rows = {r[0].strip(): r for r in t['data']}
            g = lambda k: next((n0(r[ci]) for kk, r in rows.items() if kk.startswith(k)), None)
            up, dn, fl = g('上漲'), g('下跌'), g('持平')
            if up is None or dn is None: return None
            return [up, dn, fl]
    if any('大盤統計' in (t.get('title') or '') for t in j.get('tables') or []):
        time.sleep(0.4); return day_all(d)
    return 'closed'

def main():
    o = load(); merge_remote(o); D = o['days']; T = o.setdefault('tried', {}); today = NOW.date(); new = 0
    def go(d):
        nonlocal new
        k = d.isoformat()
        if k in D or (T.get(k) == 'closed' and d < today - dt.timedelta(days=3)) or d.weekday() >= 5: return
        try: r = day(d)
        except Exception as e: print('fail', k, e); time.sleep(2); return
        new += 1
        if r == 'closed' or r is None: T[k] = 'closed' if r == 'closed' else 'empty'
        else: D[k] = r
        if new % 40 == 0: save(o)
        time.sleep(0.5)
    for i in range(10):  # 最近 10 天增量
        go(today - dt.timedelta(days=i))
    d = min([dt.date.fromisoformat(k) for k in D] or [today]) - dt.timedelta(days=1)
    while new < MAX_NEW and d >= START:  # 向前回補
        go(d); d -= dt.timedelta(days=1)
    merge_remote(o); save(o); print('breadth days', len(D), 'new requests', new, 'range', o['range'])

if __name__ == '__main__': main()
