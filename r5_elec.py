"""R5 第 3 步：電子類、半導體類股價指數月底值 2010 起（產業研究員；主控代做 2026-12-12）

R5 要回答「是否領先加權指數或電子類股」，repo 內沒有類股指數歷史。
來源：證交所 每日收盤行情 MI_INDEX type=IND（價格指數表，A 級官方），只取每月最後交易日（交易日取自 data/taiex_hist.json）。
輸出 data/r5/elec_m.json：{"d": {"YYYY-MM": {"電子類指數": 值, "半導體類指數": 值}}}；抓不到為 null，不補值。可續跑。
"""
import json, os, re, time, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
P = 'data/r5/elec_m.json'
LIMIT = float(os.environ.get('R5_MINUTES', '40')) * 60
T0 = time.time()
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar R5)'}
WANT = {'電子類指數': ('電子類指數', '電子工業類指數'), '半導體類指數': ('半導體類指數',)}


def get(url):
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return json.loads(r.read().decode('utf-8-sig'))
        except Exception as e:
            last = e; time.sleep(5 + 5 * i)
    raise last


def num(x):
    x = re.sub(r'<[^>]+>', '', str(x)).replace(',', '').strip()
    try: return float(x)
    except ValueError: return None


def parse(j):
    rows = []
    for t in j.get('tables') or []: rows += t.get('data') or []
    for k, v in j.items():
        if k.startswith('data') and isinstance(v, list): rows += v
    out = {}
    for r in rows:
        if not r: continue
        name = re.sub(r'\s+', '', str(r[0]))
        for key, alias in WANT.items():
            if name in alias and key not in out and len(r) > 1: out[key] = num(r[1])
    return out


def main():
    c = json.load(open(P)) if os.path.exists(P) else {'d': {}, 'fail': {}}
    st = []
    days = [r[0] for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None and r[0] >= '2010-01-01']
    me = {}
    for d in days: me[d[:7]] = d
    cur = NOW.strftime('%Y-%m')
    months = sorted(m for m in me if m < cur)
    for m in months:
        if c['d'].get(m, {}).get('電子類指數') is not None or c['fail'].get(m, 0) >= 3: continue
        if time.time() - T0 > LIMIT: st.append('本輪時間到，下輪接續'); break
        d = me[m]
        try:
            j = get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d.replace("-", "")}&type=IND&response=json')
            v = parse(j)
            if v.get('電子類指數') is not None: c['d'][m] = dict(v, date=d)
            else:
                c['fail'][m] = c['fail'].get(m, 0) + 1; st.append(f'{d}: 找不到電子類指數（stat={j.get("stat")}）')
        except Exception as e:
            c['fail'][m] = c['fail'].get(m, 0) + 1; st.append(f'{d}: {type(e).__name__} {str(e)[:60]}')
        time.sleep(3)
    done = sum(1 for m in months if c['d'].get(m, {}).get('電子類指數') is not None)
    c.update(generated_at=NOW.isoformat(timespec='minutes'), grade='A', source='證交所 每日收盤行情 MI_INDEX type=IND（價格指數，每月最後交易日）',
             months=len(months), months_done=done, complete=done + sum(1 for m in months if c['fail'].get(m, 0) >= 3 and m not in c['d']) >= len(months),
             status=st[-40:])
    os.makedirs('data/r5', exist_ok=True)
    json.dump(c, open(P, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(json.dumps({k: c[k] for k in ('months', 'months_done', 'complete')}, ensure_ascii=False), st[:5])


if __name__ == '__main__':
    main()
