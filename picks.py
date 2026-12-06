#!/usr/bin/env python3
"""v38 量化精選股（台股）：data/picks.json

每個交易日：用 data/t86/（三大法人買賣超＋收盤價）、data/tdcc/（集保大戶）、data/taiex_hist.json
替上市櫃普通股打「量化分數」（0–100，橫斷面百分位平均）並給評等。
每月第一個有資料的交易日，從「強力買進」挑 2 檔（不同產業、不重複持有）加入精選組合；
評等降到「持有」發持有警示、降到「賣出」以下則移出（以當日收盤計算報酬）。

因子（對應使用者的五條件）：
  T 站上月線／趨勢：收盤相對 20 日均線、20 日均線斜率、40 日報酬
  I 法人續買：近 20 日外資＋投信買賣超金額（相對個股自身成交規模無資料，改用股東人數規模化）、近 10 日買超天數
  R 利空不跌：近 40 日加權指數下跌 >0.8% 的日子，個股平均超額報酬
  W 大戶集中：千張大戶比 4 週變化（集保週資料需累積 ≥2 週）
  V 量價確認、M 融資乾淨：個股成交量與融資資料尚未串接（H）
不連網也能跑；產業對照在 GitHub Actions 中連 TWSE／TPEx 開放資料取得，失敗則標「其他」。
回填：首次執行時，用快取中已有的歷史從第一個可評分月份開始模擬，標示 backfill=true（事後模擬）。
"""
import datetime as dt, glob, json, math, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
D = lambda *p: os.path.join(ROOT, 'data', *p)
TPE = dt.timezone(dt.timedelta(hours=8))
OUT = D('picks.json')
RATINGS = [(80, '強力買進'), (60, '買進'), (40, '持有'), (20, '賣出'), (-1, '強力賣出')]
RANK = {'強力買進': 5, '買進': 4, '持有': 3, '賣出': 2, '強力賣出': 1}
PER_MONTH, MIN_SH, LB = 2, 8000, 40  # LB：回看交易日數


def rating(s):
    for th, n in RATINGS:
        if s >= th: return n


def load_days():
    days = {}
    for f in sorted(glob.glob(D('t86', '*.json'))):
        try: c = json.load(open(f, encoding='utf-8'))
        except Exception: continue
        if c.get('closed'): continue
        if c.get('twse') or c.get('tpex'): days[os.path.basename(f)[:-5]] = c
    return days


def panel(days):
    dates = sorted(days)
    st = {}
    for k, d in enumerate(dates):
        for mkt in ('twse', 'tpex'):
            for code, row in (days[d].get(mkt) or {}).items():
                if len(code) != 4 or code.startswith('0') or not code.isdigit(): continue
                name, f, t, _dl, px = row
                s = st.setdefault(code, {'n': name, 'mkt': '上市' if mkt == 'twse' else '上櫃',
                                         'px': [None] * len(dates), 'ft': [None] * len(dates)})
                s['px'][k] = px if px else None
                s['ft'][k] = ((f or 0) + (t or 0)) * px / 1e8 if px else None  # 億元（估算）
    return dates, st


def ffill(a):
    out, last = [], None
    for x in a:
        last = x if x is not None else last
        out.append(last)
    return out


def taiex_ret(dates):
    th = json.load(open(D('taiex_hist.json'), encoding='utf-8'))
    m = {r[0]: r[4] for r in th['rows'] if r[4]}
    c = [m.get(d) for d in dates]
    return c, [None if i == 0 or not c[i] or not c[i - 1] else c[i] / c[i - 1] - 1 for i in range(len(c))]


def tdcc_weeks():
    out = {}
    for f in sorted(glob.glob(D('tdcc', '2*.json'))):
        try: out[os.path.basename(f)[:-5]] = json.load(open(f, encoding='utf-8'))
        except Exception: pass
    return out


def pct_rank(vals):
    ok = sorted(v for v in vals.values() if v is not None)
    n = len(ok)
    if n < 20: return {}
    import bisect
    return {k: round(100 * bisect.bisect_right(ok, v) / n, 1) for k, v in vals.items() if v is not None}


