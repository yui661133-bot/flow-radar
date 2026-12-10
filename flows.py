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
    """數值解析：無法解析（'--'、空白、None）回傳 None，不當成 0"""
    try:
        v = float(str(x).replace(',', '').strip())
        return v
    except Exception: return None

def col(fields, *keys):
    for i, f in enumerate(fields):
        if all(k in f for k in keys): return i
    raise KeyError(keys)

def trading_days(n):
    d, out = NOW.date(), []
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d -= dt.timedelta(days=1)
    return out

IMAP_CACHE = 'data/industry_map.json'
IMAP_MIN = {'twse': 500, 'tpex': 400}  # 少於此檔數視為抓取不完整


def company_map():
    """官方產業別。v38.9：每個市場抓取成功就寫入快取；失敗或不完整時沿用上次成功的快取，
    避免整個市場被歸到「其他」（12/10 18:33 上櫃逾時，899 檔上櫃股被歸為其他）。"""
    try: cache = json.load(open(IMAP_CACHE, encoding='utf-8'))
    except Exception: cache = {}
    srcs = {'twse': ('上市', 'https://openapi.twse.com.tw/v1/opendata/t187ap03_L', '公司代號', '產業別'),
            'tpex': ('上櫃', 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O', 'SecuritiesCompanyCode', 'SecuritiesIndustryCode')}
    m, fresh = {}, False
    for mkt, (label, url, kc, ki) in srcs.items():
        try:
            rows = jget(url)
            got = {r[kc].strip(): IND.get(str(r.get(ki, '')).strip().zfill(2), '其他') for r in rows}
            if len(got) < IMAP_MIN[mkt]: raise ValueError(f'只取得 {len(got)} 檔')
            cache[mkt] = {'generated_at': NOW.isoformat(timespec='minutes'), 'map': got}; fresh = True
            m.update(got)
        except Exception as e:
            old = cache.get(mkt) or {}
            if old.get('map'):
                m.update(old['map']); LOG.append(f'{label}產業對照失敗：{e}；改用快取（{old.get("generated_at")}）')
            else: LOG.append(f'{label}產業對照失敗：{e}；無快取，該市場個股歸「其他」')
    if fresh:
        tmp = IMAP_CACHE + '.tmp'
        json.dump(cache, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, IMAP_CACHE)
    return m

def tables(j):
    return [t for t in (j.get('tables') or []) if t.get('fields')]

def twse_day(day):
    """上市：T86 三大法人買賣超股數 + MI_INDEX 當日收盤價 → {code: [名稱, 外資, 投信, 自營, 收盤]}；休市回 None"""
    j = jget(f'https://www.twse.com.tw/rwd/zh/fund/T86?date={day:%Y%m%d}&selectType=ALLBUT0999&response=json')
    if j.get('stat') != 'OK' or not j.get('data'): return None
    f = j['fields']
    iF, iT, iA = col(f, '外陸資買賣超股數', '不含'), col(f, '投信買賣超股數'), col(f, '三大法人買賣超股數')
    time.sleep(3.2)
    px = {}
    q = jget(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={day:%Y%m%d}&type=ALLBUT0999&response=json')
    for t in tables(q):
        if '證券代號' in t['fields'] and '收盤價' in t['fields']:
            ic, ip = t['fields'].index('證券代號'), t['fields'].index('收盤價')
            px = {r[ic].strip(): num(r[ip]) for r in t['data']}
    out = {}
    for r in j['data']:
        c = r[0].strip(); F, T, A = num(r[iF]), num(r[iT]), num(r[iA])
        D = None if None in (A, F, T) else A - F - T  # 自營商＝三大法人合計 − 外資 − 投信（任一缺值 → null）
        out[c] = [r[1].strip(), F, T, D, px.get(c)]
    return out

def tpex_day(day):
    """上櫃：三大法人買賣明細 + 上櫃收盤行情（同一交易日）"""
    j = jget(f'https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={day:%Y/%m/%d}&response=json')
    T = [t for t in tables(j) if t.get('data')]
    if j.get('stat') not in ('ok', 'OK') or not T: return None
    time.sleep(3.2)
    q = jget(f'https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={day:%Y/%m/%d}&type=EW&response=json')
    px = {}
    for t in tables(q):
        if t['fields'] and t['fields'][0].strip() == '代號' and any('收盤' in x for x in t['fields']):
            ip = [i for i, x in enumerate(t['fields']) if '收盤' in x][0]
            px = {r[0].strip(): num(r[ip]) for r in t['data']}
    out = {}
    # 欄位：代號, 名稱, [外資不含外資自營商 買/賣/超], [外資自營商], [外資合計], [投信], [自營自行], [自營避險], [自營合計], 三大法人合計
    for r in T[0]['data']:
        if len(r) < 24: continue
        c = r[0].strip()
        out[c] = [r[1].strip(), num(r[4]), num(r[13]), num(r[22]), px.get(c)]
    return out

CACHE = 'data/t86'
MAX_NEW = int(os.environ.get('FLOWS_MAX_NEW_DAYS', '25'))

def load_days(n=60):
    """逐交易日快取 data/t86/YYYY-MM-DD.json：{twse:{...}, tpex:{...}} 或 {closed:true}；每次最多補 MAX_NEW 天"""
    os.makedirs(CACHE, exist_ok=True)
    days, fetched = {}, 0
    for d in trading_days(n + 20):
        if len(days) >= n: break
        f = f'{CACHE}/{d}.json'; c = {}
        if os.path.exists(f):
            try: c = json.load(open(f, encoding='utf-8'))
            except Exception: c = {}
        if c.get('closed'): continue
        need = [m for m in ('twse', 'tpex') if not c.get(m)]
        if need and fetched < MAX_NEW:
            fetched += 1
            for m in need:
                try:
                    v = twse_day(d) if m == 'twse' else tpex_day(d)
                    if v: c[m] = v
                except Exception as e: LOG.append(f'{m} {d} 失敗：{e}')
                time.sleep(3.2)
            if not c.get('twse') and not c.get('tpex') and d < NOW.date() - dt.timedelta(days=1) and not [x for x in LOG if str(d) in x]:
                c = {'closed': True}  # 過去平日兩市都無資料且無錯誤 → 休市
            tmp = f + '.tmp'; json.dump(c, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); os.replace(tmp, f)
        if c.get('twse') or c.get('tpex'): days[d.isoformat()] = c
    for x in sorted(os.listdir(CACHE))[:-400]: os.remove(f'{CACHE}/{x}')  # 保留約 400 個日曆檔
    return days

def ssum(a):
    """期間加總：任一天缺值就回傳 None（v35：不再把缺值當 0、不把部分天數當完整期間）"""
    if not a or any(x is None for x in a): return None
    return round(sum(a), 2)

def foreign_flows(cmap):
    days = load_days(60)
    if not days: return None
    dates = sorted(days)[::-1]; N = len(dates)
    def val(sh, px): return None if sh is None or px is None else round(sh * px / 1e8, 2)  # 億元：當日股數 × 當日收盤價（估算）
    stocks = {}
    for k, d in enumerate(dates):
        for mkt in ('twse', 'tpex'):
            for code, (name, f, t, dl, px) in (days[d].get(mkt) or {}).items():
                s = stocks.setdefault(code, {'c': code, 'n': name, 'mkt': '上市' if mkt == 'twse' else '上櫃',
                                             'ind': 'ETF' if code.startswith('00') else cmap.get(code, '其他'),
                                             'f': [None] * N, 't': [None] * N, 'd': [None] * N})
                s['f'][k], s['t'][k], s['d'][k] = val(f, px), val(t, px), val(dl, px)
    for s in stocks.values():
        for x in ('f', 't', 'd'):
            a = s[x]; s[x + '1'] = a[0]
            for w in (5, 20, 60): s[f'{x}{w}'] = ssum(a[:w]) if N >= w else None
        streak = 0
        for v in s['f']:
            if v is None: break
            if v > 0 and streak >= 0: streak += 1
            elif v < 0 and streak <= 0: streak -= 1
            else: break
        s['streak'] = streak
    inds = {}
    KS = ('f1', 'f5', 'f20', 'f60', 't1', 't5', 't20', 't60', 'd1', 'd5', 'd20', 'd60')
    for s in stocks.values():
        g = inds.setdefault(s['ind'], dict({k: None for k in KS}, ind=s['ind'], n=0, n_otc=0,
                                           daily=[None] * N, tdaily=[None] * N, ddaily=[None] * N, n_ok={k: 0 for k in KS}))
        for k in KS:
            if s[k] is not None: g[k] = round((g[k] or 0) + s[k], 2); g['n_ok'][k] += 1
        for arr, src in (('daily', 'f'), ('tdaily', 't'), ('ddaily', 'd')):
            g[arr] = [a if b is None else round((a or 0) + b, 2) for a, b in zip(g[arr], s[src])]
        g['n'] += 1; g['n_otc'] += s['mkt'] == '上櫃'
    for g in inds.values():
        g['daily60'] = g['daily']; g['daily'] = g['daily'][:20]; g['tdaily'] = g['tdaily'][:20]
    top = sorted([s for s in stocks.values() if s['f20'] is not None], key=lambda s: s['f20'])
    keep = top[:25] + top[-25:][::-1]
    for s in stocks.values(): s.pop('d', None); s['f'] = s['f'][:20]
    for s in keep: s.pop('t', None)
    has = {m: sum(1 for d in dates if days[d].get(m)) for m in ('twse', 'tpex')}
    scope = '上市＋上櫃' if has['tpex'] >= N * 0.9 else '僅上市（上櫃資料不足）' if has['tpex'] == 0 else f'上市＋部分上櫃（{has["tpex"]}/{N} 日）'
    return {'dates': dates, 'industries': sorted(inds.values(), key=lambda g: -(g['f20'] or 0)), 'top_buy': top[-25:][::-1], 'top_sell': top[:25],
            'scope': scope, 'coverage': {'days': N, 'twse_days': has['twse'], 'tpex_days': has['tpex'], 'need_days': 60,
                                         'stocks': len(stocks), 'complete': {w: sum(1 for s in stocks.values() if s[f'f{w}'] is not None) for w in (5, 20, 60)}},
            'rule': '個股期間加總需每一天都有資料；缺任一天該股不列入該期間（不當 0）。產業合計＝期間完整的個股加總，n_ok 為列入檔數。',
            'estimated': True,
            'note': '金額＝各交易日買賣超股數 × 當日收盤價（估算，C 類；非實際成交金額）；當日無收盤價者不計入；ETF 另列',
            'source': 'TWSE T86、MI_INDEX、t187ap03_L；TPEx 三大法人買賣明細、上櫃收盤行情、mopsfin_t187ap03_O'}

def qfii(codes):
    url = f'https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS?selectType=ALLBUT0999&response=json'
    try:
        j = jget(url); f = j['fields']; i = col(f, '全體外資', '持股比率')
        return {r[0].strip(): num(r[i]) for r in j['data'] if r[0].strip() in codes}, j.get('date')
    except Exception as e:
        LOG.append(f'外資持股比失敗：{e}'); return {}, None

def tdcc(px=None, names=None):
    """集保股權分散表（TDCC opendata 1-5）：級距 1–15 為持股分級，15 = 1,000,001 股以上（千張大戶），
    16 = 差異數調整，17 = 合計。缺少的級距保持 null，不補 0。
    全市場千張大戶占比提供三種彙總：股數加權（Σ大戶股數 ÷ Σ集保股數）、市值加權（以最新收盤價）、個股等權（各股比例平均）。
    大戶持股比例變化 ≠ 主力淨買超：可能來自股權移轉、增資、集保轉換或帳戶合併。
    另外每週存一份個股快照到 data/tdcc/（官方只提供最新一週，所以歷史從開始存檔那週起累積），並做級距加總驗證。"""
    url = 'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5'
    try:
        rows = list(csv.reader(io.StringIO(get(url))))[1:]
        per, date = {}, rows[0][0].strip() if rows else None
        for r in rows:
            if len(r) < 6: continue
            try: lv = int(r[2])
            except Exception: continue
            code, ppl, sh, pct = r[1].strip(), num(r[3]), num(r[4]), num(r[5])
            d = per.setdefault(code, {'lv': {}, 'sh_tot': None, 'ppl_tot': None, 'adj': None})
            if 1 <= lv <= 15: d['lv'][lv] = (sh, pct, ppl)
            if lv == 16: d['adj'] = sh
            if lv == 17: d['sh_tot'], d['ppl_tot'] = sh, ppl
        out = {}
        for c, d in per.items():
            L = d['lv']; big = L.get(15)
            small_lv = [L.get(i) for i in range(1, 9)]
            out[c] = {'big': big[1] if big else None, 'sh_big': big[0] if big else None, 'sh_tot': d['sh_tot'],
                      'small': round(sum(x[1] for x in small_lv), 2) if all(x and x[1] is not None for x in small_lv) else None,
                      'ppl': d['ppl_tot'], 'ppl_big': big[2] if big else None, 'levels': len(L)}
        stk = {c: d for c, d in out.items() if not c.startswith('00') and d['sh_big'] is not None and d['sh_tot']}
        tb, tt = sum(d['sh_big'] for d in stk.values()), sum(d['sh_tot'] for d in stk.values())
        px = px or {}
        mv = [(d['sh_big'] * px[c], d['sh_tot'] * px[c]) for c, d in stk.items() if px.get(c)]
        agg = {'share_weighted': round(tb / tt * 100, 2) if tt else None,
               'mcap_weighted': round(sum(a for a, _ in mv) / sum(b for _, b in mv) * 100, 2) if mv else None,
               'equal_weighted': round(sum(d['big'] for d in stk.values() if d['big'] is not None) / len(stk), 2) if stk else None,
               'n_stocks': len(stk), 'n_priced': len(mv)}
        try: tdcc_archive(date, per, out, stk, agg, px, names or {})
        except Exception as e: LOG.append(f'集保存檔失敗：{e}')
        return out, date, agg
    except Exception as e:
        LOG.append(f'集保失敗：{e}'); return {}, None, None

def tdcc_verify(per):
    """級距驗證：① 級距 1–15 股數＋差異數調整 = 合計；② 級距 1–15 比例加總 ≈ 100%；③ 15 個級距是否齊全。"""
    n = ok_sh = ok_pct = full = 0; bad = []
    var = {'adj_add': 0, 'adj_sub': 0, 'adj_excl': 0, 'bad_with_adj': 0}
    for c, d in per.items():
        if c.startswith('00') or d['sh_tot'] is None or not d['lv']: continue
        n += 1
        L = d['lv']; ssum = sum(x[0] for x in L.values() if x[0] is not None) + (d['adj'] or 0)
        psum = sum(x[1] for x in L.values() if x[1] is not None)
        a = abs(ssum - d['sh_tot']) <= max(1, d['sh_tot'] * 1e-6); b = abs(psum - 100) <= 0.5
        ok_sh += a; ok_pct += b; full += len(L) == 15
        # v37 診斷：不放寬容許誤差，只記錄「差異數調整」三種處理方式各有幾檔對得上，用來判斷那 43 檔不符的原因
        raw = ssum - (d['adj'] or 0); tol = max(1, d['sh_tot'] * 1e-6)
        for k, v in (('adj_add', raw + (d['adj'] or 0)), ('adj_sub', raw - (d['adj'] or 0)), ('adj_excl', raw)):
            var[k] += abs(v - d['sh_tot']) <= tol
        if not a and d['adj']: var['bad_with_adj'] += 1
        if not (a and b) and len(bad) < 15: bad.append({'c': c, 'sh_diff': ssum - d['sh_tot'], 'pct_sum': round(psum, 2), 'adj': d['adj'], 'levels': len(L)})
    return {'n': n, 'ok_shares': ok_sh, 'ok_pct': ok_pct, 'full_levels': full, 'bad': bad, 'variants': var,
            'rule': '級距 1–15 股數＋差異數調整＝合計（容許 1 股或百萬分之一）；比例加總 100%±0.5；15 級距齊全'}

def tdcc_archive(date, per, out, stk, agg, px, names):
    """每週一檔 data/tdcc/YYYYMMDD.json：{代號: [千張大戶%, 小股東(≤50張)%, 股東人數, 千張大戶人數]}；
    data/tdcc/index.json：每週全市場彙總、驗證結果、與上週比較的增減家數。"""
    if not date: return
    os.makedirs('data/tdcc', exist_ok=True)
    fp = f'data/tdcc/{date}.json'
    snap = {c: [d['big'], d['small'], d['ppl'], d['ppl_big']] for c, d in out.items() if d['big'] is not None}
    json.dump(snap, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    try: idx = json.load(open('data/tdcc/index.json', encoding='utf-8'))
    except Exception: idx = {'weeks': {}}
    weeks = sorted(set(list(idx['weeks']) + [date]))
    prev = [w for w in weeks if w < date]
    chg = None
    if prev:
        try:
            p = json.load(open(f'data/tdcc/{prev[-1]}.json', encoding='utf-8'))
            ds = [(snap[c][0] - p[c][0]) for c in snap if c in p and c in stk and p[c][0] is not None]
            pp = [(snap[c][2] - p[c][2]) for c in snap if c in p and c in stk and p[c][2] and snap[c][2]]
            chg = {'prev': prev[-1], 'n': len(ds), 'big_up': sum(1 for x in ds if x > 0.05), 'big_dn': sum(1 for x in ds if x < -0.05),
                   'ppl_up': sum(1 for x in pp if x > 0), 'ppl_dn': sum(1 for x in pp if x < 0)}
            # 個股週變化前段班：只看有收盤價的普通股、集保市值 ≥ 50 億，避免小型股雜訊
            mv = []
            for c in snap:
                if c not in stk or c not in p or not px.get(c) or p[c][0] is None: continue
                cap = stk[c]['sh_tot'] * px[c] / 1e8
                if cap < 50: continue
                dppl = (snap[c][2] / p[c][2] - 1) * 100 if p[c][2] and snap[c][2] else None
                mv.append([c, names.get(c, ''), snap[c][0], round(snap[c][0] - p[c][0], 2), None if dppl is None else round(dppl, 2), round(cap)])
            chg['top_up'] = sorted([x for x in mv if x[3] > 0], key=lambda x: -x[3])[:15]
            chg['top_dn'] = sorted([x for x in mv if x[3] < 0], key=lambda x: x[3])[:15]
            chg['concentrate'] = sum(1 for x in mv if x[3] > 0.05 and x[4] is not None and x[4] < 0)
            chg['disperse'] = sum(1 for x in mv if x[3] < -0.05 and x[4] is not None and x[4] > 0)
            chg['n_cap50'] = len(mv)
        except Exception as e: LOG.append(f'集保週比較失敗：{e}')
    tot_ppl = sum(d['ppl'] for d in stk.values() if d['ppl'])
    idx['weeks'][date] = dict(agg, ppl_total=tot_ppl, verify=tdcc_verify(per), chg=chg)
    idx.update({'generated_at': NOW.isoformat(timespec='seconds'), 'latest': date, 'n_weeks': len(idx['weeks']),
                'source': 'TDCC 集保戶股權分散表（opendata id=1-5）', 'url': 'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5',
                'note': '官方開放資料只提供最新一週，本站從開始存檔那週起每週累積；千張大戶＝級距 15（1,000,001 股以上）；大戶比例變化不等於主力買超。'})
    json.dump(idx, open('data/tdcc/index.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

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

# 依頻率指定起始日：日資料 2015 起、週資料 2005 起、月／季資料 1990 起（各序列實際範圍以回傳為準，寫入 range）
FRED_START = {'D': '2015-01-01', 'W': '2005-01-01', 'M': '1990-01-01', 'Q': '1990-01-01'}
FRED_FREQ = {'DGS10': 'D', 'DGS2': 'D', 'T10Y3M': 'D', 'BAMLH0A0HYM2': 'D', 'BAMLH0A3HYC': 'D', 'BAMLC0A4CBBB': 'D', 'VIXCLS': 'D',
             'STLFSI4': 'W', 'NFCI': 'W', 'ICSA': 'W', 'CCSA': 'W', 'WRMFNS': 'W', 'TOTCI': 'W',
             'UNRATE': 'M', 'FEDFUNDS': 'M', 'REVOLSL': 'M', 'DRTSCILM': 'Q', 'DRTSCLCC': 'Q'}

def fred_hist(sid):
    fq = FRED_FREQ.get(sid, 'M')
    url = 'https://api.stlouisfed.org/fred/series/observations?' + urllib.parse.urlencode(
        {'series_id': sid, 'api_key': FRED_KEY, 'file_type': 'json', 'observation_start': FRED_START[fq]})
    for k in range(3):
        try: obs = jget(url)['observations']; break
        except Exception:
            if k == 2: raise
            time.sleep(5)
    return fq, [[o['date'], float(o['value'])] for o in obs if o['value'] != '.']

def bfi82u(dates):
    """證交所 BFI82U 三大法人買賣金額統計（上市官方總額，億元）；逐日快取 data/bfi82u/。"""
    os.makedirs('data/bfi82u', exist_ok=True); out = []
    for d in dates[:60]:
        fp = f'data/bfi82u/{d}.json'; rows = None
        if os.path.exists(fp):
            try: rows = json.load(open(fp, encoding='utf-8'))
            except Exception: rows = None
        if rows is None:
            try:
                j = jget(f'https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={d.replace("-", "")}&response=json')
                if j.get('stat') != 'OK' or not j.get('data'): continue
                rows = {r[0].strip(): num(r[3]) for r in j['data']}
                json.dump(rows, open(fp, 'w', encoding='utf-8'), ensure_ascii=False); time.sleep(0.4)
            except Exception as e:
                LOG.append(f'BFI82U {d} 失敗：{e}'); continue
        g = lambda *ks: next((rows[k] for k in rows if any(x in k for x in ks)), None)
        f = g('外資及陸資'); fd = next((v for k, v in rows.items() if k.startswith('外資自營商')), None); t = g('投信'); dl = [v for k, v in rows.items() if k.startswith('自營商') and v is not None]
        e = lambda v: None if v is None else round(v / 1e8, 2)
        out.append({'d': d, 'f': e(None if f is None else f + (fd or 0)), 't': e(t), 'd_': e(sum(dl) if dl else None), 'tot': e(g('合計'))})
    return {'rows': out, 'scope': '上市', 'unit': '億元', 'official': True,
            'source': 'TWSE BFI82U 三大法人買賣金額統計表', 'url': 'https://www.twse.com.tw/zh/trading/foreign/bfi82u.html',
            'note': '外資＝外資及陸資（不含外資自營商）＋外資自營商；官方實際成交金額，A 類'} if out else None

def main():
    os.makedirs('data/history', exist_ok=True)
    series = {}
    try: prev = json.load(open('data/series.json', encoding='utf-8')).get('series', {})
    except Exception: prev = {}
    if FRED_KEY:
        for sid, (name, unit) in FRED_SERIES.items():
            try:
                fq, obs = fred_hist(sid)
                series[sid] = {'name': name, 'unit': unit, 'src': f'FRED／{sid}', 'url': f'https://fred.stlouisfed.org/series/{sid}', 'freq': fq,
                               'range': [obs[0][0], obs[-1][0]] if obs else None, 'obs': obs}
            except Exception as e:
                LOG.append(f'FRED {sid} 失敗：{e}')
                if sid in prev: series[sid] = dict(prev[sid], stale=True)  # 保留上次有效資料並標記過期
    cmap = company_map()
    ff = foreign_flows(cmap)
    codes = {s['c'] for s in (ff['top_buy'] + ff['top_sell'])} if ff else set()
    q, qdate = qfii(codes)
    lastpx = {}
    if ff:
        dd = load_days(1)
        for c in dd.values():
            for m in ('twse', 'tpex'): lastpx.update({k: v[4] for k, v in (c.get(m) or {}).items() if v[4]})
    names = {}
    try:
        for c in (dd.values() if ff else []):
            for m in ('twse', 'tpex'): names.update({k: v[0] for k, v in (c.get(m) or {}).items() if v and v[0]})
    except Exception: pass
    td, tddate, agg = tdcc(lastpx, names)
    big_mkt = agg and agg['share_weighted']
    if ff:
        for s in ff['top_buy'] + ff['top_sell']:
            s['qfii'] = q.get(s['c']); t = td.get(s['c'], {})
            s['big'], s['small'] = t.get('big'), t.get('small')
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'foreign': ff, 'qfii_date': qdate,
           'tdcc_date': tddate, 'tdcc_big_market': big_mkt, 'tdcc_agg': agg,
           'tdcc_note': '千張大戶＝持股分級 15（1,000,001 股以上）；全市場比例為股數加權（另附市值加權、個股等權）；大戶持股變化不等於主力淨買超', 'taifex': taifex(), 'bfi82u': bfi82u(ff['dates']) if ff else None, 'log': LOG}
    json.dump(out, open('data/flows.json', 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'generated_at': out['generated_at'], 'series': series}, open('data/series.json', 'w', encoding='utf-8'), ensure_ascii=False)
    print('flows ok' if ff else 'flows missing', len(series), 'series;', LOG)

if __name__ == '__main__':
    main()
