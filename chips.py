"""資金星盤：台指期籌碼歷史（TAIFEX 官方下載檔，免費）
每月一檔 data/chips/YYYY-MM.json；每次執行重抓當月與上月，並往回補最多 BACKFILL 個「覆蓋率不足」的月份（最早到 2015-01）。

欄位（每個交易日）：
  tx_f / tx_t / tx_d  臺股期貨 外資、投信、自營 未平倉 [多, 空, 淨]（口）
  mtx / tmf           小台、微台：
                        inst_net    三大法人淨未平倉（外資＋投信＋自營，三類齊全才計算）
                        oi          全市場未平倉（一般交易時段、全部契約月份含週契約、不含價差委託列）
                        noninst_net 非法人淨部位代理指標 = −inst_net（口）
                        ratio       非法人淨部位代理指標 ÷ 全市場未平倉（%）
                        who         實際取得的法人類別，例如 ["外資","投信","自營商"]
  opt_f               臺指選擇權 外資 c / p：[買方未平倉, 賣方未平倉, 淨額, 契約金額淨額(千元)]；買賣任一缺值 → 淨額 null
  pc                  P/C 比：[成交量比 %, 未平倉比 %]
  big                 臺股期貨全部月份 前五大／前十大交易人 [買, 賣, 買, 賣, 全市場未沖銷部位]
  bigs                同上，限「特定法人」（前五特法／前十特法）

統計限制（非法人淨部位代理指標）：
  - 非三大法人 ≠ 散戶：包含期貨自營以外的法人、外資以外的境外帳戶、大額自然人與造市者。
  - 三大法人資料為各身份別「全部契約月份」合計；分母取同一交易日、同一商品、一般交易時段的全部月份未平倉，
    兩者統計範圍一致，但期交所三大法人資料不含盤後交易時段新增部位的拆分，屬代理指標而非精確散戶部位。

寫入規則：
  - 欄位層級合併：新抓到的有效值覆蓋舊值；新資料缺值時保留舊有有效值，絕不以缺值覆蓋。
  - 原子寫入：先寫暫存檔再 os.replace。
  - 每月 _meta：updated、fails（本次失敗的來源與時間）、coverage（各指標 實際筆數／應有筆數，未上市為 n/a）。
"""
import csv, io, json, os, time, datetime as dt, urllib.request, urllib.parse
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'}
BACKFILL = int(os.environ.get('CHIPS_BACKFILL', '18')); LOG = []
WHO = ('外資', '投信', '自營商')
# 商品上市日：之前屬「不適用」，不計為缺失
LISTED = {'tmf': '2024-07-29', 'mtx': '2001-04-09'}
# 期交所下載專區「三大法人」僅提供近約 3 年；更早月份屬來源不提供
COV_KEYS = ('tx_f', 'tx_t', 'tx_d', 'mtx', 'tmf', 'opt_f', 'pc', 'big', 'bigs', 'tx_px')
COMPLETE = 0.95

def down(url, p):
    for k in range(4):  # 期交所偶爾回 520／逾時：退避重試
        try:
            r = urllib.request.Request(url, data=urllib.parse.urlencode(p).encode(), headers=UA)
            with urllib.request.urlopen(r, timeout=60) as f: b = f.read()
            break
        except Exception:
            if k == 3: raise
            time.sleep(8 * (k + 1))
    for enc in ('utf-8', 'cp950'):
        try: t = b.decode(enc); break
        except Exception: continue
    else: t = b.decode('utf-8', 'ignore')
    rows = list(csv.reader(io.StringIO(t)))
    if not rows or len(rows[0]) < 3: return []
    h = [x.strip() for x in rows[0]]
    return [dict(zip(h, [c.strip() for c in r])) for r in rows[1:] if len(r) >= len(h) - 1]

def n(x):
    try: return float(str(x).replace(',', ''))
    except Exception: return None

def sub(a, b):
    return None if a is None or b is None else a - b

def who_of(s):
    s = s or ''
    return '外資' if '外資' in s else '投信' if '投信' in s else '自營商' if '自營' in s else None

