#!/usr/bin/env python3
"""全球央行升息次數（6 個月滾動加總）→ data/cb_hikes.json

來源：國際清算銀行 BIS 央行政策利率資料集 WS_CBPOL（免費官方，約 40 家央行）。
方法（計算衍生，C 級）：
  1. 每家央行取月底政策利率（優先日資料的當月最後一個值，沒有日資料用月資料）：
     月底比上月底高 → 該月記 1 次升息，低 → 記 1 次降息（每家每月最多 1 次，避免同月來回調整重複計算）。
     單月日變動超過 4 次的月份（序列像市場利率一樣每天跳動）不計入，並寫在 status。
  2. 每月加總所有央行的升息次數與降息次數，再取最近 6 個月滾動加總。
  3. 某央行在某月沒有資料就不計入，不補 0；每月另記「有資料的央行數」。
概念對應美銀「Global central bank rate hikes, 6mo rolling」圖，但美銀的央行名單與計次規則未公開，
數值不會完全相同；美銀的預測值屬其研究報告，本檔不收錄。
抓取失敗：保留舊檔，只更新 status。
"""
import csv, io, json, os, sys, zipfile, datetime as dt, urllib.request
from collections import defaultdict

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'data', 'cb_hikes.json')
TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TPE)
UA = {'User-Agent': 'flow-radar/1.0 (research)'}
BULK = 'https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip'
API = 'https://stats.bis.org/api/v1/data/WS_CBPOL/{f}./all?startPeriod={s}&detail=dataonly'
START = '1999-01'
EPS = 1e-6
LOG = []


def fetch(url, accept=None, timeout=120):
    h = dict(UA)
    if accept:
        h['Accept'] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read()


def col(header, name):
    """BIS flat CSV 欄名可能是 'REF_AREA' 或 'REF_AREA:Reference area'"""
    for i, h in enumerate(header):
        if h.split(':', 1)[0].strip().strip('"').upper() == name:
            return i
    return None


def parse_csv(text):
    rd = csv.reader(io.StringIO(text))
    header = next(rd)
    ix = {k: col(header, k) for k in ('FREQ', 'REF_AREA', 'TIME_PERIOD', 'OBS_VALUE')}
    if None in ix.values():
        raise ValueError(f'找不到欄位：{[k for k, v in ix.items() if v is None]}；表頭 {header[:12]}')
    names = {}
    ra_lab = None
    for i, h in enumerate(header):  # 若有「REF_AREA:Reference area」之外的名稱欄，記錄國名
        if h.split(':', 1)[0].strip().upper() in ('REF_AREA_NAME',):
            ra_lab = i
    rows = []
    for r in rd:
        try:
            f, a, t, v = (r[ix['FREQ']].split(':')[0].strip(), r[ix['REF_AREA']].split(':')[0].strip(),
                          r[ix['TIME_PERIOD']].strip(), r[ix['OBS_VALUE']].strip())
        except IndexError:
            continue
        if v in ('', 'NaN', 'NA'):
            continue
        try:
            v = float(v)
        except ValueError:
            continue
        if ':' in r[ix['REF_AREA']]:
            names[a] = r[ix['REF_AREA']].split(':', 1)[1].strip()
        elif ra_lab is not None:
            names[a] = r[ra_lab].strip()
        rows.append((f, a, t, v))
    return rows, names


def load():
    try:
        z = zipfile.ZipFile(io.BytesIO(fetch(BULK, timeout=180)))
        nm = [n for n in z.namelist() if n.lower().endswith('.csv')][0]
        rows, names = parse_csv(z.read(nm).decode('utf-8-sig'))
        LOG.append(f'BIS 批次檔 {nm}：{len(rows)} 筆觀察值')
        return rows, names, BULK
    except Exception as e:
        LOG.append(f'BIS 批次檔失敗：{e}')
    rows, names = [], {}
    for f, s in (('D', '1999-01-01'), ('M', START)):
        try:
            t = fetch(API.format(f=f, s=s), accept='application/vnd.sdmx.data+csv;version=1.0.0').decode('utf-8-sig')
            r, n = parse_csv(t)
            rows += r
            names.update(n)
            LOG.append(f'BIS API {f}：{len(r)} 筆')
        except Exception as e:
            LOG.append(f'BIS API {f} 失敗：{e}')
    return rows, names, 'https://stats.bis.org/api/v1/data/WS_CBPOL'


