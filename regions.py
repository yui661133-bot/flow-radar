"""資金星盤：區域資金流（全部免費官方來源）
- 美國財政部 TIC（經 FRED）：美國投資人淨買各國股票、各國投資人淨買美股（月，約延遲 6–7 週）
- 台灣證交所 BFI82U：外資買賣超（日）
- 日本財務省：非居住者對日股買賣（週，指定報告機構）
- 印度 NSDL：外資 FPI 股票淨投資（日；只提供當日，從今天起自行累積）
輸出 data/regions.json，印度歷史累積於 data/regions_india.json
"""
import json, os, re, time, csv, io, datetime as dt, urllib.parse, urllib.request
from fetch import get, NOW, FRED_KEY
LOG = []
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'}
def raw(u, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout) as r: return r.read()
def fred(sid, **kw):
    p = {'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json'}; p.update(kw)
    for k in range(3):
        try: return [[o['date'], float(o['value'])] for o in json.loads(get('https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode(p)))['observations'] if o['value'] != '.']
        except Exception:
            if k == 2: raise
            time.sleep(4)

TIC = {'日本': '42609', '中國': '41408', '香港': '42005', '台灣': '46302', '韓國': '43001', '印度': '42102', '新加坡': '46019',
       '英國': '13005', '歐洲': '16713', '瑞士': '12688', '加拿大': '29998'}
def tic():
    out = {'us_buy': {}, 'buy_us': {}}
    for name, code in TIC.items():
        for key, pre in (('us_buy', 'USLTEQTYNET'), ('buy_us', 'FORLTEQTYNET')):
            try: out[key][name] = fred(pre + code, observation_start='2023-02-01')  # 2023-02 起為新 SLT 口徑（序列斷點）
            except Exception as e: LOG.append(f'TIC {pre}{code} 失敗：{e}')
    for key, sid in (('total_eq', 'FORLTEQTYNET99996'), ('total_tsy', 'FORTREASNET99996'), ('us_total_eq', 'USLTEQTYNET99996')):
        try: out[key] = fred(sid, observation_start='2023-02-01')
        except Exception as e: LOG.append(f'TIC {sid} 失敗：{e}')
    return out

def taiwan(fx):
    days, d = [], NOW.date()
    for _ in range(45):
        if len(days) >= 22: break
        if d.weekday() < 5:
            try:
                j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={d:%Y%m%d}&response=json'))
                if j.get('stat') == 'OK':
                    f = sum(float(r[3].replace(',', '')) for r in j['data'] if r[0].startswith('外資'))
                    days.append([d.isoformat(), round(f / 1e8, 2)])
            except Exception as e: LOG.append(f'TWSE BFI82U {d} 失敗：{e}')
            time.sleep(0.6)
        d -= dt.timedelta(days=1)
    days.sort(); return {'unit': '億台幣', 'fx': fx, 'obs': days}

def japan(fx):
    t = raw('https://www.mof.go.jp/policy/international_policy/reference/itn_transactions_in_securities/week.csv').decode('shift_jis', 'ignore')
    out = []
    for r in csv.reader(io.StringIO(t)):
        if len(r) < 15 or not re.match(r'\s*\d{4}', r[0] or ''): continue
        m = re.match(r'\s*(\d{4})[．.](\d{1,2})[．.](\d{1,2})\s*[〜~]\s*(\d{1,2})[．.](\d{1,2})', r[0])
        if not m: continue
        y, m1, d1, m2, d2 = map(int, m.groups()); ye = y + (1 if m2 < m1 else 0)
        try: v = float(r[14].replace(',', '').replace('"', '').strip())
        except Exception: continue
        out.append([f'{ye}-{m2:02d}-{d2:02d}', v])
    return {'unit': '億日圓', 'fx': fx, 'obs': out[-60:], 'note': '非居住者對日本股票及投資基金份額的淨取得（週）'}

def india():
    t = raw('https://www.fpi.nsdl.co.in/web/Reports/Latest.aspx').decode('utf-8', 'ignore')
    s = re.sub(r'\s+', ' ', re.sub('<[^>]+>', '|', t))
    md = re.search(r'Daily Trends in FPI Investments on (\d{2}-\w{3}-\d{4})', s)
    eq = re.search(r'Equity\|+Stock Exchange.*?Sub-total\|+([\d.,()]+)\|+([\d.,()]+)\|+([\d.,()\-]+)\|+([\d.,()\-]+)', s)
    if not (md and eq): raise ValueError('NSDL 版面無法解析')
    n = lambda x: -float(x.strip('()').replace(',', '')) if x.startswith('(') else float(x.replace(',', ''))
    d = dt.datetime.strptime(md.group(1), '%d-%b-%Y').date().isoformat()
    f = 'data/regions_india.json'
    try: H = json.load(open(f, encoding='utf-8'))
    except Exception: H = {'unit': '百萬美元', 'obs': [], 'note': '外資 FPI 股票淨投資（日，含交易所與初級市場），自 2026-12 起自行累積'}
    H['obs'] = sorted({x[0]: x for x in H['obs'] + [[d, n(eq.group(4))]]}.values())
    json.dump(H, open(f, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    return H

def main():
    out = {'generated_at': NOW.isoformat(timespec='seconds')}
    fxtw = fxjp = None
    try: fxtw = fred('DEXTAUS', observation_start=(NOW - dt.timedelta(days=20)).strftime('%Y-%m-%d'))[-1][1]
    except Exception as e: LOG.append(f'台幣匯率失敗：{e}')
    try: fxjp = fred('DEXJPUS', observation_start=(NOW - dt.timedelta(days=20)).strftime('%Y-%m-%d'))[-1][1]
    except Exception as e: LOG.append(f'日圓匯率失敗：{e}')
    for k, fn in (('tic', tic), ('taiwan', lambda: taiwan(fxtw)), ('japan', lambda: japan(fxjp)), ('india', india)):
        try: out[k] = fn()
        except Exception as e:
            LOG.append(f'{k} 失敗：{e}（沿用上次資料）')
            try: out[k] = dict(json.load(open('data/regions.json', encoding='utf-8'))[k], stale=True)
            except Exception: pass
    out['log'] = LOG
    json.dump(out, open('data/regions.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('regions ok', LOG)

if __name__ == '__main__':
    main()
