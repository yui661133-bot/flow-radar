"""資金星盤：行情與長期序列（免費官方來源）
data/market.json：加權指數 13 個月日 K、成交值、融資融券、當沖、小台法人部位、CFTC COT、國際行情收盤
data/longrun.json：FRED 月資料（1970 年起，序列最早可得日），供回測與歷史相似度
"""
import json, os, time, datetime as dt, urllib.parse
from fetch import get, NOW, FRED_KEY

LOG = []
def jget(u): return json.loads(get(u))
def num(x):
    try: return float(str(x).replace(',', '').strip())
    except: return None
def roc(d):  # 民國日期 115/12/01 → 2026-12-01
    y, m, dd = str(d).strip().split('/'); return f'{int(y)+1911}-{int(m):02d}-{int(dd):02d}'

def months_back(n):
    y, m, out = NOW.year, NOW.month, []
    for _ in range(n):
        out.append((y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    return out[::-1]

def taiex():
    ohlc, vol = {}, {}
    for y, m in months_back(14):
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={y}{m:02d}01&response=json')
            for r in j.get('data', []): ohlc[roc(r[0])] = [num(r[1]), num(r[2]), num(r[3]), num(r[4])]
        except Exception as e: LOG.append(f'MI_5MINS_HIST {y}-{m} 失敗：{e}')
        time.sleep(3)
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y}{m:02d}01&response=json')
            for r in j.get('data', []): vol[roc(r[0])] = round(num(r[2]) / 1e8, 1)  # 成交金額（億元）
        except Exception as e: LOG.append(f'FMTQIK {y}-{m} 失敗：{e}')
        time.sleep(3)
    return [[d] + ohlc[d] + [vol.get(d)] for d in sorted(ohlc)]

def margin():
    try:
        j = jget('https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS')
        t = j['tables'][0]['data']; g = lambda key: next(r for r in t if key in r[0])
        fm, sm = g('融資金額'), g('融券(交易單位)')
        mf = g('融資(交易單位)')
        return {'date': j.get('date'), 'margin_amt': round(num(fm[5]) / 1e5, 1), 'margin_amt_prev': round(num(fm[4]) / 1e5, 1),
                'margin_lots': num(mf[5]), 'short_lots': num(sm[5]), 'short_ratio': round(num(sm[5]) / num(mf[5]) * 100, 2)}
    except Exception as e: LOG.append(f'融資融券失敗：{e}'); return None

def daytrade():
    for back in range(0, 6):
        d = NOW.date() - dt.timedelta(days=back)
        if d.weekday() > 4: continue
        try:
            j = jget(f'https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d:%Y%m%d}&selectType=All&response=json')
            tb = j.get('tables') or []
            if not tb or not tb[0].get('data'): continue
            f, r = tb[0]['fields'], tb[0]['data'][0]
            return {'date': d.isoformat(), 'fields': f, 'row': r}
        except Exception as e: LOG.append(f'當沖 {d} 失敗：{e}')
        time.sleep(2)
    return None

def mtx():
    try:
        for k in range(3):
            try: rows = jget('https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate'); break
            except Exception:
                if k == 2: raise
                time.sleep(6)
        out = {}
        for r in rows:
            if any(k in r['ContractCode'] for k in ('小型臺指', '臺股期貨', '微型臺指')):
                out.setdefault(r['ContractCode'], {})[r['Item']] = int(num(r['OpenInterest(Net)']))
                out[r['ContractCode']]['date'] = r['Date']
        return out
    except Exception as e:
        LOG.append(f'TAIFEX 失敗：{e}（沿用上次資料）')
        try: return dict(json.load(open('data/market.json', encoding='utf-8')).get('futures') or {}, stale=True)
        except Exception: return None

COT = {'13874A': 'S&P 500 E-mini', '209742': 'Nasdaq 100 E-mini', '043602': '美債 10 年期', '098662': '美元指數', '088691': '黃金', '067651': 'WTI 原油'}
def cot():
    out = {}
    for code, name in COT.items():
        try:
            q = urllib.parse.urlencode({'cftc_contract_market_code': code, '$order': 'report_date_as_yyyy_mm_dd DESC', '$limit': 160})
            rows = jget('https://publicreporting.cftc.gov/resource/6dca-aqww.json?' + q)
            ser = [[r['report_date_as_yyyy_mm_dd'][:10], int(num(r['noncomm_positions_long_all']) - num(r['noncomm_positions_short_all'])), int(num(r['open_interest_all']))] for r in rows][::-1]
            out[code] = {'name': name, 'obs': ser}
        except Exception as e: LOG.append(f'CFTC {name} 失敗：{e}')
    return out

def fred(sid, **kw):
    p = {'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json'}; p.update(kw)
    for k in range(3):  # FRED 偶發 500：有限次重試
        try: obs = jget('https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode(p))['observations']; break
        except Exception:
            if k == 2: raise
            time.sleep(4 * (k + 1))
    return [[o['date'], float(o['value'])] for o in obs if o['value'] != '.']

QUOTES = {'SP500': 'S&P 500', 'NASDAQCOM': '那斯達克', 'DJIA': '道瓊', 'NIKKEI225': '日經 225', 'DEXTAUS': '美元／台幣', 'DTWEXBGS': '美元指數（廣義）', 'DCOILWTICO': 'WTI 原油', 'VIXCLS': 'VIX', 'DGS10': '美債 10 年', 'DGS2': '美債 2 年', 'USEPUINDXD': '美國經濟政策不確定性 EPU'}
# 長期月資料從 1970 年起（各序列從 FRED 最早可得日開始），供崩盤前預警檢驗涵蓋 1987、1990、2000、2008 等多次事件
LONG_START = '1970-01-01'
LONG = {'DTWEXBGS': '美元指數（廣義，2006 起）', 'DGS2': '2 年期殖利率', 'NASDAQCOM': '那斯達克指數', 'SP500': 'S&P 500', 'CPIAUCSL': 'CPI 指數', 'CPILFESL': '核心 CPI 指數', 'UNRATE': '失業率', 'PAYEMS': '非農就業人數',
        'FEDFUNDS': '聯邦基金利率', 'T10Y2Y': '10Y−2Y 利差', 'T10Y3M': '10Y−3M 利差', 'BAMLH0A0HYM2': '高收益債利差', 'VIXCLS': 'VIX', 'INDPRO': '工業生產指數',
        'UMCSENT': '密大消費者信心', 'DGS10': '10 年期殖利率', 'M2SL': 'M2 貨幣供給', 'ICSA': '初領失業金', 'A191RL1Q225SBEA': '實質 GDP 年化季增率', 'PCEPILFE': '核心 PCE 指數',
        'CFNAI': '芝加哥聯準會全國活動指數', 'CFNAIMA3': 'CFNAI 三個月平均', 'USREC': 'NBER 衰退期間', 'RSAFS': '零售銷售', 'DFEDTARU': '聯邦基金目標利率上限', 'JTSJOL': 'JOLTS 職缺', 'USEPUINDXD': '經濟政策不確定性 EPU', 'BAA10Y': 'Baa 公司債－10 年公債利差', 'STLFSI4': '聖路易金融壓力指數', 'NFCI': '芝加哥金融狀況指數', 'WALCL': '聯準會資產負債表', 'SAHMREALTIME': '薩姆規則（即時）'}

CAL = [('Employment Situation', '非農就業・失業率', '21:30', 'PAYEMS'), ('Consumer Price Index', 'CPI 消費者物價', '21:30', 'CPIAUCSL'),
       ('Gross Domestic Product', '實質 GDP', '21:30', 'A191RL1Q225SBEA'), ('Advance Monthly Sales for Retail', '零售銷售', '21:30', 'RSAFS'),
       ('Job Openings and Labor Turnover', 'JOLTS 職缺', '23:00', 'JTSJOL'), ('Personal Income and Outlays', '個人所得與支出（PCE）', '21:30', 'PCEPILFE'),
       ('Unemployment Insurance Weekly Claims', '初領失業金', '21:30', 'ICSA'), ('Producer Price Index', 'PPI 生產者物價', '21:30', None),
       ('Industrial Production', '工業生產', '22:15', 'INDPRO'), ('Surveys of Consumers', '密大消費者信心', '23:00', 'UMCSENT'), ('Chicago Fed National Activity', 'CFNAI 全國活動指數', '21:30', 'CFNAI')]
def calendar():
    a = (NOW - dt.timedelta(days=4)).strftime('%Y-%m-%d'); b = (NOW + dt.timedelta(days=24)).strftime('%Y-%m-%d')
    p = {'api_key': FRED_KEY, 'file_type': 'json', 'realtime_start': a, 'realtime_end': b, 'include_release_dates_with_no_data': 'true', 'sort_order': 'asc', 'limit': 1000}
    rows = jget('https://api.stlouisfed.org/fred/releases/dates?' + urllib.parse.urlencode(p)).get('release_dates', [])
    out, seen = [], set()
    for r in rows:
        for key, name, tm, sid in CAL:
            if key.lower() in r.get('release_name', '').lower() and (r['date'], name) not in seen:
                seen.add((r['date'], name)); d = dt.date.fromisoformat(r['date']) + dt.timedelta(days=1 if tm < '12:00' else 0)
                out.append({'date': r['date'], 'tw': f'{d:%Y-%m-%d} {tm}', 'name': name, 'sid': sid})
    return out

XA = {'SP500': ('S&P 500', 'pct'), 'NASDAQCOM': ('那斯達克', 'pct'), 'DJIA': ('道瓊', 'pct'), 'NIKKEI225': ('日經 225', 'pct'),
      'DGS10': ('美債 10 年殖利率', 'bp'), 'DGS2': ('美債 2 年殖利率', 'bp'), 'DTWEXBGS': ('美元指數（廣義）', 'pct'), 'DEXTAUS': ('美元／台幣', 'pct'),
      'DCOILWTICO': ('WTI 原油', 'pct'), 'CBBTCUSD': ('比特幣', 'pct'), 'CBETHUSD': ('以太幣', 'pct'), 'VIXCLS': ('VIX', 'pt'),
      'BAMLC0A0CM': ('投資級債利差', 'bp'), 'BAMLH0A0HYM2': ('高收益債利差', 'bp')}
LIQ = {'WALCL': ('聯準會總資產', '百萬美元'), 'WRESBAL': ('銀行準備金', '百萬美元'), 'WTREGEN': ('財政部 TGA 帳戶', '百萬美元'),
       'RRPONTSYD': ('隔夜逆回購', '十億美元'), 'WRMFNS': ('零售貨幣市場基金', '十億美元')}
def xasset():
    st = (NOW - dt.timedelta(days=430)).strftime('%Y-%m-%d'); out = {'daily': {}, 'liq': {}}
    for sid, (name, kind) in XA.items():
        try: out['daily'][sid] = {'name': name, 'kind': kind, 'obs': fred(sid, observation_start=st)}
        except Exception as e: LOG.append(f'跨資產 {sid} 失敗：{e}')
    st3 = (NOW - dt.timedelta(days=365 * 3 + 30)).strftime('%Y-%m-%d')
    for sid, (name, unit) in LIQ.items():
        try: out['liq'][sid] = {'name': name, 'unit': unit, 'obs': fred(sid, observation_start=st3, frequency='w', aggregation_method='eop') if sid == 'RRPONTSYD' else fred(sid, observation_start=st3)}
        except Exception as e: LOG.append(f'流動性 {sid} 失敗：{e}')
    return out

def main():
    os.makedirs('data', exist_ok=True)
    quotes, long = {}, {}
    if FRED_KEY:
        start = (NOW - dt.timedelta(days=21)).strftime('%Y-%m-%d')
        try: OLDQ = json.load(open('data/market.json', encoding='utf-8')).get('quotes', {})
        except Exception: OLDQ = {}
        try: OLDL = json.load(open('data/longrun.json', encoding='utf-8')).get('series', {})
        except Exception: OLDL = {}
        for sid, name in QUOTES.items():
            try:
                if sid == 'USEPUINDXD':  # 日資料雜訊大：用 30 日平均
                    o = fred(sid, observation_start=(NOW - dt.timedelta(days=75)).strftime('%Y-%m-%d'))
                    a, b = [x[1] for x in o[-30:]], [x[1] for x in o[-60:-30]]
                    if a and b: quotes[sid] = {'name': name + '（30 日平均）', 'date': o[-1][0], 'v': round(sum(a) / len(a), 1), 'prev': round(sum(b) / len(b), 1)}
                    continue
                o = fred(sid, observation_start=start)
                if len(o) >= 2: quotes[sid] = {'name': name, 'date': o[-1][0], 'v': o[-1][1], 'prev': o[-2][1]}
            except Exception as e:
                LOG.append(f'FRED 行情 {sid} 失敗：{e}')
                if sid in OLDQ: quotes[sid] = dict(OLDQ[sid], stale=True)  # 保留上次有效值並標示過期
        for sid, name in LONG.items():
            try: long[sid] = {'name': name, 'obs': fred(sid, observation_start=LONG_START, frequency='m' if sid not in ('A191RL1Q225SBEA',) else 'q', aggregation_method='avg' if sid in ('USEPUINDXD',) else 'eop')}
            except Exception as e:
                LOG.append(f'FRED 長期 {sid} 失敗：{e}')
                if sid in OLDL: long[sid] = dict(OLDL[sid], stale=True)
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'taiex': taiex(), 'margin': margin(), 'daytrade': daytrade(), 'futures': mtx(),
           'cot': cot(), 'quotes': quotes, 'log': LOG}
    if FRED_KEY:
        try:
            xa = xasset(); xa['generated_at'] = NOW.isoformat(timespec='seconds')
            json.dump(xa, open('data/xasset.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        except Exception as e: LOG.append(f'跨資產失敗：{e}')
    try: out['calendar'] = calendar() if FRED_KEY else []
    except Exception as e: LOG.append(f'FRED 行事曆失敗：{e}'); out['calendar'] = []
    json.dump(out, open('data/market.json', 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'generated_at': out['generated_at'], 'series': long}, open('data/longrun.json', 'w', encoding='utf-8'), ensure_ascii=False)
    # 每日存一份小型快照，累積融資、當沖、小台散戶的歷史
    os.makedirs('data/daily', exist_ok=True)
    json.dump({k: out[k] for k in ('margin', 'daytrade', 'futures')}, open(f'data/daily/{NOW:%Y-%m-%d}.json', 'w', encoding='utf-8'), ensure_ascii=False)
    print('taiex', len(out['taiex']), 'cot', len(out['cot']), 'quotes', len(quotes), 'long', len(long), LOG)

if __name__ == '__main__':
    main()
