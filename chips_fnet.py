"""一次性回補：在既有 data/chips/<月>.json 的小台（mtx）、微台（tmf）加入外資淨未平倉 f_net（口），不動其他欄位。
來源：期交所 futContractsDateDown（三大法人區分各期貨契約，僅提供近約 3 年）。用法：CHIPS_FNET_MONTHS=36 python chips_fnet.py"""
import datetime as dt, json, os, time
from chips import down, who_of, n, atomic_dump, load, NOW
N = int(os.environ.get('CHIPS_FNET_MONTHS', '36'))
y, m = NOW.year, NOW.month; done = 0
for _ in range(N):
    f = f'data/chips/{y}-{m:02d}.json'
    if os.path.exists(f):
        a = dt.date(y, m, 1); b = min(dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1), NOW.date())
        try:
            R = down('https://www.taifex.com.tw/cht/3/futContractsDateDown', {'queryStartDate': f'{a:%Y/%m/%d}', 'queryEndDate': f'{b:%Y/%m/%d}', 'commodityId': ''}) or []
        except Exception as e: print('fail', f, e); R = []
        F = {}
        for r in R:
            nm, w, d = r.get('商品名稱'), who_of(r.get('身份別') or r.get('身分別')), (r.get('日期') or '').replace('/', '-')
            if w != '外資' or nm not in ('小型臺指期貨', '微型臺指期貨'): continue
            L, S = n(r.get('多方未平倉口數')), n(r.get('空方未平倉口數'))
            if L is None or S is None: continue
            F.setdefault(d, {})['mtx' if nm.startswith('小型') else 'tmf'] = L - S
        if F:
            D = load(f); c = 0
            for d, v in F.items():
                if d in D:
                    for k, x in v.items():
                        if isinstance(D[d].get(k), dict): D[d][k]['f_net'] = x; c += 1
            atomic_dump(D, f); done += 1; print(f, 'days', len(F), 'set', c)
        time.sleep(3)
    m -= 1
    if m == 0: y, m = y - 1, 12
print('months updated', done)