def score_at(i, dates, st, mret, tw, size):
    """以第 i 個交易日收盤為基準評分；回傳 {code: {...}}"""
    if i < LB: return {}
    T, I, R, W = {}, {}, {}, {}
    down = [j for j in range(i - LB + 1, i + 1) if mret[j] is not None and mret[j] < -0.008]
    wk = sorted(w for w in tw if w <= dates[i].replace('-', ''))
    w_now = tw[wk[-1]] if wk else None
    w_old = tw[wk[-5]] if len(wk) >= 5 else (tw[wk[0]] if len(wk) >= 2 else None)
    for c, s in st.items():
        raw = s['px'][i - LB + 1:i + 1]
        if sum(x is not None for x in raw) < LB * 0.9 or s['px'][i] is None: continue
        if size.get(c, 0) < MIN_SH or s['px'][i] < 10: continue
        p = ffill(s['px'][:i + 1])
        if p[i - LB + 1] is None or p[i - 24] is None: continue
        ma20 = sum(p[i - 19:i + 1]) / 20
        ma20_5 = sum(p[i - 24:i - 4]) / 20
        T[c] = 0.5 * (p[i] / ma20 - 1) + 0.3 * (ma20 / ma20_5 - 1) * 4 + 0.2 * (p[i] / p[i - LB + 1] - 1)
        ft = [x for x in s['ft'][i - 19:i + 1]]
        buy10 = sum(1 for x in s['ft'][i - 9:i + 1] if x and x > 0)
        I[c] = (sum(x or 0 for x in ft) / math.sqrt(size[c] / 1e4)) + 0.05 * buy10
        ex = []
        for j in down:
            if s['px'][j] and s['px'][j - 1]: ex.append(s['px'][j] / s['px'][j - 1] - 1 - mret[j])
        R[c] = sum(ex) / len(ex) if len(ex) >= 3 else None
        if w_now and w_old and c in w_now and c in w_old: W[c] = w_now[c][0] - w_old[c][0]
    P = {k: pct_rank(v) for k, v in (('T', T), ('I', I), ('R', R), ('W', W))}
    out = {}
    for c in T:
        f = {k: P[k].get(c) for k in P if P[k]}
        f = {k: v for k, v in f.items() if v is not None}
        if len(f) < 2: continue
        sc = round(sum(f.values()) / len(f), 1)
        out[c] = {'s': sc, 'r': rating(sc), 'f': f}
    return out


def company_map():
    try:
        sys.path.insert(0, ROOT)
        import flows
        return flows.company_map()
    except Exception:
        return {}