def calendar(y, m):
    """官方交易日曆：證交所 FMTQIK（每日市場成交資訊）列出當月每個交易日；與期交所交易日相同。失敗回 None。"""
    for k in range(3):
        try:
            r = urllib.request.Request(f'https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={y}{m:02d}01&response=json', headers=UA)
            with urllib.request.urlopen(r, timeout=40) as f: j = json.loads(f.read().decode('utf-8'))
            if j.get('stat') != 'OK': return []
            out = []
            for row in j.get('data') or []:
                a = row[0].strip().split('/')
                out.append(f'{int(a[0]) + 1911}-{int(a[1]):02d}-{int(a[2]):02d}')
            return sorted(out)
        except Exception:
            time.sleep(5 * (k + 1))
    return None

def month(y, m):
    """回傳 (資料 dict, 失敗來源 list, 來源空檔 set)"""
    a = dt.date(y, m, 1); b = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    if b > NOW.date(): b = NOW.date()
    p = {'queryStartDate': f'{a:%Y/%m/%d}', 'queryEndDate': f'{b:%Y/%m/%d}'}
    D = {}; fails = []; empty = set()
    day = lambda d: D.setdefault(d.replace('/', '-'), {})
    try:
        R = down('https://www.taifex.com.tw/cht/3/futContractsDateDown', dict(p, commodityId=''))
        if R and not any(who_of(r.get('身份別') or r.get('身分別')) for r in R): LOG.append(f'{y}-{m} 三大法人欄位：{list(R[0].items())[:4]}')
        if not R: empty.add('inst')
        for r in R:
            nm, w, d = r.get('商品名稱'), who_of(r.get('身份別') or r.get('身分別')), r.get('日期')
            L, S = n(r.get('多方未平倉口數')), n(r.get('空方未平倉口數'))
            if not w or not d or L is None or S is None: continue
            if nm == '臺股期貨':
                day(d)[{'外資': 'tx_f', '投信': 'tx_t', '自營商': 'tx_d'}[w]] = [L, S, L - S]
            elif nm in ('小型臺指期貨', '微型臺指期貨'):
                o = day(d).setdefault('_mtx' if nm.startswith('小型') else '_tmf', {})
                o[w] = [L, S]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 三大法人期貨：{e}'); fails.append('三大法人期貨')
    try:  # 臺股期貨近月收盤價（一般時段、排除價差與週契約）：外資持倉成本估算用
        px = {}
        for r in down('https://www.taifex.com.tw/cht/3/futDataDown', dict(p, down_type='1', commodity_id='TX')):
            ex = r.get('到期月份(週別)', '').strip()
            if r.get('交易時段') != '一般' or '/' in ex or 'W' in ex.upper(): continue
            c = n(r.get('收盤價'))
            if c is None: continue
            d = r['交易日期']
            if d not in px or ex < px[d][0]: px[d] = (ex, c)
        for d, (ex, c) in px.items(): day(d)['tx_px'] = c; day(d)['tx_ex'] = ex  # 近月契約月份，用於標示換月
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} TX 行情：{e}'); fails.append('TX 行情')
    for cid, key in (('MTX', 'mtx'), ('TMF', 'tmf')):
        if f'{b}' < LISTED[key]: continue
        try:
            oi = {}
            for r in down('https://www.taifex.com.tw/cht/3/futDataDown', dict(p, down_type='1', commodity_id=cid)):
                # 一般交易時段；排除價差委託列（到期月份含 "/"）；週契約保留，與三大法人「全部月份」範圍一致
                if r.get('交易時段') != '一般' or '/' in r.get('到期月份(週別)', ''): continue
                v = n(r.get('未沖銷契約數'))
                if v is not None: oi[r['交易日期']] = oi.get(r['交易日期'], 0) + v
            for d, v in oi.items(): day(d).setdefault('_' + key, {})['OI'] = v
            time.sleep(3)
        except Exception as e: LOG.append(f'{y}-{m} {cid} 行情：{e}'); fails.append(f'{cid} 行情')
    try:
        R = down('https://www.taifex.com.tw/cht/3/callsAndPutsDateDown', dict(p, commodityId='TXO'))
        if not R: empty.add('opt')
        for r in R:
            if who_of(r.get('身份別') or r.get('身分別')) != '外資': continue
            cp = 'c' if r.get('買賣權別', '').upper().startswith('C') or '買權' in r.get('買賣權別', '') else 'p'
            B, S, V = n(r.get('買方未平倉口數')), n(r.get('賣方未平倉口數')), n(r.get('未平倉契約金額買賣淨額(千元)'))
            day(r['日期']).setdefault('opt_f', {})[cp] = [B, S, sub(B, S), V]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 選擇權法人：{e}'); fails.append('選擇權法人')
    try:
        for r in down('https://www.taifex.com.tw/cht/3/pcRatioDown', p):
            day(r['日期'])['pc'] = [n(r.get('買賣權成交量比率%')), n(r.get('買賣權未平倉量比率%'))]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} P/C：{e}'); fails.append('P/C')
    try:
        for r in down('https://www.taifex.com.tw/cht/3/largeTraderFutDown', p):
            cat = r.get('交易人類別', '').strip()
            if r.get('商品(契約)', '').strip() != 'TX' or r.get('到期月份(週別)', '').strip() not in ('999999', '999912') or cat not in ('0', '1'): continue
            # 交易人類別 0＝全部交易人、1＝特定法人（前五／前十特法）
            day(r['日期'])['big' if cat == '0' else 'bigs'] = [n(r['前五大交易人買方']), n(r['前五大交易人賣方']), n(r['前十大交易人買方']), n(r['前十大交易人賣方']), n(r['全市場未沖銷部位數'])]
        time.sleep(3)
    except Exception as e: LOG.append(f'{y}-{m} 大額交易人：{e}'); fails.append('大額交易人')
    for d, v in D.items():
        drop_placeholders(v)
        for k in ('mtx', 'tmf'):
            o = v.pop('_' + k, None)
            if not o: continue
            got = [w for w in WHO if w in o]
            inst = sum(o[w][0] - o[w][1] for w in WHO) if len(got) == 3 else None
            oi = o.get('OI')
            ok = inst is not None and oi and oi > 0
            v[k] = {'inst_net': inst, 'oi': oi, 'who': got,
                    'noninst_net': -inst if ok else None,
                    'ratio': round(-inst / oi * 100, 2) if ok else None,
                    'f_net': (o['外資'][0] - o['外資'][1]) if '外資' in o else None}  # 外資淨未平倉（口），12/12 起供「外資大小台折算」
    return D, fails, empty

