"""資金星盤：國發會「景氣指標及燈號」（政府資料開放平台 dataset 6099，政府資料開放授權條款第 1 版）
下載官方 ZIP，解析其中所有 CSV，輸出 data/ndc.json：
  series: {欄位名: [[YYYY-MM, 數值], ...]}（月資料，1982 起；'-' 或空白為缺值，不補 0）
  重點欄位：景氣對策信號綜合分數、景氣對策信號、領先指標不含趨勢指數、同時指標不含趨勢指數、落後指標不含趨勢指數、
            貨幣總計數M1B、外銷訂單動向指數、工業生產指數、海關出口值……（以 ZIP 內實際欄位為準）
  release：國發會約每月 27 日前後公布上月資料；月資料所屬月份 ≠ 公布日，回測需延後 1 個月使用。
"""
import csv, io, json, os, time, zipfile, datetime as dt, urllib.request
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
URL = ('https://ws.ndc.gov.tw/Download.ashx?u=LzAwMS9hZG1pbmlzdHJhdG9yLzEwL3JlbGZpbGUvNTc4MS82MzkyL2VhMjM1YmQ5LWQwNTItNGE2OS1hYmZjLWQ1Yzc4NWQzZDBlMi56aXA%3d'
       '&n=5pmv5rCj5oyH5qiZ5Y%2bK54eI6JmfLnppcA%3d%3d&icon=.zip')
OUT = 'data/ndc.json'


def get(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'}), timeout=90) as f:
                return f.read()
        except Exception:
            if k == 2: raise
            time.sleep(8)


def decode(b):
    for enc in ('utf-8-sig', 'utf-8', 'cp950', 'big5'):
        try: return b.decode(enc)
        except Exception: continue
    return b.decode('utf-8', 'ignore')


def ym(s):
    s = str(s).strip().replace('/', '').replace('-', '')
    if len(s) == 6 and s.isdigit(): return f'{s[:4]}-{s[4:]}'
    if len(s) == 5 and s.isdigit(): return f'{int(s[:3]) + 1911}-{s[3:]}'  # 民國年月
    return None


def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None


def main():
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    err, series, files = [], {}, []
    try:
        z = zipfile.ZipFile(io.BytesIO(get(URL)))
        for name in z.namelist():
            if not name.lower().endswith('.csv'): continue
            files.append(name)
            rows = list(csv.reader(io.StringIO(decode(z.read(name)))))
            if not rows: continue
            h = [c.strip() for c in rows[0]]
            for r in rows[1:]:
                if not r: continue
                d = ym(r[0])
                if not d: continue
                for i, col in enumerate(h[1:], 1):
                    if i >= len(r): continue
                    v = r[i].strip()
                    if col == '景氣對策信號':
                        if v and v != '-': series.setdefault(col, {})[d] = v  # 燈號文字（紅燈、黃紅燈…）
                        continue
                    x = num(v)
                    if x is not None: series.setdefault(col, {})[d] = x
    except Exception as e:
        err.append(f'下載或解析失敗：{e}')
    if series:
        S = {k: [[d, v[d]] for d in sorted(v)] for k, v in series.items()}
    else:
        S = old.get('series', {})
    lead = S.get('領先指標不含趨勢指數') or []
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'source': '國家發展委員會「景氣指標及燈號」（data.gov.tw 6099）',
           'license': '政府資料開放授權條款-第1版', 'files': files, 'err': err, 'stale': bool(err) and bool(old),
           'release_note': '國發會約每月下旬公布上月資料；回測時以「資料月份＋1 個月」視為可取得時間',
           'range': [lead[0][0], lead[-1][0]] if lead else None, 'series': S}
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print('ndc', files, {k: (len(v), v[-1]) for k, v in list(S.items())[:30]}, err)


if __name__ == '__main__':
    main()
