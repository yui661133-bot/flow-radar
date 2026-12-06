"""扣除台積電的加權指數（計算衍生，C 級）

證交所沒有公布「不含台積電」的加權指數，這裡用官方資料自行計算：
  台積電貢獻點數 = 台積電收盤價 × c
  c = 台積電市值占比 × 加權指數 ÷ 台積電收盤價（每點對應的台積電股價係數）
  扣除台積電指數 = 加權指數 − 台積電貢獻點數
市值占比 = 台積電市值 ÷ 全體上市普通股市值（證交所 OpenAPI STOCK_DAY_ALL 收盤價 × t187ap03_L 已發行普通股數）。
c 每天重算並保存；第一次執行前的歷史日用最早一筆 c 回推（標示 c_backfill）。
校驗：證交所 2026-03-17 台積電除息 6 元＝影響指數約 47.90 點，對應 c≈7.98。
輸出 data/twx.json；缺值不補 0。
"""
import json, os, time, datetime as dt
from fetch import get, NOW

OUT = 'data/twx.json'


def pick(keys, must, avoid=()):
    for k in keys:
        if all(x in k for x in must) and not any(x in k for x in avoid):
            return k
    return None


def num(v):
    try:
        s = str(v).replace(',', '').strip()
        return float(s) if s not in ('', '--', '-', 'X') else None
    except ValueError:
        return None


def tsmc_hist(months=4):
    rows, d = {}, NOW.date().replace(day=1)
    for _ in range(months):
        j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={d:%Y%m%d}&stockNo=2330&response=json'))
        for r in j.get('data') or []:
            y, m, dd = r[0].split('/')
            rows[f'{int(y) + 1911:04d}-{int(m):02d}-{int(dd):02d}'] = num(r[6])
        d = (d - dt.timedelta(days=1)).replace(day=1)
        time.sleep(2)
    return rows


def weight_today(log):
    A = json.loads(get('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL'))
    B = json.loads(get('https://openapi.twse.com.tw/v1/opendata/t187ap03_L'))
    kb = list(B[0].keys()); kc = pick(kb, ['公司代號']); ks = pick(kb, ['已發行普通股數'])
    if not (kc and ks): raise RuntimeError(f't187ap03_L 欄位無法辨識：{kb}')
    shares = {str(r[kc]).strip(): num(r[ks]) for r in B}
    ka = list(A[0].keys()); kcode = pick(ka, ['Code']) or pick(ka, ['證券代號']); kclose = pick(ka, ['ClosingPrice']) or pick(ka, ['收盤價'])
    kdate = pick(ka, ['Date']) or pick(ka, ['日期'])
    tot, ts, px, n, day = 0.0, None, None, 0, None
    for r in A:
        c = str(r.get(kcode, '')).strip(); p = num(r.get(kclose)); s = shares.get(c)
        if kdate and day is None and r.get(kdate):
            v = str(r[kdate]).strip()
            if v.isdigit() and len(v) == 7: day = f'{int(v[:3]) + 1911:04d}-{v[3:5]}-{v[5:]}'
        if p is None or not s: continue
        tot += p * s; n += 1
        if c == '2330': ts, px = p * s, p
    if not ts: raise RuntimeError('找不到台積電收盤價或股數')
    log.append(f'市值計算：{n} 檔普通股，總市值 {tot / 1e12:.2f} 兆，台積電占 {ts / tot * 100:.2f}%，資料日 {day or "未標示"}')
    return ts / tot, px, day


def main():
    log = []
    old = {}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding='utf-8'))
        except Exception: old = {}
    chist = {r[0]: r for r in old.get('c_hist') or []}
    H = json.load(open('data/taiex_hist.json', encoding='utf-8'))
    tx = {r[0]: r[4] for r in H['rows'] if r[4] is not None}
    try:
        P = tsmc_hist()
    except Exception as e:
        log.append(f'台積電日資料失敗：{e}'); P = {}
    for d, p in (old.get('tsmc') or {}).items(): P.setdefault(d, p)
    try:
        w, px, day = weight_today(log)
        if day is None:  # STOCK_DAY_ALL 沒標日期：以台積電收盤價對照最近交易日
            cand = [d for d in sorted(P) if P[d] == px]
            day = cand[-1] if cand else None
        if day and day in tx:
            c = w * tx[day] / px
            chist[day] = [day, round(c, 5), round(w, 5)]
            log.append(f'{day} c={c:.4f}（每 1 元台積電股價＝{c:.2f} 點）')
        else:
            log.append(f'市值日期 {day} 無對應加權指數收盤，不更新 c')
    except Exception as e:
        log.append(f'市值權重失敗：{e}')
    if not chist:
        log.append('尚無 c，無法計算')
        json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'obs': [], 'log': log}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
        print(log); return
    cs = sorted(chist.values()); obs = []
    for d in sorted(tx)[-90:]:
        p = P.get(d)
        if p is None: continue
        prior = [r for r in cs if r[0] <= d]
        c, bf = (prior[-1][1], False) if prior else (cs[0][1], True)
        pts = p * c
        obs.append([d, round(tx[d] - pts, 2), round(pts, 2), p, bf])
    out = {'generated_at': NOW.isoformat(timespec='minutes'), 'grade': 'C', 'kind': '計算衍生',
           'method': '扣除台積電指數＝加權指數 − 台積電收盤價 × c；c＝台積電市值占比 × 加權指數 ÷ 台積電收盤價，每日以證交所 OpenAPI 收盤價與已發行普通股數重算',
           'check': '證交所公告 2026-03-17 台積電除息 6 元影響指數約 47.90 點（c≈7.98）',
           'fields': ['date', 'ex_tsmc', 'tsmc_points', 'tsmc_close', 'c_backfill'],
           'obs': obs[-60:], 'c_hist': cs[-400:], 'tsmc': {d: P[d] for d in sorted(P)[-120:]}, 'log': log}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(log)); print('obs', len(obs), obs[-1] if obs else None)


if __name__ == '__main__':
    main()