def valid(x):
    """欄位是否含有效值（非 None、非空）"""
    if x is None: return False
    if isinstance(x, list): return any(e is not None for e in x)
    if isinstance(x, dict):
        if 'ratio' in x: return x.get('ratio') is not None or x.get('oi') is not None
        return any(valid(e) for e in x.values())
    return True

def merge(old, new):
    """欄位層級合併：新有效值覆蓋，新缺值保留舊值；list 逐元素、dict 逐鍵"""
    if isinstance(old, dict) and isinstance(new, dict):
        out = dict(old)
        for k, v in new.items(): out[k] = merge(old.get(k), v) if k in old else v
        return out
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [b if b is not None else a for a, b in zip(old, new)]
    return new if valid(new) else old

def drop_placeholders(v):
    """期交所在資料公布前會回傳全為 0 的列：三類法人台指期多空皆 0、或外資選擇權全為 0 → 視為尚未公布，不是 0"""
    tx = [v.get(k) for k in ('tx_f', 'tx_t', 'tx_d') if v.get(k)]
    if tx and all(a[0] == 0 and a[1] == 0 for a in tx):
        for k in ('tx_f', 'tx_t', 'tx_d'): v.pop(k, None)
        for k in ('_mtx', '_tmf'):
            if k in v: v[k] = {x: y for x, y in v[k].items() if x == 'OI'}
        for k in ('mtx', 'tmf'):
            if k in v and v[k].get('inst_net') == 0: v[k] = dict(v[k], inst_net=None, who=[], noninst_net=None, ratio=None)
    o = v.get('opt_f')
    if o and all(all(x in (0, None) for x in a) for a in o.values()): v.pop('opt_f', None)
    return v

