"""資金星盤：景氣循環理論 × 真實資料（FRED，免費）
輸出 data/cycles.json
  nber      NBER 景氣循環（USREC，1854 起，月）：每段擴張／收縮的起訖與月數、收縮月數占比（全期與 1945 年後）
  gdp_yoy   美國實質 GDP 年增率（GDPC1，季，1948 起）
  buffett   美國巴菲特指標代理：非金融企業股權市值（Fed Z.1：NCBEILQ027S，百萬美元）÷ 名目 GDP（十億美元×1000）×100%（季）
  juglar    朱格拉（設備投資）週期代理：民間非住宅固定投資 PNFI ÷ 名目 GDP（季）
  kitchin   基欽（庫存）週期代理：企業存貨銷售比 ISRATIO（月，1992 起）
  kuznets   顧志耐（營建）週期代理：民間住宅投資 PRFI ÷ 名目 GDP（季）
康波（康德拉季耶夫長波）沒有可驗證的單一官方序列，前端只做理論說明，不產生數值判讀。
"""
import json, os, time, datetime as dt, urllib.request, urllib.parse
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
KEY = os.environ.get('FRED_API_KEY', '')
OUT = 'data/cycles.json'
LOG = []


def fred(sid, start='1850-01-01'):
    url = 'https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode({'series_id': sid, 'api_key': KEY, 'file_type': 'json', 'observation_start': start})
    for k in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as f:
                obs = json.loads(f.read().decode())['observations']
            return [[o['date'], float(o['value'])] for o in obs if o['value'] != '.']
        except Exception as e:
            if k == 2:
                LOG.append(f'{sid} 失敗：{str(e).replace(KEY, "***") if KEY else e}')
                return None
            time.sleep(5)


def ratio(a, b, mult=1.0):
    """同日期對齊相除；任一缺值則不輸出"""
    if not a or not b: return None
    bm = dict(b)
    return [[d, round(v / bm[d] * mult, 3)] for d, v in a if bm.get(d)]


def nber(rec):
    if not rec: return None
    spans, cur, start = [], None, None
    for d, v in rec:
        s = 'C' if v >= 1 else 'E'
        if s != cur:
            if cur: spans.append([cur, start, prev])
            cur, start = s, d
        prev = d
    spans.append([cur, start, prev])
    def months(a, b):
        y1, m1, y2, m2 = int(a[:4]), int(a[5:7]), int(b[:4]), int(b[5:7])
        return (y2 - y1) * 12 + (m2 - m1) + 1
    out = [{'phase': '收縮' if s == 'C' else '擴張', 'start': a[:7], 'end': b[:7], 'months': months(a, b), 'ongoing': b == rec[-1][0] and s == 'E'} for s, a, b in spans]
    def share(lst):
        c = sum(x['months'] for x in lst if x['phase'] == '收縮'); t = sum(x['months'] for x in lst)
        return round(c / t * 100, 1) if t else None
    post = [x for x in out if x['start'] >= '1945-10']
    avg = lambda lst, ph: round(sum(x['months'] for x in lst if x['phase'] == ph and not x['ongoing']) / max(1, len([x for x in lst if x['phase'] == ph and not x['ongoing']])), 1)
    return {'spans': out, 'share_all': share(out), 'share_post1945': share(post), 'avg_exp_post1945': avg(post, '擴張'), 'avg_con_post1945': avg(post, '收縮'),
            'avg_exp_all': avg(out, '擴張'), 'avg_con_all': avg(out, '收縮'), 'range': [rec[0][0], rec[-1][0]]}


def main():
    if not KEY:
        print('no FRED key'); return
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    rec = fred('USREC'); time.sleep(1)
    gdpc = fred('GDPC1'); time.sleep(1)
    gdp = fred('GDP'); time.sleep(1)
    eq = fred('NCBEILQ027S'); time.sleep(1)
    pnfi = fred('PNFI'); time.sleep(1)
    prfi = fred('PRFI'); time.sleep(1)
    isr = fred('ISRATIO')
    yoy = None
    if gdpc:
        m = dict(gdpc); yoy = []
        for d, v in gdpc:
            p = f'{int(d[:4]) - 1}{d[4:]}'
            if p in m: yoy.append([d, round((v / m[p] - 1) * 100, 2)])
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'source': 'FRED（NBER USREC、BEA GDPC1/GDP/PNFI/PRFI、Fed Z.1 NCBEILQ027S、Census ISRATIO）', 'log': LOG,
           'nber': nber(rec) or old.get('nber'),
           'gdp_yoy': yoy or old.get('gdp_yoy'),
           'buffett': ratio(eq, [[d, v * 1000] for d, v in gdp] if gdp else None, 100) or old.get('buffett'),
           'juglar': ratio(pnfi, gdp, 100) or old.get('juglar'),
           'kuznets': ratio(prfi, gdp, 100) or old.get('kuznets'),
           'kitchin': isr or old.get('kitchin'),
           'notes': {'buffett': '分子為 Fed 金融帳戶 Z.1 的非金融企業股權（市值），季資料延遲約 2–3 個月；與以 Wilshire 5000 計算的版本數值不同，但走勢相近',
                     'juglar': '設備投資占 GDP 比重，用來觀察 7–11 年的資本支出循環', 'kuznets': '住宅投資占 GDP 比重，用來觀察 15–25 年的營建循環',
                     'kitchin': '存貨銷售比上升＝庫存堆積（去庫存壓力），下降＝回補庫存'}}
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print('cycles', {k: (len(v) if isinstance(v, list) else bool(v)) for k, v in out.items() if k not in ('notes', 'source', 'generated_at')}, LOG)


if __name__ == '__main__':
    main()
