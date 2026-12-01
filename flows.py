"""資金星盤：大戶／外資布局、信用與散戶資金（免費官方來源）
輸出 data/flows.json（最新＋近 20 交易日）與 data/series.json（各指標歷史序列，供網站 ? 內回顧與回測）
抓取失敗時該區塊標 status=H，不補零。
"""
import csv, io, json, os, time, datetime as dt, urllib.request, urllib.parse
from fetch import get, NOW, FRED_KEY

IND = {'01':'水泥','02':'食品','03':'塑膠','04':'紡織','05':'電機機械','06':'電器電纜','08':'玻璃陶瓷','09':'造紙','10':'鋼鐵','11':'橡膠','12':'汽車',
       '14':'建材營造','15':'航運','16':'觀光餐旅','17':'金融保險','18':'貿易百貨','20':'其他','21':'化學','22':'生技醫療','23':'油電燃氣','24':'半導體',
       '25':'電腦及週邊','26':'光電','27':'通信網路','28':'電子零組件','29':'電子通路','30':'資訊服務','31':'其他電子','32':'文化創意','33':'農業科技',
       '35':'綠能環保','36':'數位雲端','37':'運動休閒','38':'居家生活'}
LOG = []

def jget(url):
    return json.loads(get(url))

def num(x):
    try: return float(str(x).replace(',', '').strip())
    except: return 0.0

def col(fields, *keys):
    for i, f in enumerate(fields):
        if all(k in f for k in keys): return i
    raise KeyError(keys)

def trading_days(n):
    d, out = NOW.date(), []
    while len(out) < n + 12:
        if d.weekday() < 5: out.append(d)
        d -= dt.timedelta(days=1)
    return out

def company_map():
    try:
        rows = jget('https://openapi.twse.com.tw/v1/opendata/t187ap03_L')
        return {r['公司代號'].strip(): IND.get(str(r.get('產業別','')).strip().zfill(2), '其他') for r in rows}
    except Exception as e:
        LOG.append(f'產業對照失敗：{e}'); return {}

def close_prices():
    try:
        rows = jget('https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL')
        return {r['Code']: num(r['ClosingPrice']) for r in rows if num(r.get('ClosingPrice'))}
    except Exception as e:
        LOG.append(f'收盤價失敗：{e}'); return {}

def t86(day):
    url = f'https://www.twse.com.tw/rwd/zh/fund/T86?date={day:%Y%m%d}&selectType=ALLBUT0999&response=json'
    j = jget(url)
    if j.get('stat') != 'OK' or not j.get('data'): return None
    f = j['fields']
    iF, iT, iD, iA = col(f, '外陸資買賣超股數', '不含'), col(f, '投信買賣超股數'), col(f, '自營商買賣超股數'), col(f, '三大法人買賣超股數')
    return {r[0].strip(): (r[1].strip(), num(r[iF]), num(r[iT]), num(r[iD]), num(r[iA])) for r in j['data']}

def foreign_flows(cmap, px):
    days = {}
    for d in trading_days(20):
        if len(days) >= 20: break
        try:
            t = t86(d)
            if t: days[d.isoformat()] = t
        except Exception as e:
            LOG.append(f'T86 {d} 失敗：{e}')
        time.sleep(3.2)  # TWSE 有頻率限制
    if not days: return None
    dates = sorted(days)[::-1]
    def val(code, shares): return shares * px.get(code, 0) / 1e8  # 億元（以最新收盤價估算）
    stocks = {}
    for k, d in enumerate(dates):
        for code, (name, f, t, dl, a) in days[d].items():
            s = stocks.setdefault(code, {'c': code, 'n': name, 'ind': cmap.get(code, 'ETF' if code.startswith('00') else '其他'), 'f': [0]*len(dates), 't': [0]*len(dates), 'd': [0]*len(dates)})
            s['f'][k], s['t'][k], s['d'][k] = round(val(code, f), 2), round(val(code, t), 2), round(val(code, (a or 0) - (f or 0) - (t or 0)), 2)  # 自營商＝三大法人合計 − 外資 − 投信
    for s in stocks.values():
        s['f1'], s['f5'], s['f20'] = s['f'][0], round(sum(s['f'][:5]), 2), round(sum(s['f'][:20]), 2)
        s['t1'], s['t5'], s['t20'] = s['t'][0], round(sum(s['t'][:5]), 2), round(sum(s['t'][:20]), 2)
        streak = 0
        for v in s['f']:
            if v > 0 and streak >= 0: streak += 1
            elif v < 0 and streak <= 0: streak -= 1
            else: break
        s['streak'] = streak
    inds = {}
    for s in stocks.values():
        g = inds.setdefault(s['ind'], {'ind': s['ind'], 'f1': 0, 'f5': 0, 'f20': 0, 't1': 0, 't5': 0, 't20': 0, 'd1': 0, 'n': 0, 'daily': [0]*len(dates), 'tdaily': [0]*len(dates)})
        s['d1'] = s['d'][0]
        for k in ('f1', 'f5', 'f20', 't1', 't5', 't20', 'd1'): g[k] = round(g[k] + s[k], 2)
        g['tdaily'] = [round(a + b, 2) for a, b in zip(g['tdaily'], s['t'])]
        g['daily'] = [round(a + b, 2) for a, b in zip(g['daily'], s['f'])]
        g['n'] += 1
    top = sorted(stocks.values(), key=lambda s: s['f20'])
    keep = top[:25] + top[-25:][::-1]
    for s in stocks.values(): s.pop('d', None)
    for s in keep: s.pop('t', None)
    return {'dates': dates, 'industries': sorted(inds.values(), key=lambda g: -g['f20']), 'top_buy': top[-25:][::-1], 'top_sell': top[:25],
            'note': '金額＝買賣超股數 × 最新收盤價（估算，C 類）；ETF 另列', 'source': 'TWSE T86 三大法人買賣超日報、STOCK_DAY_ALL、t187ap03_L'}