def has_data(v):
    return any(valid(v.get(k)) for k in ('tx_f', 'tx_t', 'tx_d', 'opt_f', 'pc', 'big', 'bigs')) or any((v.get(k) or {}).get('oi') is not None for k in ('mtx', 'tmf'))

def normalize(v):
    """舊格式修正：選擇權淨額改為買賣皆有效才計算；小台／微台未驗證法人類別者不得有比率"""
    o = v.get('opt_f')
    if isinstance(o, dict):
        for cp, a in o.items():
            if isinstance(a, list) and len(a) >= 3: a[2] = sub(a[0], a[1])
    for k in ('mtx', 'tmf'):
        x = v.get(k)
        if isinstance(x, dict) and 'who' not in x:
            x.pop('retail_net', None); x.pop('inst', None)
            x['who'] = None  # 舊資料未逐類驗證
            x['noninst_net'] = None; x['ratio'] = None
    return v

def merge_day(old, new):
    out = merge(old, new)
    for k in ('mtx', 'tmf'):
        a, b = (old or {}).get(k), new.get(k)
        if b is None: continue
        if b.get('ratio') is not None or not (a and a.get('ratio') is not None and a.get('who') and len(a['who']) == 3):
            out[k] = b if (b.get('oi') is not None or not a) else dict(b, oi=a.get('oi'))
        else: out[k] = a
    return out

HORIZON_DAYS = 1080  # 期交所三大法人下載約提供近 3 年；超出才可能是「官方不提供」

def coverage(D, y, m, empty, prev_meta, cal=None):
    """分母＝官方交易日曆（證交所 FMTQIK）；日曆取得失敗才退回資料日期聯集並標記，月份不得判定完整。
    今天（資料可能尚未公布）不列入應有筆數，標為 pending。"""
    have_days = sorted(k for k in D if k[:4].isdigit())
    today = NOW.date().isoformat()
    if cal:
        days = [d for d in cal if d < today or d in D]; src = 'twse_fmtqik'
    else:
        days = have_days; src = 'union_fallback'
    pending = [d for d in (cal or []) if d >= today and d not in D]
    all_missing = [d for d in days if d not in D]
    month_end = f'{y}-{m:02d}-28'
    old = (NOW.date() - dt.date(y, m, 28)).days > HORIZON_DAYS
    exp = len(days)
    cov, miss = {}, {}
    for k in COV_KEYS:
        if k in LISTED:
            days_k = [d for d in days if d >= LISTED[k]]
            if not days_k: cov[k] = 'n/a'; continue
        else: days_k = days
        inst_none = not any(valid((D.get(d) or {}).get(x)) for d in days for x in ('tx_f', 'tx_t', 'tx_d'))
        # 「官方不提供」只用於超出期交所約 3 年下載範圍的月份；近期月份回傳空檔視為暫時缺失、會重抓
        if k in ('tx_f', 'tx_t', 'tx_d', 'mtx', 'tmf') and inst_none and old and ('inst' in empty or prev_meta == 'legacy'):
            cov[k] = 'source_unavailable'; continue
        if k == 'opt_f' and not any(valid((D.get(d) or {}).get(k)) for d in days) and old and ('opt' in empty or prev_meta == 'legacy'):
            cov[k] = 'source_unavailable'; continue
        if k in ('mtx', 'tmf'):
            ok = [d for d in days_k if ((D.get(d) or {}).get(k) or {}).get('ratio') is not None]
        else:
            ok = [d for d in days_k if valid((D.get(d) or {}).get(k))]
        cov[k] = [len(ok), len(days_k)]
        lost = [d for d in days_k if d not in ok]
        if lost: miss[k] = lost[:31]
    return {'trading_days': exp, 'calendar_src': src, 'all_sources_missing': all_missing, 'pending': pending, 'coverage': cov, 'missing': miss}

