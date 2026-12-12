"""法人擁擠度 第 2 步：CFTC COT 歷史回補（資料工程師；本機連不到 CFTC，由 GitHub Actions 執行）

來源：CFTC Public Reporting（Legacy Futures Only，資料集 6dca-aqww，官方免費、A 級）。
抓 S&P 500 E-mini（13874A）、Nasdaq 100 E-mini（209742）全部歷史週資料：
  非商業淨部位＝noncomm_positions_long_all − noncomm_positions_short_all；未平倉 open_interest_all。
輸出 data/cot_hist.json：{code: {name, obs: [[報告日, 淨部位, 未平倉], …]}}。缺值不補，失敗寫 status、保留舊檔。
注意：COT 報告日是週二部位，週五公布；檢驗時以「公布日＝報告日＋3 日」之後才算已知。
"""
import json, os, time, urllib.parse, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
CODES = {'13874A': 'S&P 500 E-mini', '209742': 'Nasdaq 100 E-mini'}
URL = 'https://publicreporting.cftc.gov/resource/6dca-aqww.json?'
OUT = 'data/cot_hist.json'


def num(x):
    try: return float(str(x).replace(',', ''))
    except (TypeError, ValueError): return None


def get(q):
    req = urllib.request.Request(URL + urllib.parse.urlencode(q), headers={'User-Agent': 'flow-radar research (github.com/yui661133-bot/flow-radar)'})
    for k in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())
        except Exception as e:
            err = e; time.sleep(5 * (k + 1))
    raise err


old = json.load(open(OUT)) if os.path.exists(OUT) else {}
out = {'generated_at': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'grade': 'A', 'source': 'CFTC Public Reporting Legacy Futures Only（6dca-aqww）',
       'fields': ['report_date', 'noncomm_net', 'open_interest'], 'series': {}, 'status': []}
for code, name in CODES.items():
    rows, off = [], 0
    try:
        while True:
            b = get({'cftc_contract_market_code': code, '$order': 'report_date_as_yyyy_mm_dd ASC', '$limit': 5000, '$offset': off,
                     '$select': 'report_date_as_yyyy_mm_dd,noncomm_positions_long_all,noncomm_positions_short_all,open_interest_all'})
            rows += b; off += 5000
            if len(b) < 5000: break
        obs = {}
        for r in rows:
            lo, sh, oi = num(r.get('noncomm_positions_long_all')), num(r.get('noncomm_positions_short_all')), num(r.get('open_interest_all'))
            d = (r.get('report_date_as_yyyy_mm_dd') or '')[:10]
            if d and lo is not None and sh is not None and oi: obs[d] = [d, int(lo - sh), int(oi)]
        out['series'][code] = {'name': name, 'obs': [obs[d] for d in sorted(obs)]}
        print(code, name, len(obs), min(obs) if obs else None, max(obs) if obs else None)
    except Exception as e:
        out['status'].append(f'{name} 失敗：{type(e).__name__} {e}（保留舊資料）')
        if old.get('series', {}).get(code): out['series'][code] = old['series'][code]
json.dump(out, open(OUT, 'w'), ensure_ascii=False)
print(out['status'])
