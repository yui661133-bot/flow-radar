"""資金星盤：加權指數長期歷史（證交所官方，免費）
來源：
  FMTQIK        每日市場成交資訊：日期、成交金額、發行量加權股價指數收盤（1990 起）
  MI_5MINS_HIST 發行量加權股價指數歷史資料：開盤、最高、最低、收盤（1999 起）
輸出 data/taiex_hist.json：rows = [日期, 開, 高, 低, 收, 成交金額(億元)]
  - 1999 年以前只有收盤與成交金額，開高低保持 null（不自行生成）。
  - 每月覆蓋率＝實際筆數 ÷ FMTQIK 交易日數。
  - 每次執行：重抓當月與上月；舊月份缺漏者依序回補，最多 MAX_NEW 個月（限速 3 秒）。
價格報酬指數，不含息；含息「發行量加權股價報酬指數」另計（未串接）。
"""
import json, os, time, datetime as dt, urllib.request
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'}
OUT = 'data/taiex_hist.json'
START = (1990, 1)
OHLC_START = (1999, 1)
MAX_NEW = int(os.environ.get('TAIEX_MAX_NEW', '8'))
LOG = []


def jget(url, tries=3):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as f:
                return json.loads(f.read().decode('utf-8'))
        except Exception as e:
            if k == tries - 1: raise
            time.sleep(6 * (k + 1))


def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None


def roc(d):
    a = d.strip().split('/')
    return f'{int(a[0]) + 1911}-{int(a[1]):02d}-{int(a[2]):02d}'


OHLC_PATHS = ['rwd/zh/TAIEX/MI_5MINS_HIST', 'rwd/zh/indicesReport/MI_5MINS_HIST', 'indicesReport/MI_5MINS_HIST']
OHLC_OK = None

def ohlc_get(y, m):
    """證交所改版後指數歷史路徑不一：依序嘗試，記住可用路徑；每條只試一次避免長時間重試"""
    global OHLC_OK
    paths = [OHLC_OK] if OHLC_OK else OHLC_PATHS
    last = None
    for p in paths:
        try:
            j = jget(f'https://www.twse.com.tw/{p}?date={y}{m:02d}01&response=json', tries=1 if not OHLC_OK else 2)
            if not ohlc_schema_ok(j):  # HTTP 200 但 stat 失敗或欄位不符：不得記為可用路徑
                last = ValueError(f'{p} stat={j.get("stat")} fields={j.get("fields")}'); continue
            OHLC_OK = p
            return j
        except Exception as e:
            last = e; time.sleep(1)
    raise last

def ohlc_schema_ok(j):
    f = j.get('fields') or []
    return j.get('stat') == 'OK' and all(any(k in x for x in f) for k in ('開盤', '最高', '最低', '收盤'))


def ohlc_valid(r):
    """r=[開,高,低,收,成交金額]：四價與金額皆有值，且 高≥max(開,收)、低≤min(開,收)"""
    o, h, l, c, v = r
    if None in (o, h, l, c) or v is None: return False
    return h >= max(o, c) - 1e-6 and l <= min(o, c) + 1e-6


def assess(key, rows, src_dates, ohlc, err, recent=False, prev=None):
    """以獨立來源聯集當分母：FMTQIK 日期、MI_5MINS_HIST 日期、市場廣度（MI_INDEX）日期。
    回傳月份完整度紀錄。任一來源有、本檔沒有的交易日都算缺漏。"""
    prev = prev or {}
    expect = set().union(*src_dates.values()) if src_dates else set()
    have = {d for d in rows if d.startswith(key)}
    close_ok = {d for d in have if rows[d][3] is not None}
    full_ok = {d for d in have if ohlc_valid(rows[d])}
    missing = sorted(expect - close_ok)
    td = len(expect) or None
    bad_ohlc = sorted(d for d in close_ok if ohlc and d not in full_ok)
    disagree = {k: sorted(expect - v) for k, v in src_dates.items() if expect - v}
    tries = prev.get('ohlc_tries', 0) + (1 if ohlc and bad_ohlc else 0)
    ok_close = bool(td) and not missing and not any('FMTQIK' in e for e in err)
    ok_ohlc = (not ohlc) or not bad_ohlc
    return {'td': td, 'cal_src': sorted(src_dates), 'have': len(have), 'close': len(close_ok), 'full': len(full_ok) if ohlc else None,
            'coverage': round(len(close_ok & expect) / td * 100, 1) if td else None, 'missing': missing[:31], 'bad_ohlc': bad_ohlc[:31],
            'src_disagree': disagree, 'ok_close': ok_close, 'ok_ohlc': ok_ohlc, 'ohlc_tries': tries,
            'ok': ok_close and (ok_ohlc or tries >= 3) and not recent, 'err': err, 'at': NOW.isoformat(timespec='seconds')}


BREADTH = None
def breadth_dates(key):
    global BREADTH
    if BREADTH is None:
        try: BREADTH = set(json.load(open('data/breadth.json', encoding='utf-8')).get('days', {}))
        except Exception: BREADTH = set()
    return {d for d in BREADTH if d.startswith(key)}