def complete(meta):
    if not meta or not meta.get('trading_days'): return False
    if meta.get('calendar_src') != 'twse_fmtqik': return False  # 沒有官方日曆的月份不得判定完整
    gone = set(meta.get('src_gone') or []) if meta.get('src_gone_old') else set()  # 期交所已不再提供該月（約 3 年滾動窗口）：無法再改善，不重抓
    skip = ({'tx_f', 'tx_t', 'tx_d', 'mtx', 'tmf'} if 'inst' in gone else set()) | ({'opt_f'} if 'opt' in gone else set())
    for k, v in (meta.get('coverage') or {}).items():
        if k in skip: continue
        if isinstance(v, list) and v[1] and v[0] / v[1] < COMPLETE: return False
    return True

MULT = 200  # 臺股期貨每點 200 元

def carrying_cost(days):
    """外資臺股期貨持倉成本（估算）：以每日淨未平倉變化 × 當日近月收盤價累積加權平均成本。
    加碼（同方向、部位變大）→ 成本加權平均；減碼 → 以收盤價與成本差計入已實現損益，成本不變；
    多空翻轉或歸零 → 原部位全數結算，新部位成本＝當日收盤價。
    未實現損益＝(收盤價−成本)×淨口數×200 元；金額單位萬元。起算日為第一筆同時具備部位與價格的交易日。"""
    out, pos, cost, real = {}, None, None, 0.0
    rolls, gaps, prev_ex, started = [], [], None, False
    for d in sorted(days):
        v = days[d]; f = v.get('tx_f'); p = v.get('tx_px')
        if not f or f[2] is None or p is None:
            if started: gaps.append(d)  # 起算後的資料缺口：該日不更新模型（缺口期間的實際交易無法得知）
            continue
        started = True
        ex = v.get('tx_ex')
        if prev_ex and ex and ex != prev_ex: rolls.append(d)  # 參考價格換到下一個近月契約
        prev_ex = ex or prev_ex
        N = f[2]
        if pos is None or pos == 0: cost = p if N else None
        elif (N > 0) == (pos > 0) and N != 0:
            if abs(N) >= abs(pos): cost = (cost * abs(pos) + p * (abs(N) - abs(pos))) / abs(N)
            else: real += (p - cost) * (abs(pos) - abs(N)) * (1 if pos > 0 else -1) * MULT
        else:
            real += (p - cost) * abs(pos) * (1 if pos > 0 else -1) * MULT
            cost = p if N else None
        dn = None if pos is None else N - pos
        un = (p - cost) * N * MULT if cost is not None else 0.0
        out[d] = [round(cost, 2) if cost is not None else None, p, N, dn, round(un / 1e4, 2), round(real / 1e4, 2), round((un + real) / 1e4, 2)]
        pos = N
    return out, rolls, gaps

def atomic_dump(obj, f):
    tmp = f + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh: json.dump(obj, fh, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, f)

def load(f):
    try: return json.load(open(f, encoding='utf-8'))
    except Exception: return {}