def qfii(codes):
    url = f'https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS?selectType=ALLBUT0999&response=json'
    try:
        j = jget(url); f = j['fields']; i = col(f, '全體外資', '持股比率')
        return {r[0].strip(): num(r[i]) for r in j['data'] if r[0].strip() in codes}, j.get('date')
    except Exception as e:
        LOG.append(f'外資持股比失敗：{e}'); return {}, None

def tdcc():
    url = 'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5'
    try:
        rows = list(csv.reader(io.StringIO(get(url))))[1:]
        per, date = {}, rows[0][0] if rows else None
        for r in rows:
            code, lv, pct, sh = r[1].strip(), int(r[2]), num(r[5]), num(r[4])
            d = per.setdefault(code, {'big': 0, 'small': 0, 'sh_big': 0, 'sh_tot': 0})
            if lv == 15: d['big'] = pct; d['sh_big'] = sh
            if 1 <= lv <= 8: d['small'] = round(d['small'] + pct, 2)
            if lv == 17: d['sh_tot'] = sh
        tot_big = sum(d['sh_big'] for c, d in per.items() if not c.startswith('00'))
        tot = sum(d['sh_tot'] for c, d in per.items() if not c.startswith('00'))
        return per, date, round(tot_big / tot * 100, 2) if tot else None
    except Exception as e:
        LOG.append(f'集保失敗：{e}'); return {}, None, None

def taifex():
    out = {}
    for url in ['https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate',
                'https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersGeneralBytheDate']:
        try:
            rows = jget(url); out[url.rsplit('/', 1)[1]] = rows[:60]
        except Exception as e:
            LOG.append(f'TAIFEX {url.rsplit("/",1)[1]} 失敗：{e}')
    return out

FRED_SERIES = {
 'DGS10':('美國 10 年期公債殖利率','%'),'DGS2':('美國 2 年期公債殖利率','%'),'T10Y3M':('10Y−3M 利差','pp'),
 'BAMLH0A0HYM2':('高收益債利差','pp'),'BAMLH0A3HYC':('CCC 級債利差（最弱企業融資成本）','pp'),'BAMLC0A4CBBB':('BBB 投資級利差','pp'),
 'VIXCLS':('VIX','pt'),'STLFSI4':('聖路易金融壓力指數','pt'),'NFCI':('芝加哥金融條件指數','pt'),
 'ICSA':('初領失業金','人'),'CCSA':('續領失業金','人'),'UNRATE':('失業率','%'),
 'DRTSCILM':('銀行收緊企業放款標準比例（大中型）','%'),'DRTSCLCC':('銀行收緊信用卡放款標準比例','%'),
 'WRMFNS':('散戶貨幣基金規模','十億美元'),'FEDFUNDS':('聯邦基金有效利率','%'),
 'TOTCI':('銀行工商業放款餘額','十億美元'),'REVOLSL':('循環信用（信用卡）餘額','十億美元'),
}

def fred_hist(sid, n=60):
    url = 'https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode(
        {'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json', 'sort_order': 'desc', 'limit': n})
    obs = [o for o in jget(url)['observations'] if o['value'] != '.']
    return [[o['date'], float(o['value'])] for o in obs][::-1]

def main():
    os.makedirs('data/history', exist_ok=True)
    series = {}
    if FRED_KEY:
        for sid, (name, unit) in FRED_SERIES.items():
            try: series[sid] = {'name': name, 'unit': unit, 'src': f'FRED／{sid}', 'url': f'https://fred.stlouisfed.org/series/{sid}', 'obs': fred_hist(sid)}
            except Exception as e: LOG.append(f'FRED {sid} 失敗：{e}')
    cmap, px = company_map(), close_prices()
    ff = foreign_flows(cmap, px)
    codes = {s['c'] for s in (ff['top_buy'] + ff['top_sell'])} if ff else set()
    q, qdate = qfii(codes)
    td, tddate, big_mkt = tdcc()
    if ff:
        for s in ff['top_buy'] + ff['top_sell']:
            s['qfii'] = q.get(s['c']); t = td.get(s['c'], {})
            s['big'], s['small'] = t.get('big'), t.get('small')
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'foreign': ff, 'qfii_date': qdate,
           'tdcc_date': tddate, 'tdcc_big_market': big_mkt, 'taifex': taifex(), 'log': LOG}
    json.dump(out, open('data/flows.json', 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'generated_at': out['generated_at'], 'series': series}, open('data/series.json', 'w', encoding='utf-8'), ensure_ascii=False)
    print('flows ok' if ff else 'flows missing', len(series), 'series;', LOG)

if __name__ == '__main__':
    main()
