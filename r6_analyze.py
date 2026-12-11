"""R6 高股息與現金流：歷史檢驗與篩選表（產業研究員；研究用，不是買賣建議）

輸入：r6_fetch.py 抓的證交所官方資料（data/r6/）。輸出：data/r6_screen.json（研究結果＋篩選表）。
規則（docs/RESEARCH_DIRECTION.md 三）：
  - 只用當時已知資料：分組用每月最後交易日證交所公告的殖利率（BWIBBU_d）；連續配息年數只算前一年以前。
  - 含息報酬＝月底收盤比 ×Π（除權息前收盤價 ÷ 除權息參考價），全部是證交所公布值，不用第三方還原價、不估算。
  - 月資料門檻：樣本外（後 40% 月份）平均等級相關 ≥ 0.05，且有效月份 ≥ 120。
  - 缺資料一律 null，status 寫原因；未通過照樣公開。
"""
import csv, json, os, datetime as dt
from statistics import mean, median

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
D = 'data/r6'
H = [3, 6, 12]
STATUS = []


def load(name):
    p = f'{D}/{name}'
    if not os.path.exists(p): return None
    with open(p) as f: return json.load(f)


def num(x):
    try: return float(str(x).replace(',', ''))
    except (TypeError, ValueError): return None


def rank(xs):
    o = sorted(range(len(xs)), key=lambda i: xs[i]); r = [0.0] * len(xs); i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and xs[o[j + 1]] == xs[o[i]]: j += 1
        for k in range(i, j + 1): r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 20: return None
    ra, rb = rank(a), rank(b); ma, mb = mean(ra), mean(rb)
    num_ = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num_ / den if den else None


def is_stock(code):
    return len(code) == 4 and code.isdigit() and not code.startswith('0')


# ---------- 除權息事件 ----------
def events(tw):
    ev = {}
    for y, rows in (tw or {}).get('years', {}).items():
        for r in rows or []:
            d, code, _name, prev, ref, val, kind = r
            if d and prev and ref and prev > 0 and ref > 0:
                ev.setdefault(code, []).append((d, prev / ref, val, kind, prev))
    for v in ev.values(): v.sort()
    return ev


def cash_years(tw):
    """每檔有現金股利（權/息 含「息」）的年份。"""
    out = {}
    for y, rows in (tw or {}).get('years', {}).items():
        for r in rows or []:
            if r[5] and r[5] > 0 and '息' in (r[6] or ''): out.setdefault(r[1], set()).add(int(y))
    return out


def streak(years, y0):
    """y0 以前（不含 y0）連續有現金股利的年數。"""
    n, y = 0, y0 - 1
    while y in years: n += 1; y -= 1
    return n


def total_ret(code, d0, d1, cl, ev):
    p0, p1 = (cl.get(d0) or {}).get(code), (cl.get(d1) or {}).get(code)
    if not p0 or not p1: return None
    f = 1.0
    for d, ratio, *_ in ev.get(code, []):
        if d0 < d <= d1: f *= ratio
    return p1 / p0 * f - 1