def main():
    days = load_days()
    if not days: print('沒有 t86 快取'); return
    dates, st = panel(days)
    idx, mret = taiex_ret(dates)
    tw = tdcc_weeks()
    size = {}
    for w in sorted(tw)[-1:]:
        size = {c: v[2] for c, v in tw[w].items() if isinstance(v, list) and len(v) > 2 and v[2]}
    try: prev = json.load(open(OUT, encoding='utf-8'))
    except Exception: prev = {}
    cmap = company_map() or prev.get('ind_cache', {})
    picks = prev.get('picks', [])
    alerts = prev.get('alerts', [])
    done = set(prev.get('scored_dates', []))
    first = not picks and not done
    last_scores = {}
    for i, d in enumerate(dates):
        if i < LB or d in done: continue
        sc = score_at(i, dates, st, mret, tw, size)
        if not sc: continue
        last_scores = sc
        done.add(d)
        bf = first and i < len(dates) - 1
        # 1) 既有持股：評等追蹤、警示、移出
        for p in picks:
            if p['status'] != 'active': continue
            px = st.get(p['code'], {}).get('px', [None] * len(dates))[i]
            if px: p['last_px'] = px; p['last_date'] = d
            r = sc.get(p['code'])
            if not r: continue
            old = p['rating']
            if r['r'] != old:
                p['rhist'].append([d, r['r'], r['s']])
                typ = '升級' if RANK[r['r']] > RANK[old] else ('賣出警示' if RANK[r['r']] <= 2 else ('持有警示' if r['r'] == '持有' else '降級'))
                alerts.append({'date': d, 'code': p['code'], 'name': p['name'], 'from': old, 'to': r['r'], 'score': r['s'], 'type': typ, 'backfill': bf})
                p['rating'] = r['r']
                if RANK[r['r']] <= 2 and px:
                    p.update(status='removed', exit_date=d, exit_px=px)
            p['score'] = r['s']
        # 2) 每月第一個評分日：加入 2 檔
        ym = d[:7]
        if not any(p['month'] == ym for p in picks):
            held = {p['code'] for p in picks if p['status'] == 'active'}
            used_ind = set()
            cand = sorted((c for c, v in sc.items() if v['r'] == '強力買進' and c not in held), key=lambda c: -sc[c]['s'])
            n = 0
            for c in cand:
                ind = cmap.get(c, '其他')
                if ind in used_ind and ind != '其他': continue
                px = st[c]['px'][i]
                picks.append({'month': ym, 'code': c, 'name': st[c]['n'], 'mkt': st[c]['mkt'], 'ind': ind,
                              'entry_date': d, 'entry_px': px, 'entry_score': sc[c]['s'], 'entry_f': sc[c]['f'],
                              'entry_idx': idx[i], 'rating': sc[c]['r'], 'score': sc[c]['s'], 'status': 'active',
                              'rhist': [[d, sc[c]['r'], sc[c]['s']]], 'last_px': px, 'last_date': d, 'backfill': bf})
                alerts.append({'date': d, 'code': c, 'name': st[c]['n'], 'from': None, 'to': '強力買進', 'score': sc[c]['s'], 'type': '新精選', 'backfill': bf})
                used_ind.add(ind); n += 1
                if n >= PER_MONTH: break
    if not last_scores:  # 今天沒有新資料：用最後一個交易日重算排行（不改組合）
        i = len(dates) - 1
        last_scores = score_at(i, dates, st, mret, tw, size)
    li = len(dates) - 1
    for p in picks:
        if p.get('ind', '其他') == '其他' and cmap.get(p['code']): p['ind'] = cmap[p['code']]
        end_px = p.get('exit_px') if p['status'] == 'removed' else p.get('last_px')
        p['ret'] = round((end_px / p['entry_px'] - 1) * 100, 2) if end_px and p['entry_px'] else None
        ed = p.get('exit_date') if p['status'] == 'removed' else p.get('last_date')
        ei = dates.index(ed) if ed in dates else li
        p['bench'] = round((idx[ei] / p['entry_idx'] - 1) * 100, 2) if idx[ei] and p.get('entry_idx') else None
        p['excess'] = round(p['ret'] - p['bench'], 2) if p['ret'] is not None and p['bench'] is not None else None
    act = [p for p in picks if p['status'] == 'active']
    for p in act: p['weight'] = round(100 / len(act), 1)
    closed = [p for p in picks if p['ret'] is not None]
    dist = {n: sum(1 for v in last_scores.values() if v['r'] == n) for _, n in RATINGS}
    top = sorted(last_scores, key=lambda c: -last_scores[c]['s'])[:40]
    out = {
        'generated_at': dt.datetime.now(TPE).isoformat(timespec='seconds'),
        'as_of': dates[li], 'model': 'picks-1', 'grade': 'C',
        'factors': {'T': '站上月線／趨勢', 'I': '法人續買', 'R': '利空不跌', 'W': '大戶集中', 'V': '量價確認（待串接）', 'M': '融資乾淨（待串接）'},
        'pending': ['V', 'M'] + ([] if len(tw) >= 2 else ['W']),
        'rules': {'ratings': [[th, n] for th, n in RATINGS], 'per_month': PER_MONTH, 'min_shareholders': MIN_SH,
                  'remove': '評等降到「賣出」以下即移出，以當日收盤價計算報酬；降到「持有」發持有警示（不加碼）',
                  'universe': '上市櫃普通股（排除 ETF、收盤 <10 元、集保股東人數 <8,000 人、近 40 日缺價 >10%）'},
        'universe_n': len(last_scores), 'dist': dist,
        'summary': {'active': len(act), 'total': len(picks),
                    'avg_ret': round(sum(p['ret'] for p in closed) / len(closed), 2) if closed else None,
                    'avg_excess': round(sum(p['excess'] for p in closed if p['excess'] is not None) / max(1, sum(1 for p in closed if p['excess'] is not None)), 2) if closed else None,
                    'win': round(100 * sum(1 for p in closed if p['excess'] is not None and p['excess'] > 0) / len(closed), 1) if closed else None},
        'picks': picks, 'alerts': alerts[-300:],
        'top': [{'code': c, 'name': st[c]['n'], 'ind': cmap.get(c, '其他'), 'px': st[c]['px'][li], **last_scores[c]} for c in top],
        'all': {c: [v['s'], v['r']] for c, v in last_scores.items()},
        'names': {c: st[c]['n'] for c in last_scores},
        'scored_dates': sorted(done)[-400:],
        'ind_cache': {c: cmap[c] for c in {p['code'] for p in picks} | set(top) if c in cmap},
        'note': '量化評等由公開資料計算，僅供研究參考，不是投資建議。回填（backfill）的精選是首次上線時用既有歷史事後模擬。',
    }
    tmp = OUT + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print(json.dumps({'as_of': out['as_of'], 'universe': out['universe_n'], 'picks': len(picks), 'active': len(act), 'dist': dist, 'summary': out['summary']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
