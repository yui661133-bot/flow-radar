"""R6 高股息與現金流：官方原始資料抓取（產業研究員；研究用，不是買賣建議）

只用證交所官方資料（A 級），全部存原始欄位，分析由 r6_analyze.py 做：
  1. TWT49U  除權除息計算結果表（2005 起，每年一次請求）→ data/r6/twt49u.json
     每筆：日期、代號、名稱、除權息前收盤價、除權息參考價、權值+息值、權/息
     用途：連續配息年數、每年現金股利、含息報酬調整因子（前收盤／參考價）、填息基準價。
  2. BWIBBU_d 個股日本益比、殖利率及股價淨值比（每月最後交易日，2010 起）→ data/r6/bwibbu.json
     用途：當時公告的殖利率（只用當時已知資料做分組）。
  3. MI_INDEX 每日收盤行情 ALLBUT0999（每月最後交易日，2010 起）→ data/r6/close_m.json
     用途：月底收盤價（含 ETF），算未來 3／6／12 個月含息報酬。
  4. openapi t187ap45_L 上市公司股利分派情形（最新一年）→ data/r6/t187ap45.json
     用途：配息來源（盈餘分配 vs 法定盈餘公積／資本公積）。歷年配息來源要再從公開資訊觀測站補，未補前寫「資料不足」。
  5. STOCK_DAY 個股日成交（候選名單、2016 起、除息當月起逐月抓到填息或滿 12 個月）→ data/r6/px/<代號>.json
     用途：填息天數（收盤價回到除權息前收盤價的交易日數）。

可續跑：每項都有快取，已抓過的日期／月份不重抓；R6_MINUTES 控制本輪時間上限。
抓不到的寫進 status，不補值、不估算。
"""
import json, os, re, ssl, time, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
D = 'data/r6'
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar research)'}
T0 = time.time()
LIMIT = float(os.environ.get('R6_MINUTES', '90')) * 60
SLEEP = 3.2  # 證交所有頻率限制
# 高股息 ETF（只放代號；名稱以證交所回傳為準）
ETF = ['0056', '00878', '00919', '00929', '00713', '00915', '00918', '00900', '00934', '00939', '00940', '00701', '00731', '00730']
STATUS = []


def left():
    return LIMIT - (time.time() - T0)


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40, context=ssl.create_default_context()) as r:
                b = r.read()
            time.sleep(SLEEP)
            return json.loads(b.decode('utf-8-sig'))
        except Exception as e:
            last = e; time.sleep(6 + 6 * i)
    raise last


def load(name, default):
    p = f'{D}/{name}'
    if os.path.exists(p):
        with open(p) as f: return json.load(f)
    return default


def save(name, obj):
    os.makedirs(os.path.dirname(f'{D}/{name}'), exist_ok=True)
    with open(f'{D}/{name}', 'w') as f: json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def num(x):
    if x is None: return None
    s = str(x).replace(',', '').strip()
    try: return float(s)
    except ValueError: return None


def roc(s):
    """'113年01月02日'／'113/01/02' → '2024-01-02'"""
    m = re.findall(r'\d+', str(s))
    if len(m) < 3: return None
    y = int(m[0]); y = y + 1911 if y < 1911 else y
    return f'{y}-{int(m[1]):02d}-{int(m[2]):02d}'


def month_ends(start='2010-01'):
    rows = json.load(open('data/taiex_hist.json'))['rows']
    last = {}
    for r in rows:
        if r[0] >= start + '-01' and r[4] is not None: last[r[0][:7]] = r[0]
    # 當月尚未結束不算月底
    cur = NOW.strftime('%Y-%m')
    return [v for k, v in sorted(last.items()) if k < cur]


# 1. TWT49U
# 2026-12-12 第一輪全部 JSONDecodeError（回應不是 JSON）：改成多組網址輪流試、整年失敗再改逐月查，
# 並把回應開頭記進 status 方便排查。
TWT49U_URLS = [
    'https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={a}&endDate={b}&response=json',
    'https://www.twse.com.tw/exchangeReport/TWT49U?response=json&strDate={a}&endDate={b}',
    'https://www.twse.com.tw/rwd/zh/exchangeReport/TWT49U?startDate={a}&endDate={b}&response=json',
]


def get_raw(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40, context=ssl.create_default_context()) as r:
        b = r.read()
    time.sleep(SLEEP)
    return b.decode('utf-8-sig', 'replace')


