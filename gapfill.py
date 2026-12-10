"""補缺口（排程停擺或來源暫時失敗後執行，可重複執行）

1. 三大法人期貨未平倉：期交所 OpenAPI 失敗時（market.json futures.stale），
   改用 chips.py 從期交所網站下載的同一份官方資料（data/chips/YYYY-MM.json）補上臺股期貨。
2. 每日存檔 data/daily/YYYY-MM-DD.json：最近 14 天內缺檔的交易日，
   以證交所 MI_MARGN（指定日期）、TWTB4U（指定日期）與 chips 期貨資料補建，標示 backfilled_at。

不補 0、不估算；抓不到的欄位留 null 並寫進 log。
"""
import json, os, glob, time, datetime as dt
from fetch import get, NOW

LOG = []


def num(v):
    try:
        s = str(v).replace(',', '').strip()
        return float(s) if s not in ('', '--', '-') else None
    except ValueError:
        return None


def chips_days():
    D = {}
    for f in sorted(glob.glob('data/chips/20??-??.json'))[-2:]:
        try: D.update(json.load(open(f, encoding='utf-8')))
        except Exception as e: LOG.append(f'{f} 讀取失敗：{e}')
    return D


def fut_from_chips(day, C):
    c = C.get(day) or {}
    if not all(k in c for k in ('tx_f', 'tx_t', 'tx_d')): return None
    return {'臺股期貨': {'外資及陸資': int(c['tx_f'][2]), '投信': int(c['tx_t'][2]), '自營商': int(c['tx_d'][2]), 'date': day.replace('-', ''),
                     'src': '期交所網站 futContractsDateDown（OpenAPI 失敗時備援）'}}


def fix_market(C):
    p = 'data/market.json'
    if not os.path.exists(p): return
    M = json.load(open(p, encoding='utf-8'))
    F = M.get('futures') or {}
    cur = (F.get('臺股期貨') or {}).get('date', '')
    days = sorted(d for d in C if 'tx_f' in C[d])
    if not days: LOG.append('chips 無期貨資料'); return
    last = days[-1]
    if F.get('stale') or cur < last.replace('-', ''):
        new = fut_from_chips(last, C)
        if new:
            old_minis = {k: v for k, v in F.items() if k in ('小型臺指期貨', '微型臺指期貨')}
            M['futures'] = {**new, **{k: dict(v, stale=True) for k, v in old_minis.items()}}
            json.dump(M, open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
            LOG.append(f'market.json 期貨：{cur or "無"} → {last}（chips 備援；小台、微台沿用 {cur}，標示 stale）')
    else:
        LOG.append(f'market.json 期貨已是最新（{cur}）')


def margin(d):
    try:
        j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d:%Y%m%d}&selectType=MS&response=json'))
        t = j['tables'][0]['data']; g = lambda key: next(r for r in t if key in r[0])
        fm, sm, mf = g('融資金額'), g('融券(交易單位)'), g('融資(交易單位)')
        return {'date': j.get('date'), 'margin_amt': round(num(fm[5]) / 1e5, 1), 'margin_amt_prev': round(num(fm[4]) / 1e5, 1),
                'margin_lots': num(mf[5]), 'short_lots': num(sm[5]), 'short_ratio': round(num(sm[5]) / num(mf[5]) * 100, 2)}
    except Exception as e:
        LOG.append(f'融資 {d} 失敗：{e}'); return None


def daytrade(d):
    try:
        j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d:%Y%m%d}&selectType=All&response=json'))
        tb = j.get('tables') or []
        if not tb or not tb[0].get('data'): return None
        return {'date': d.isoformat(), 'fields': tb[0]['fields'], 'row': tb[0]['data'][0]}
    except Exception as e:
        LOG.append(f'當沖 {d} 失敗：{e}'); return None


def fill_daily(C):
    H = json.load(open('data/taiex_hist.json', encoding='utf-8'))
    tdays = [r[0] for r in H['rows'] if r[0] >= (NOW.date() - dt.timedelta(days=14)).isoformat()]
    os.makedirs('data/daily', exist_ok=True)
    for ds in tdays:
        p = f'data/daily/{ds}.json'
        if os.path.exists(p) or ds == NOW.date().isoformat(): continue
        d = dt.date.fromisoformat(ds)
        mg = margin(d); time.sleep(2); dtr = daytrade(d); time.sleep(2)
        fu = fut_from_chips(ds, C)
        if mg is None and dtr is None and fu is None:
            LOG.append(f'{ds} 三項都抓不到，不建檔'); continue
        json.dump({'margin': mg, 'daytrade': dtr, 'futures': fu, 'backfilled_at': NOW.isoformat(timespec='minutes'),
                   'note': '排程停擺後補建：融資、當沖為證交所指定日期資料；期貨為期交所網站資料'},
                  open(p, 'w', encoding='utf-8'), ensure_ascii=False)
        LOG.append(f'補建 {p}（融資 {"有" if mg else "缺"}、當沖 {"有" if dtr else "缺"}、期貨 {"有" if fu else "缺"}）')


def main():
    C = chips_days()
    try: fix_market(C)
    except Exception as e: LOG.append(f'market 修補失敗：{e}')
    try: fill_daily(C)
    except Exception as e: LOG.append(f'daily 補建失敗：{e}')
    print('\n'.join(LOG))


if __name__ == '__main__':
    main()