# ---------- 1&2. 殖利率分組、連續配息年數 ----------
def backtest(bw, cl, ev, cy, have_tw_years):
    months = sorted(k for k, v in bw['d'].items() if v and cl['d'].get(k))
    out = {}
    for h in H:
        rows = []
        for i, d0 in enumerate(months):
            if i + h >= len(months): break
            if int(d0[:4]) not in have_tw_years or int(months[i + h][:4]) not in have_tw_years: continue
            d1 = months[i + h]
            ys, ss, rs = [], [], []
            for code, (yld, _) in bw['d'][d0].items():
                if not is_stock(code) or yld is None: continue
                r = total_ret(code, d0, d1, cl['d'], ev)
                if r is None: continue
                ys.append(yld); ss.append(streak(cy.get(code, set()), int(d0[:4]))); rs.append(r)
            if len(rs) < 100: continue
            # 五分組（殖利率 0 的另成一組「不配息」）
            pos = sorted((y, r) for y, r in zip(ys, rs) if y > 0)
            q = [mean(r for _, r in pos[k * len(pos) // 5:(k + 1) * len(pos) // 5]) for k in range(5)] if len(pos) >= 50 else None
            qmed = [median(r for _, r in pos[k * len(pos) // 5:(k + 1) * len(pos) // 5]) for k in range(5)] if len(pos) >= 50 else None
            # 踩雷率：持有期含息報酬 ≤ −30% 的比例（月資料無法算期間內最大跌幅，用期末大跌代替）
            ql = [sum(1 for _, r in pos[k * len(pos) // 5:(k + 1) * len(pos) // 5] if r <= -0.3) / max(1, len(pos[k * len(pos) // 5:(k + 1) * len(pos) // 5])) for k in range(5)] if len(pos) >= 50 else None
            zero = [r for y, r in zip(ys, rs) if y == 0]
            rows.append({'ql': ql, 'all_loss': sum(1 for r in rs if r <= -0.3) / len(rs), 'd': d0, 'n': len(rs), 'ic_yield': spearman(ys, rs), 'ic_streak': spearman(ss, rs),
                         'ic_yield_pos': spearman([y for y, _ in pos], [r for _, r in pos]),
                         'all': mean(rs), 'all_med': median(rs), 'q': q, 'qmed': qmed,
                         'zero': mean(zero) if len(zero) >= 10 else None, 'zero_med': median(zero) if len(zero) >= 10 else None})
        cut = int(len(rows) * 0.6)
        def summ(key, part):
            v = [r[key] for r in part if r[key] is not None]
            return {'months': len(v), 'mean_ic': round(mean(v), 4) if v else None}
        ins, oos = rows[:cut], rows[cut:]
        qa = [r['q'] for r in oos if r['q']]
        qm = [r['qmed'] for r in oos if r['qmed']]
        zm = [r['zero_med'] for r in oos if r['zero_med'] is not None]
        ql = [r['ql'] for r in oos if r['ql']]
        res = {'months': len(rows), 'period': [rows[0]['d'], rows[-1]['d']] if rows else None,
               'yield': {'in': summ('ic_yield', ins), 'out': summ('ic_yield', oos)},
               # 只看有配息的股票（排除殖利率 0），避免「不配息股表現差」單獨撐起相關
               'yield_pos_only': {'in': summ('ic_yield_pos', ins), 'out': summ('ic_yield_pos', oos)},
               # 中位數：五分組（低→高殖利率）每月中位數報酬的樣本外平均，不受少數飆股拉高平均影響
               'oos_quintile_median': [round(mean(x[k] for x in qm) * 100, 2) for k in range(5)] if qm else None,
               'oos_quintile_loss30_pct': [round(mean(x[k] for x in ql) * 100, 2) for k in range(5)] if ql else None,
               'oos_all_loss30_pct': round(mean(r['all_loss'] for r in oos) * 100, 2) if oos else None,
               'oos_zero_median': round(mean(zm) * 100, 2) if zm else None,
               'oos_all_median': round(mean(r['all_med'] for r in oos) * 100, 2) if oos else None,
               'streak': {'in': summ('ic_streak', ins), 'out': summ('ic_streak', oos)},
               'quintile_order': '低殖利率 → 高殖利率（不含殖利率 0）',
               'oos_quintile_mean': [round(mean(x[k] for x in qa) * 100, 2) for k in range(5)] if qa else None,
               'oos_all_mean': round(mean(r['all'] for r in oos) * 100, 2) if oos else None}
        for key in ('yield', 'streak'):
            o, i_ = res[key]['out'], res[key]['in']
            ok = (o['mean_ic'] is not None and o['mean_ic'] >= 0.05 and len(rows) >= 120
                  and i_['mean_ic'] is not None and i_['mean_ic'] > 0)
            res[key]['pass'] = bool(ok)
            if not ok:
                why = []
                if len(rows) < 120: why.append(f'有效月份 {len(rows)} < 120')
                if o['mean_ic'] is None or o['mean_ic'] < 0.05: why.append(f'樣本外等級相關 {o["mean_ic"]} < 0.05')
                if i_['mean_ic'] is None or i_['mean_ic'] <= 0: why.append('樣本內方向不為正')
                res[key]['why'] = '；'.join(why)
        out[f'{h}m'] = res
    return out


# ---------- 3. 填息天數 ----------
def fill_days(code, ev):
    p = load(f'px/{code}.json')
    if not p or not p.get('m'): return None
    days = sorted({x[0]: x[1] for rows in p['m'].values() for x in rows if x[0] and x[1] is not None}.items())
    last_day = days[-1][0] if days else None
    out = []
    for d, ratio, val, kind, prev in ev.get(code, []):
        if d < '2016-01-01' or not last_day or d > last_day: continue
        after = [(x, c) for x, c in days if x >= d]
        if not after: continue
        n = next((i for i, (_, c) in enumerate(after) if c >= prev), None)
        span = len(after)
        out.append({'d': d, 'val': val, 'days': n, 'filled': n is not None, 'checked_days': span})
    return out


# ---------- 4. 配息來源（最新一年） ----------
def source_mix(t187):
    if not t187: return None
    rows = t187.get('rows') or []
    out = []
    for r in rows:
        e = num(r.get('股東配發-盈餘分配之現金股利(元/股)')) or 0
        l = num(r.get('股東配發-法定盈餘公積發放之現金(元/股)')) or 0
        c = num(r.get('股東配發-資本公積發放之現金(元/股)')) or 0
        tot = e + l + c
        if tot <= 0: continue
        out.append({'code': r.get('公司代號'), 'name': r.get('公司名稱'), 'year': r.get('股利年度'), 'period': r.get('股利所屬年(季)度'),
                    'earn': e, 'legal': l, 'capital': c, 'non_earn_pct': round((l + c) / tot * 100, 1)})
    agg = {}
    for x in out:
        a = agg.setdefault(x['code'], {'code': x['code'], 'name': x['name'], 'year': x['year'], 'earn': 0, 'legal': 0, 'capital': 0})
        for k in ('earn', 'legal', 'capital'): a[k] += x[k]
    for a in agg.values():
        tot = a['earn'] + a['legal'] + a['capital']
        a['non_earn_pct'] = round((a['legal'] + a['capital']) / tot * 100, 1)
        for k in ('earn', 'legal', 'capital'): a[k] = round(a[k], 4)
    return {'as_of': (rows[0].get('出表日期') if rows else None), 'companies': len(agg),
            'all_earn': sum(1 for a in agg.values() if a['non_earn_pct'] == 0),
            'some_non_earn': sum(1 for a in agg.values() if 0 < a['non_earn_pct'] < 100),
            'all_non_earn': sum(1 for a in agg.values() if a['non_earn_pct'] == 100), 'by_code': agg}


def main():
    tw, bw, cl, t187, st = load('twt49u.json'), load('bwibbu.json'), load('close_m.json'), load('t187ap45.json'), load('status.json')
    have = {int(y) for y, v in (tw or {}).get('years', {}).items() if v}
    ev, cy = events(tw), cash_years(tw)
    res = {'generated_at': NOW.isoformat(timespec='minutes'), 'grade': 'A',
           'source': '證交所 TWT49U、BWIBBU_d、MI_INDEX、STOCK_DAY、OpenAPI t187ap45_L（全部官方原始值）',
           'note': '研究用比較，不是買賣建議。', 'status': []}
    last = max((k for k, v in (bw or {'d': {}})['d'].items() if v), default=None)
    res['as_of'] = last
    if len(have) < 10:
        res['backtest'] = None
        res['status'].append(f'除權息年表只有 {len(have)} 年（TWT49U 抓取失敗或進行中），含息報酬回測資料不足')
    else:
        res['backtest'] = backtest(bw, cl, ev, cy, have)
    mix = source_mix(t187)
    res['source_mix'] = {k: v for k, v in mix.items() if k != 'by_code'} if mix else None
    if not mix: res['status'].append('t187ap45_L 無資料，配息來源資料不足')
    # 篩選表：最新月底殖利率 ≥ 5%，附連續配息年數、配息來源、填息
    screen = []
    if last:
        for code, (yld, yr) in bw['d'][last].items():
            if not is_stock(code) or not yld or yld < 5: continue
            m = (mix or {}).get('by_code', {}).get(code)
            screen.append({'code': code, 'name': (m or {}).get('name'), 'yield': yld, 'div_year': yr,
                           'streak': streak(cy[code], NOW.year) if have and code in cy else None,
                           'non_earn_pct': m['non_earn_pct'] if m else None})
        screen.sort(key=lambda x: -x['yield'])
    res['screen'] = {'rule': f'{last} 證交所公告殖利率 ≥ 5% 的上市普通股（不是推薦名單）', 'rows': screen}
    # ETF 與候選：填息
    fills = {}
    for code in (st or {}).get('candidates', []):
        f = fill_days(code, ev)
        if f is None: continue
        done = [x['days'] for x in f if x['filled']]
        fills[code] = {'events': len(f), 'filled': len(done), 'median_days': median(done) if done else None, 'list': f[-8:]}
    res['fill'] = fills or None
    if not fills: res['status'].append('填息需要除權息事件與 STOCK_DAY 日收盤，資料不足')
    res['status'] += [f'fetch: {x}' for x in ((st or {}).get('status') or [])[:5]]
    with open('data/r6_screen.json', 'w') as f: json.dump(res, f, ensure_ascii=False, separators=(',', ':'))
    # 篩選表 CSV（同 JSON；缺值寫「資料不足」）
    with open('data/r6_screen.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow([f'# {res["screen"]["rule"]}；來源：{res["source"]}；{res["note"]}'])
        w.writerow(['代號', '名稱', '殖利率%', '股利年度', '連續配息年數（至去年）', '非盈餘配息占比%（最新年度）', '填息事件數', '已填息數', '填息天數中位數（交易日）'])
        miss = '資料不足'
        for x in screen:
            fx = fills.get(x['code']) or {}
            w.writerow([x['code'], x['name'] or miss, x['yield'], x['div_year'], miss if x['streak'] is None else x['streak'],
                        miss if x['non_earn_pct'] is None else x['non_earn_pct'], fx.get('events', miss), fx.get('filled', miss),
                        miss if fx.get('median_days') is None else fx['median_days']])
    print(json.dumps({k: v for k, v in res.items() if k not in ('screen', 'fill')}, ensure_ascii=False)[:2500])
    print('screen rows', len(screen))


if __name__ == '__main__':
    main()