def main():
    os.makedirs('data/chips', exist_ok=True)
    y, m = NOW.year, NOW.month; months = []
    for _ in range((y - 2015) * 12 + m):
        months.append((y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    done = 0
    for i, (y, m) in enumerate(months):
        f = f'data/chips/{y}-{m:02d}.json'
        old = load(f) if os.path.exists(f) else {}
        old_meta = old.pop('_meta', None); old.pop('_miss', None)
        if old_meta is None and old: old = {d: normalize(v) for d, v in old.items()}
        old = {d: drop_placeholders(v) for d, v in old.items()}
        old = {d: v for d, v in old.items() if has_data(v)}
        if i >= 2 and old:
            if old_meta is None:  # 舊格式：先就地補算覆蓋率，不重抓
                old = {d: normalize(v) for d, v in old.items()}
                old_meta = coverage(old, y, m, set(), 'legacy')
                old_meta['updated'] = 'legacy'
                atomic_dump(dict(old, _meta=old_meta), f)
            if complete(old_meta):
                continue
        if i >= 2:
            if done >= BACKFILL: continue
            done += 1
        new, fails, empty = month(y, m)
        cal = calendar(y, m); time.sleep(2)
        if cal is None: fails.append('交易日曆（證交所 FMTQIK）')
        if not new and not old:
            if i >= 2: LOG.append(f'{y}-{m:02d} 無資料')
            continue
        merged = {d: merge_day(old[d], new[d]) if d in old else new[d] for d in new}
        for d in old:
            if d not in merged: merged[d] = old[d]  # 新資料缺此日：保留舊有效資料
        merged = {d: v for d, v in sorted(merged.items()) if has_data(v)}  # 尚未公布（全空）的日期不寫入
        meta = coverage(merged, y, m, empty, old_meta, cal)
        meta['updated'] = NOW.isoformat(timespec='seconds')
        if fails: meta['fails'] = [{'src': s, 'at': meta['updated']} for s in fails]
        if empty: meta['src_gone'] = sorted(empty); meta['src_gone_old'] = (NOW.date() - dt.date(y, m, 28)).days > HORIZON_DAYS
        if 'inst' in empty: meta['note'] = '期交所三大法人下載僅提供近約 3 年，此月份來源不提供'
        atomic_dump(dict(merged, _meta=meta), f)
    have = sorted(x[:7] for x in os.listdir('data/chips') if x[:4].isdigit() and x.endswith('.json'))
    last = {}; cov = {}
    for k in have:
        d = load(f'data/chips/{k}.json'); mt = d.get('_meta') or {}
        cov[k] = {'td': mt.get('trading_days'), 'c': mt.get('coverage'), 'complete': complete(mt), 'fails': len(mt.get('fails') or []), 'cal': mt.get('calendar_src'), 'all_missing': mt.get('all_sources_missing') or [], 'pending': mt.get('pending') or []}
    alld = {}
    for k in have: alld.update({a: b for a, b in load(f'data/chips/{k}.json').items() if not a.startswith('_')})
    fc, rolls, gaps = carrying_cost(alld)
    for k in have[-3:]: last.update({a: b for a, b in load(f'data/chips/{k}.json').items() if not a.startswith('_')})
    keys = sorted(last)[-60:]
    atomic_dump({'generated_at': NOW.isoformat(timespec='seconds'), 'months': have, 'coverage': cov,
                 'latest': {k: last[k] for k in keys}, 'log': LOG,
                 'fcost': {'name': '外資淨部位隱含成本模型',
                           'cols': ['模型隱含成本', '參考價格（近月收盤）', '淨未平倉', '淨額日變動', '模型未實現損益(萬)', '模型已實現損益(萬)', '模型總損益(萬)'],
                           'start': min(fc) if fc else None, 'rows': {d: fc[d] for d in sorted(fc)[-260:]}, 'rolls': rolls[-24:], 'gaps': gaps,
                           'method': '每日淨未平倉變化×當日臺股期貨近月收盤價累積加權平均；同方向減碼以參考價格計入已實現；多空翻轉或歸零時全數結算。乘數每點 200 元。',
                           'limits': ['無法取得外資實際成交價格與個別帳戶成本', '淨部位只反映多空相抵後的結果：同日加碼與平倉、多空雙邊交易、淨部位不變但換倉都看不到',
                                      '未平倉為全部月份合計，參考價格為近月契約，兩者口徑不同；換月日前後價差會造成跳動', '期貨每日結算的保證金損益未逐日模擬',
                                      '起算日前的部位成本未知，以起算日參考價格作為初始成本', '資料缺口期間不更新模型'],
                           'disclaimer': '模型結果不代表外資真實持倉成本，不能據以推斷外資會在某價位停損、被追繳或護盤。'},
                 'listed': LISTED, 'complete_threshold': COMPLETE,
                 'source': 'TAIFEX 期貨交易所 下載專區（三大法人、期貨每日行情、P/C 比、大額交易人未沖銷部位）',
                 'note': '小台／微台「非法人淨部位代理指標」= −(外資＋投信＋自營商 淨未平倉)，三類齊全且全市場未平倉有效時才計算；非散戶精確部位。'},
                'data/chips/index.json')
    print('months', len(have), 'log', LOG[:5])

if __name__ == '__main__':
    main()