def twt49u_query(a, b):
    """回傳 (fields, data) 或 None；試過的網址與回應開頭寫進 STATUS。"""
    for u in TWT49U_URLS:
        url = u.format(a=a, b=b)
        try:
            txt = get_raw(url)
        except Exception as e:
            STATUS.append(f'TWT49U {a}-{b} {url.split("?")[0][-30:]}: {type(e).__name__} {e}'); continue
        try:
            j = json.loads(txt)
        except ValueError:
            STATUS.append(f'TWT49U {a}-{b} {url.split("?")[0][-30:]}: 非 JSON 開頭 {txt[:60]!r}'); continue
        if j.get('stat') == 'OK' and j.get('fields'):
            return j['fields'], j.get('data') or []
        if 'stat' in j and '沒有符合' in str(j.get('stat')):
            return j.get('fields') or [], []
        STATUS.append(f'TWT49U {a}-{b} {url.split("?")[0][-30:]}: {str(j.get("stat"))[:40]}')
    return None


def twt49u_rows(f, data):
    ix = {k: i for i, k in enumerate(f)}
    def g(r, *keys):
        for k in keys:
            for name, i in ix.items():
                if k in name: return r[i]
        return None
    return [[roc(g(r, '資料日期')), str(g(r, '股票代號')).strip(), str(g(r, '名稱')).strip(),
             num(g(r, '除權息前收盤價')), num(g(r, '除權息參考價')), num(g(r, '權值+息值', '權值＋息值')), str(g(r, '權/息')).strip()]
            for r in data]


def twt49u():
    c = load('twt49u.json', {'years': {}, 'fields': None})
    for y in range(2005, NOW.year + 1):
        ys = str(y)
        if c['years'].get(ys) and y < NOW.year: continue
        if left() < 120: break
        end = f'{y}1231' if y < NOW.year else NOW.strftime('%Y%m%d')
        res = twt49u_query(f'{y}0101', end)
        if res is not None:
            c['fields'] = res[0] or c['fields']; c['years'][ys] = twt49u_rows(*res) if res[0] else []
            continue
        # 整年查不到 → 逐月
        rows, ok = [], True
        for m in range(1, 13):
            a = dt.date(y, m, 1)
            if a > NOW.date() or left() < 120: ok = a > NOW.date(); break
            b = min((a + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1), NOW.date())
            r = twt49u_query(a.strftime('%Y%m%d'), b.strftime('%Y%m%d'))
            if r is None: ok = False; break
            if r[0]: c['fields'] = r[0]; rows += twt49u_rows(*r)
        if ok: c['years'][ys] = rows
    c['source'] = '證交所 除權除息計算結果表 TWT49U https://www.twse.com.tw/zh/trading/exright/twt49u.html'
    c['row'] = ['日期', '代號', '名稱', '除權息前收盤價', '除權息參考價', '權值+息值', '權/息']
    c['generated_at'] = NOW.isoformat(timespec='minutes')
    save('twt49u.json', c)
    return c


# 2 & 3. 月底殖利率與收盤
def monthly():
    bw = load('bwibbu.json', {'d': {}})
    cl = load('close_m.json', {'d': {}})
    for d in month_ends():
        if left() < 60: break
        ymd = d.replace('-', '')
        if d not in bw['d']:
            try:
                j = get(f'https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={ymd}&selectType=ALL&response=json')
                f = j.get('fields') or []
                if j.get('stat') == 'OK' and f:
                    ic = next(i for i, k in enumerate(f) if '代號' in k)
                    iy = next(i for i, k in enumerate(f) if '殖利率' in k)
                    iyr = next((i for i, k in enumerate(f) if '股利年度' in k), None)
                    bw['d'][d] = {str(r[ic]).strip(): [num(r[iy]), (r[iyr] if iyr is not None else None)] for r in j['data']}
                else:
                    STATUS.append(f'BWIBBU_d {d}: {j.get("stat")}'); bw['d'][d] = None
            except Exception as e:
                STATUS.append(f'BWIBBU_d {d}: {type(e).__name__} {e}')
        if d not in cl['d']:
            try:
                j = get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ymd}&type=ALLBUT0999&response=json')
                out = None
                for t in (j.get('tables') or []):
                    f = t.get('fields') or []
                    if any('證券代號' in k for k in f) and any('收盤價' in k for k in f):
                        ic = next(i for i, k in enumerate(f) if '證券代號' in k); ip = next(i for i, k in enumerate(f) if '收盤價' in k)
                        out = {str(r[ic]).strip(): num(r[ip]) for r in t['data']}
                # 舊格式（data9 等）
                if out is None:
                    for k, v in j.items():
                        if k.startswith('fields') and any('證券代號' in x for x in v) and any('收盤價' in x for x in v):
                            dk = 'data' + k[6:]; ic = next(i for i, x in enumerate(v) if '證券代號' in x); ip = next(i for i, x in enumerate(v) if '收盤價' in x)
                            out = {str(r[ic]).strip(): num(r[ip]) for r in j.get(dk, [])}
                if out: cl['d'][d] = out
                else: STATUS.append(f'MI_INDEX {d}: 找不到收盤表 ({j.get("stat")})'); cl['d'][d] = None
            except Exception as e:
                STATUS.append(f'MI_INDEX {d}: {type(e).__name__} {e}')
    bw.update(source='證交所 個股日本益比、殖利率及股價淨值比 BWIBBU_d（每月最後交易日）', row=['殖利率(%)', '股利年度'], generated_at=NOW.isoformat(timespec='minutes'))
    cl.update(source='證交所 每日收盤行情 MI_INDEX ALLBUT0999（每月最後交易日，未還原）', generated_at=NOW.isoformat(timespec='minutes'))
    save('bwibbu.json', bw); save('close_m.json', cl)
    return bw, cl