def months_between(a, b):
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while f'{y:04d}-{m:02d}' <= b:
        out.append(f'{y:04d}-{m:02d}')
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def build(rows, names):
    by = defaultdict(lambda: defaultdict(list))  # area -> freq -> [(t, v)]
    for f, a, t, v in rows:
        by[a][f].append((t, v))
    hikes, cuts = defaultdict(int), defaultdict(int)
    cover = defaultdict(set)  # 月份 -> 有資料的央行
    moves, used = [], {}
    noisy = {}
    for a, fr in by.items():
        if fr.get('D'):
            s, kind = sorted(fr['D']), 'D'
        elif fr.get('M'):
            s, kind = sorted(fr['M']), 'M'
        else:
            continue
        used[a] = kind
        # 月底值：同月最後一個觀察值；並記錄每月日變動次數（偵測像市場利率一樣每天跳動的序列）
        me, chg, prev = {}, defaultdict(int), None
        for t, v in s:
            mo = t[:7]
            if prev is not None and abs(v - prev) > EPS:
                chg[mo] += 1
                if mo >= START:
                    moves.append({'d': t[:10], 'a': a, 'n': names.get(a, a), 'from': round(prev, 4), 'to': round(v, 4)})
            me[mo] = v
            prev = v
        bad = sorted(m for m, c in chg.items() if c > 4 and m >= START)
        if bad:
            noisy[a] = len(bad)
        pm = None
        for mo in sorted(me):
            if mo >= START:
                cover[mo].add(a)
                if pm is not None and mo not in bad:
                    d = me[mo] - me[pm]
                    if d > EPS:
                        hikes[mo] += 1
                    elif d < -EPS:
                        cuts[mo] += 1
            pm = mo
    if noisy:
        LOG.append('單月變動超過 4 次、該月不計入的央行（月數）：' + '、'.join(f'{names.get(a, a)} {n}' for a, n in sorted(noisy.items(), key=lambda x: -x[1])))
    if not cover:
        return None
    last = max(cover)
    if last >= NOW.strftime('%Y-%m'):
        LOG.append(f'{last} 尚未結束，不列入')
        cover.pop(last)
        last = max(cover)
    ms = months_between(START, last)
    series = []
    for i, mo in enumerate(ms):
        win = ms[max(0, i - 5):i + 1]
        n = len(cover.get(mo, ()))
        series.append([mo, hikes.get(mo, 0) if n else None, cuts.get(mo, 0) if n else None,
                       sum(hikes.get(x, 0) for x in win) if i >= 5 else None,
                       sum(cuts.get(x, 0) for x in win) if i >= 5 else None, n])
    # 最新月份若有資料的央行明顯少於前 12 個月中位數，標為「未完整」
    ns = sorted(len(cover.get(m, ())) for m in ms[-13:-1])
    med = ns[len(ns) // 2] if ns else 0
    partial = [m for m in ms[-3:] if len(cover.get(m, ())) < med * 0.8]
    moves.sort(key=lambda x: x['d'], reverse=True)
    return {'series': series, 'last_month': last, 'partial_months': partial, 'median_banks': med,
            'banks': {a: {'n': names.get(a, a), 'freq': k} for a, k in sorted(used.items())},
            'recent_moves': moves[:40]}


def main():
    old = None
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding='utf-8'))
        except Exception:
            old = None
    rows, names, src = load()
    res = build(rows, names) if rows else None
    if not res:
        LOG.append('無可用資料，保留舊檔')
        if old:
            old['status'] = LOG
            old['checked_at'] = NOW.isoformat(timespec='minutes')
            json.dump(old, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        else:
            json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'as_of': None, 'grade': 'H',
                       'status': LOG, 'series': []}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
        print('\n'.join(LOG))
        return 1
    out = {'generated_at': NOW.isoformat(timespec='minutes'), 'as_of': res['last_month'], 'grade': 'C',
           'source': f'國際清算銀行 BIS 央行政策利率（WS_CBPOL）{src}',
           'method': '計算衍生：各央行月底政策利率比上月底高記 1 次升息、低記 1 次降息（每家每月最多 1 次；單月日變動超過 4 次的月份不計入）；'
                     '每月加總後取 6 個月滾動加總。缺資料的月份不計入、不補 0；尚未結束的當月不列入。',
           'note': '概念對應美銀 Global central bank rate hikes（6mo rolling）；美銀央行名單與計次規則未公開，數值不會完全一致，美銀預測不收錄。',
           'cols': ['月份', '當月升息次數', '當月降息次數', '6個月升息合計', '6個月降息合計', '有資料的央行數'],
           'status': LOG, **res}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(LOG))
    print('as_of', out['as_of'], 'banks', len(out['banks']), 'last rows', out['series'][-8:])
    return 0


if __name__ == '__main__':
    sys.exit(main())