def month(y, m):
    """回傳 {日期: [開, 高, 低, 收, 成交金額億]}, 錯誤, 各來源日期, 收盤差異"""
    out, err, src, diff = {}, [], {}, []
    try:
        j = jget(f'https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y}{m:02d}01&response=json')
        if j.get('stat') == 'OK':
            f = j['fields']; ic = [i for i, x in enumerate(f) if '加權' in x][0]; iv = [i for i, x in enumerate(f) if '成交金額' in x][0]
            for r in j.get('data') or []:
                v = num(r[iv])
                out[roc(r[0])] = [None, None, None, num(r[ic]), round(v / 1e8, 2) if v is not None else None]
            src['FMTQIK'] = set(out)
        else: err.append(f'FMTQIK {j.get("stat")}')
    except Exception as e: err.append(f'FMTQIK {e}')
    time.sleep(3.2)
    if (y, m) >= OHLC_START:
        try:
            j = ohlc_get(y, m)
            if ohlc_schema_ok(j):
                f = j['fields']; ix = [next(i for i, x in enumerate(f) if k in x) for k in ('開盤', '最高', '最低', '收盤')]
                ds = set()
                for r in j.get('data') or []:
                    d = roc(r[0]); o, h, l, c = (num(r[i]) for i in ix); ds.add(d)
                    row = out.setdefault(d, [None, None, None, None, None])
                    row[0], row[1], row[2] = o, h, l
                    if row[3] is None: row[3] = c
                    elif c is not None and abs(row[3] - c) > 0.011: diff.append([d, row[3], c])  # 兩來源收盤不一致：保留 FMTQIK，記錄差異
                src['MI_5MINS_HIST'] = ds
            else: err.append(f'MI_5MINS_HIST 格式或狀態不符 {j.get("stat")}')
        except Exception as e: err.append(f'MI_5MINS_HIST {e}')
        time.sleep(3.2)
    b = breadth_dates(f'{y}-{m:02d}')
    if b: src['MI_INDEX'] = b
    return out, err, src, diff


def main():
    try: H = json.load(open(OUT, encoding='utf-8'))
    except Exception: H = {'rows': [], 'months': {}}
    rows = {r[0]: r[1:] for r in H.get('rows', [])}
    meta = H.get('months', {})
    ms, y, m = [], START[0], START[1]
    while (y, m) <= (NOW.year, NOW.month):
        ms.append((y, m)); m += 1
        if m == 13: y, m = y + 1, 1
    recent = set(ms[-2:])
    # 離線複查：用市場廣度（MI_INDEX）日期當獨立日曆，並逐欄檢查開高低收與金額；發現缺漏就改為未完成，交給下面重抓
    for key, mt in list(meta.items()):
        if not mt.get('ok'): continue
        y0, m0 = int(key[:4]), int(key[5:])
        b = breadth_dates(key)
        have = {d for d in rows if d.startswith(key) and rows[d][3] is not None}
        bad = [d for d in have if (y0, m0) >= OHLC_START and not ohlc_valid(rows[d])]
        miss = sorted(b - have)
        if miss or (bad and mt.get('ohlc_tries', 0) < 3):
            mt.update({'ok': False, 'missing': miss[:31], 'bad_ohlc': sorted(bad)[:31], 'recheck': NOW.isoformat(timespec='seconds')})
            LOG.append(f'{key} 複查不完整：缺 {len(miss)} 日、開高低收或金額異常 {len(bad)} 日')
    todo = [k for k in ms if k in recent or not (meta.get(f'{k[0]}-{k[1]:02d}') or {}).get('ok')]
    new, t0 = 0, time.time()
    for (y, m) in sorted(todo, key=lambda k: (k not in recent, -k[0], -k[1])):
        if (y, m) not in recent:
            if new >= MAX_NEW: continue
            new += 1
        got, err, src, diff = month(y, m)
        key = f'{y}-{m:02d}'
        for d, v in got.items():  # 欄位合併：新值缺時保留舊值
            old = rows.get(d, [None] * 5)
            rows[d] = [a if a is not None else b for a, b in zip(v, old)]
        meta[key] = assess(key, rows, src, (y, m) >= OHLC_START, err, (y, m) in recent, meta.get(key))
        if diff: meta[key]['close_diff'] = diff[:20]
        if err: LOG.append(f'{key} {err}')
        print(f'{key} rows={len(got)} cov={meta[key]["coverage"]} err={err} t={time.time() - t0:.0f}s', flush=True)
        if new and new % 12 == 0: save(rows, meta)  # 每 12 個月存檔一次，逾時中斷也保留已完成部分
    save(rows, meta)


def save(rows, meta):
    srt = sorted(rows)
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'unit': {'price': '點', 'value': '億元'},
           'fields': ['date', 'open', 'high', 'low', 'close', 'value'],
           'source': '證交所 FMTQIK（收盤、成交金額，1990 起）＋ MI_5MINS_HIST（開高低，1999 起）',
           'note': '價格指數不含息；1999 年以前無開高低，保持空值',
           'range': [srt[0], srt[-1]] if srt else None, 'n': len(srt),
           'months': meta, 'log': LOG[-50:],
           'rows': [[d] + rows[d] for d in srt]}
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print('saved rows', len(srt), 'range', out['range'], 'months ok', sum(1 for v in meta.values() if v.get('ok')), flush=True)


if __name__ == '__main__':
    main()
