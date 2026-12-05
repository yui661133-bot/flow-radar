"""三大法人買賣金額（上市官方總額）長期歷史：證交所 BFI82U，每日一筆。
- 交易日曆用 data/taiex_hist.json（證交所 FMTQIK），只請求真正的交易日，不浪費請求。
- 每日增量 + 向前回補（BFI_MAX_NEW 天／輪，最早 2004-04）；未補完由工作流程自動接續下一輪。
- 缺值不補 0；查無資料的日期記在 tried，避免重複請求。
輸出 data/bfi82u_hist.json：rows = [[日期, 外資, 投信, 自營商, 合計]]（億元）
外資＝外資及陸資（不含外資自營商）＋外資自營商（與 flows.py 的 BFI82U 口徑一致）。"""
import json, os, time, datetime as dt
from fetch import get, NOW

OUT = 'data/bfi82u_hist.json'
START = '2004-04-07'
MAX_NEW = int(os.environ.get('BFI_MAX_NEW', '40'))
PAUSE = float(os.environ.get('BFI_PAUSE', '2.2'))


def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None


def load():
    try: o = json.load(open(OUT, encoding='utf-8'))
    except Exception: o = {}
    o.setdefault('days', {}); o.setdefault('tried', {})
    return o


def merge_remote(o):
    """與遠端最新版合併（回補與每日更新同時跑時避免互相覆蓋）"""
    import subprocess
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], timeout=60, check=False)
        r = subprocess.run(['git', 'show', 'origin/main:' + OUT], capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            rem = json.loads(r.stdout)
            for row in rem.get('rows', []): o['days'].setdefault(row[0], row[1:])
            for k, v in rem.get('tried', {}).items(): o['tried'].setdefault(k, v)
    except Exception as e: print('merge_remote', e)


def parse(rows):
    """BFI82U 各年份列名略有不同（例如 2017 年後拆出「外資自營商」），用關鍵字比對。單位：元 → 億元。"""
    m = {str(r[0]).strip(): num(r[3]) for r in rows if len(r) >= 4}
    def pick(test):
        v = [x for k, x in m.items() if test(k) and x is not None]
        return sum(v) if v else None
    f = pick(lambda k: k.startswith('外資'))           # 外資及陸資(不含外資自營商) + 外資自營商；舊格式只有「外資及陸資」
    t = pick(lambda k: k.startswith('投信'))
    d = pick(lambda k: k.startswith('自營商'))         # 自行買賣 + 避險；舊格式只有「自營商」
    tot = pick(lambda k: k.startswith('合計'))
    e = lambda v: None if v is None else round(v / 1e8, 2)
    return [e(f), e(t), e(d), e(tot)]


def day(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={d.replace("-", "")}&response=json', timeout=25))
    if j.get('stat') != 'OK' or not j.get('data'): return None
    return parse(j['data'])


def calendar():
    try:
        rows = json.load(open('data/taiex_hist.json', encoding='utf-8'))['rows']
        return [r[0] for r in rows if r[0] >= START]
    except Exception:
        d, out = dt.date.fromisoformat(START), []
        while d <= NOW.date():
            if d.weekday() < 5: out.append(d.isoformat())
            d += dt.timedelta(days=1)
        return out


def save(o):
    ks = sorted(o['days'])
    out = {'generated_at': NOW.isoformat(timespec='seconds'),
           'source': 'TWSE BFI82U 三大法人買賣金額統計表', 'url': 'https://www.twse.com.tw/zh/trading/foreign/bfi82u.html',
           'scope': '上市', 'unit': '億元', 'fields': ['date', 'foreign', 'trust', 'dealer', 'total'],
           'note': '外資＝外資及陸資（不含外資自營商）＋外資自營商；自營商＝自行買賣＋避險；官方實際成交金額（A 類）。缺值不補 0。',
           'range': [ks[0], ks[-1]] if ks else None, 'n': len(ks),
           'rows': [[k] + o['days'][k] for k in ks], 'tried': o['tried']}
    tmp = OUT + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)


def main():
    o = load()
    # 先吸收 flows.py 已逐日快取的 data/bfi82u/*.json（近 60 日），不用重抓
    if os.path.isdir('data/bfi82u'):
        for fn in os.listdir('data/bfi82u'):
            k = fn[:-5]
            if k in o['days']: continue
            try:
                m = json.load(open(os.path.join('data/bfi82u', fn), encoding='utf-8'))
                o['days'][k] = parse([[a, None, None, b] for a, b in m.items()])
            except Exception: pass
    cal = calendar()
    # 新的日期優先（每日更新），再往回補舊的
    todo = [d for d in reversed(cal) if d not in o['days'] and d not in o['tried']]
    n = ok = 0; t0 = time.time()
    for d in todo:
        if n >= MAX_NEW: break
        n += 1
        try:
            r = day(d)
            if r is None or r[0] is None: o['tried'][d] = 'empty'
            else: o['days'][d] = r; ok += 1
        except Exception as e:
            print(d, 'fail', e); time.sleep(10)
        time.sleep(PAUSE)
        if n % 200 == 0:
            merge_remote(o); save(o); print(f'{n} 筆，成功 {ok}，{time.time() - t0:.0f}s')
    merge_remote(o); save(o)
    left = sum(1 for d in cal if d not in o['days'] and d not in o['tried'])
    print(f'BFI82U 歷史：本輪請求 {n}、成功 {ok}；共 {len(o["days"])} 日，尚缺 {left} 日')


if __name__ == '__main__':
    main()