# 4. 配息來源（最新一年）
def t187():
    try:
        j = get('https://openapi.twse.com.tw/v1/opendata/t187ap45_L')
        save('t187ap45.json', {'generated_at': NOW.isoformat(timespec='minutes'), 'source': '證交所 OpenAPI t187ap45_L 上市公司股利分派情形', 'rows': j})
    except Exception as e:
        STATUS.append(f't187ap45_L: {type(e).__name__} {e}')


# 5. 填息：候選名單的除息後日收盤
def candidates(tw, bw):
    last = max((k for k, v in bw['d'].items() if v), default=None)
    pay = {}
    for y, rows in tw['years'].items():
        for r in rows or []:
            if r[5] and r[5] > 0: pay.setdefault(r[1], set()).add(int(y))
    stocks = []
    if last:
        for code, (yld, _) in bw['d'][last].items():
            yrs = pay.get(code, set())
            if yld and yld >= 5 and len([y for y in yrs if y >= NOW.year - 10]) >= 8: stocks.append((yld, code))
    stocks = [c for _, c in sorted(stocks, reverse=True)[:60]]
    return ETF + [c for c in stocks if c not in ETF]


def fill(tw, bw):
    codes = candidates(tw, bw)
    ev = {}
    for y, rows in tw['years'].items():
        if int(y) < 2016: continue
        for r in rows or []:
            if r[1] in codes and r[0] and r[3]: ev.setdefault(r[1], []).append(r)
    done = 0
    for code in codes:
        p = load(f'px/{code}.json', {'m': {}})
        cur = NOW.strftime('%Y-%m')
        for r in sorted(ev.get(code, [])):
            d0 = dt.date.fromisoformat(r[0])
            for k in range(13):
                m = (d0.replace(day=1) + dt.timedelta(days=32 * k)).replace(day=1)
                key = m.strftime('%Y-%m')
                if key > cur or left() < 60: break
                if key not in p['m'] or key == cur:
                    try:
                        j = get(f'https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={key.replace("-", "")}01&stockNo={code}&response=json')
                        if j.get('stat') == 'OK':
                            f = j['fields']; ic = next(i for i, x in enumerate(f) if '收盤價' in x)
                            p['m'][key] = [[roc(x[0]), num(x[ic])] for x in j['data']]
                        else:
                            p['m'][key] = []
                        done += 1
                    except Exception as e:
                        STATUS.append(f'STOCK_DAY {code} {key}: {type(e).__name__} {e}'); break
                # 收盤回到除權息前收盤價即填息，不必再往後抓
                if any(x[0] and x[0] > r[0] and x[1] is not None and x[1] >= r[3] for x in p['m'].get(key) or []): break
        p.update(source='證交所 STOCK_DAY 個股日成交（未還原收盤）', generated_at=NOW.isoformat(timespec='minutes'))
        save(f'px/{code}.json', p)
        if left() < 60: break
    return codes, done


if __name__ == '__main__':
    os.makedirs(D, exist_ok=True)
    tw = twt49u()
    t187()
    bw, cl = monthly()
    codes, n = fill(tw, bw)
    need_m = len(month_ends())
    st = {'generated_at': NOW.isoformat(timespec='minutes'), 'twt49u_years': len([y for y, v in tw['years'].items() if v]),
          'month_ends': need_m, 'bwibbu_done': len([1 for v in bw['d'].values() if v]), 'close_done': len([1 for v in cl['d'].values() if v]),
          'candidates': codes, 'stock_day_requests_this_round': n, 'complete': False, 'status': STATUS[-80:]}
    # 除權息年表至少要有 2010 起各年（分組回測與連續配息年數都靠它），否則不算完成
    st['complete'] = st['bwibbu_done'] + 3 >= need_m and st['close_done'] + 3 >= need_m and st['twt49u_years'] >= NOW.year - 2010 and left() > 60
    save('status.json', st)
    print(json.dumps({k: v for k, v in st.items() if k != 'candidates'}, ensure_ascii=False)[:1500])
