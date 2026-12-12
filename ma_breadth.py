"""均線排列多空比（上市一般股票）：證交所 MI_INDEX 每日全部收盤行情 → 逐檔算均線 → 全市場統計。

短均線排列：MA5 > MA10 > MA20 為多頭排列，MA5 < MA10 < MA20 為空頭排列。
長均線排列：MA20 > MA60 > MA120 為多頭排列，反之為空頭排列。
多空比 = 多頭排列家數 ÷ 空頭排列家數；另記站上 MA20、MA60 的比例。
收盤價為證交所原始收盤（未還原除權息，除權息日會有小幅誤差），A 類官方資料。缺值不補 0；均線天數不足的股票不列入。

內部快取 data/stk_close.json（最近 KEEP 個交易日的逐檔收盤，網頁不讀）；輸出 data/ma_breadth.json。
每輪抓最近 10 天增量，並向前回補（MAB_MAX_NEW 天／輪），直到快取滿 KEEP 個交易日。
"""
import datetime as dt, json, os, re, time
from fetch import get, NOW

CACHE, OUT = 'data/stk_close.json', 'data/ma_breadth.json'
KEEP = 170
MAX_NEW = int(os.environ.get('MAB_MAX_NEW', '40'))


def load(p, d):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d


def day(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json', timeout=40))
    if j.get('stat') != 'OK': return 'closed'
    for t in j.get('tables') or []:
        f = t.get('fields') or []
        if '證券代號' in f and '收盤價' in f:
            ci, pi = f.index('證券代號'), f.index('收盤價'); out = {}
            for r in t.get('data') or []:
                c = str(r[ci]).strip()
                if not re.fullmatch(r'[1-9]\d{3}', c): continue
                try: out[c] = float(str(r[pi]).replace(',', ''))
                except ValueError: pass
            return out or None
    return None


def compute(C):
    dates = C['dates']; S = C['s']; res = {}
    ma = lambda a, i, n: (sum(a[i - n + 1:i + 1]) / n) if i >= n - 1 and all(x is not None for x in a[i - n + 1:i + 1]) else None
    for i, d in enumerate(dates):
        sb = sr = lb = lr = ns = nl = a20 = a60 = n20 = n60 = 0
        for a in S.values():
            if i >= len(a) or a[i] is None: continue
            m5, m10, m20 = ma(a, i, 5), ma(a, i, 10), ma(a, i, 20)
            if None not in (m5, m10, m20):
                ns += 1; sb += m5 > m10 > m20; sr += m5 < m10 < m20
                n20 += 1; a20 += a[i] > m20
            m60, m120 = ma(a, i, 60), ma(a, i, 120)
            if m60 is not None: n60 += 1; a60 += a[i] > m60
            if None not in (m20, m60, m120):
                nl += 1; lb += m20 > m60 > m120; lr += m20 < m60 < m120
        if ns >= 300:
            res[d] = {'sb': sb, 'sr': sr, 'ns': ns, 'lb': lb if nl >= 300 else None, 'lr': lr if nl >= 300 else None, 'nl': nl,
                      'a20': round(a20 / n20 * 100, 1) if n20 else None, 'a60': round(a60 / n60 * 100, 1) if n60 >= 300 else None}
    return res


def main():
    C = load(CACHE, {'dates': [], 's': {}, 'tried': {}}); C.setdefault('tried', {})
    have = set(C['dates']); today = NOW.date(); new = 0; got = {}
    def go(d):
        nonlocal new
        k = d.isoformat()
        if k in have or d.weekday() >= 5 or (C['tried'].get(k) == 'closed' and d < today - dt.timedelta(days=3)): return
        try: r = day(d)
        except Exception as e: print('fail', k, e); time.sleep(2); return
        new += 1
        if r == 'closed' or r is None: C['tried'][k] = 'closed'
        else: got[k] = r
        time.sleep(0.6)
    for i in range(10): go(today - dt.timedelta(days=i))
    d = (min(dt.date.fromisoformat(x) for x in C['dates']) if C['dates'] else today) - dt.timedelta(days=1)
    while new < MAX_NEW and len(have) + len(got) < KEEP:
        go(d); d -= dt.timedelta(days=1)
    if got:  # 重新組成逐檔序列（依日期排序，只留最近 KEEP 天）
        old = {dd: {c: a[i] for c, a in C['s'].items() if i < len(a) and a[i] is not None} for i, dd in enumerate(C['dates'])}
        old.update(got); ds = sorted(old)[-KEEP:]; codes = sorted({c for dd in ds for c in old[dd]})
        C['dates'] = ds; C['s'] = {c: [old[dd].get(c) for dd in ds] for c in codes}
    C['tried'] = {k: v for k, v in C['tried'].items() if k >= (today - dt.timedelta(days=400)).isoformat()}
    json.dump(C, open(CACHE, 'w', encoding='utf-8'), separators=(',', ':'))
    R = compute(C)
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'source': '證交所 MI_INDEX 每日收盤行情（上市一般股票，4 碼）', 'grade': 'A',
               'url': 'https://www.twse.com.tw/zh/trading/historical/mi-index.html',
               'def': {'short': 'MA5>MA10>MA20 多頭排列；MA5<MA10<MA20 空頭排列', 'long': 'MA20>MA60>MA120 多頭排列；反之空頭排列', 'ratio': '多頭排列家數 ÷ 空頭排列家數'},
               'note': '收盤價未還原除權息；均線天數不足的股票不列入；缺值不補 0。', 'cache_days': len(C['dates']), 'days': R},
              open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('cache days', len(C['dates']), 'new requests', new, 'output days', len(R), (sorted(R)[-1], R[sorted(R)[-1]]) if R else '')


if __name__ == '__main__':
    main()
