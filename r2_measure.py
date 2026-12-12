"""R2 資金面重新量測：四種口徑的歷史檢驗（資料工程師＋量化研究員）

問題：外資月買賣超占成交值的等級相關只有 0.03，是指標錯還是口徑錯？
四種口徑（全部用 repo 內已抓好的官方資料，不估算、不補值）：
  F1 外資臺指期淨未平倉（口）與 5 日變化 ← data/chips/*.json tx_f[2]（期交所三大法人，2023-12 起）
  F2 外資持股比月變化（百分點）            ← data/qfii.json（證交所 MI_QFIIS×收盤價，2015 起月資料）
  F3 外資買賣超占成交值（20 日累計）       ← data/bfi82u_hist.json ÷ data/taiex_hist.json 成交值（2017-08 起）
  F4 外資連續買／賣超天數（帶正負號）       ← data/bfi82u_hist.json
目標：加權指數未來 20／60 個交易日報酬（日口徑）；未來 1／3 個月報酬（月口徑）。
門檻（RESEARCH_DIRECTION 三之 2）：
  日資料：至少 200 個交易日；前 60% 挑方向與門檻（訊號最強的 20%／30%／40%），後 40% 檢驗仍有正差距。
  月資料：樣本外（後 40%）等級相關 ≥ 0.05，且至少 120 個月。
輸出 data/r2_measure.json。
"""
import glob, json, math, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))


def rank(a):
    o = sorted(range(len(a)), key=lambda i: a[i]); r = [0.0] * len(a); i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[o[j + 1]] == a[o[i]]: j += 1
        for k in range(i, j + 1): r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(x, y):
    if len(x) < 10: return None
    rx, ry = rank(x), rank(y); n = len(x); mx = sum(rx) / n; my = sum(ry) / n
    c = sum((a - mx) * (b - my) for a, b in zip(rx, ry)); vx = sum((a - mx) ** 2 for a in rx); vy = sum((b - my) ** 2 for b in ry)
    return round(c / math.sqrt(vx * vy), 3) if vx and vy else None


def mean(a): return sum(a) / len(a) if a else None


# 加權指數
T = json.load(open('data/taiex_hist.json'))['rows']
T = [r for r in T if r[4] is not None]
dates = [r[0] for r in T]; close = {r[0]: r[4] for r in T}; value = {r[0]: r[5] for r in T}
pos = {d: i for i, d in enumerate(dates)}


def fwd(d, h):
    i = pos.get(d)
    if i is None or i + h >= len(dates): return None
    return close[dates[i + h]] / close[d] - 1


# 訊號
B = {r[0]: r[1] for r in json.load(open('data/bfi82u_hist.json'))['rows'] if r[1] is not None}
fut = {}
for f in sorted(glob.glob('data/chips/20*.json')):
    for d, v in json.load(open(f)).items():
        tf = v.get('tx_f') if isinstance(v, dict) else None
        if tf and len(tf) > 2 and tf[2] is not None: fut[d] = tf[2]
# 2020-01～2023-11 舊資料（r2_fut_old.py，期交所網頁查詢）：自我檢查通過且整段回補完成才併入，避免缺日讓 5 日變化錯位
FUT_OLD = None
try:
    _o = json.load(open('data/r2/fut_old.json'))
    if _o.get('blocked'):
        FUT_OLD = '未併入：期交所網頁查詢只開放近 3 年（2023-12-12 以後），2020-01～2023-11 官方免費來源無法回補'
    elif _o.get('verified') and _o.get('complete') and _o.get('d'):
        for d, v in _o['d'].items():
            if d not in fut and v and v[2] is not None: fut[d] = v[2]
        FUT_OLD = {'days': len(_o['d']), 'range': _o.get('range'), 'missing': sorted(d for d, k in _o.get('fail', {}).items() if k >= 3 and d not in _o['d'])}
except FileNotFoundError:
    pass

S = {}
fd = sorted(fut)
S['F1a 外資期貨淨未平倉（口）'] = dict(fut)
S['F1b 外資期貨淨未平倉 5 日變化（口）'] = {fd[i]: fut[fd[i]] - fut[fd[i - 5]] for i in range(5, len(fd))}
# F1c：F1a 改近 250 個交易日百分位（第二版，避免部位結構漂移；只用當日以前資料，不看未來）
S['F1c 外資期貨淨未平倉 250 日百分位（%）'] = {fd[i]: round(sum(1 for x in fd[i - 249:i + 1] if fut[x] <= fut[fd[i]]) / 250 * 100, 1) for i in range(249, len(fd))}
bd = [d for d in dates if d in B]
f3 = {}
for i in range(19, len(bd)):
    w = bd[i - 19:i + 1]
    if all(value.get(x) for x in w): f3[bd[i]] = sum(B[x] for x in w) / sum(value[x] for x in w) * 100
S['F3 外資買賣超占成交值 20 日（%）'] = f3
f4, s = {}, 0
for d in bd:
    v = B[d]; s = (s + 1 if s >= 0 else 1) if v > 0 else (s - 1 if s <= 0 else -1) if v < 0 else 0; f4[d] = s
S['F4 外資連續買賣超天數'] = f4


def daily_test(sig, h):
    ds = [d for d in sorted(sig) if fwd(d, h) is not None]
    n = len(ds)
    if n < 200: return {'n': n, 'pass': False, 'why': f'交易日 {n} < 200'}
    cut = int(n * 0.6); IS, OS = ds[:cut], ds[cut:]
    x = lambda L: [sig[d] for d in L]; y = lambda L: [fwd(d, h) for d in L]
    best = None
    for side in (1, -1):
        for q in (0.2, 0.3, 0.4):
            v = sorted(x(IS), reverse=side == 1); th = v[int(len(v) * q) - 1]
            on = [d for d in IS if (sig[d] >= th if side == 1 else sig[d] <= th)]
            gap = mean(y(on)) - mean(y(IS))
            if best is None or gap > best[0]: best = (gap, side, q, th, len(on))
    gap, side, q, th, non = best
    on_o = [d for d in OS if (sig[d] >= th if side == 1 else sig[d] <= th)]
    gap_o = (mean(y(on_o)) - mean(y(OS))) if on_o else None
    return {'n': n, 'range': [ds[0], ds[-1]], 'ic_is': spearman(x(IS), y(IS)), 'ic_oos': spearman(x(OS), y(OS)),
            'rule': f'{"≥" if side == 1 else "≤"} {round(th, 3)}（樣本內{"最高" if side == 1 else "最低"} {int(q * 100)}%）',
            'is_on_days': non, 'is_gap_pct': round(gap * 100, 2), 'oos_on_days': len(on_o), 'oos_gap_pct': None if gap_o is None else round(gap_o * 100, 2),
            'oos_on_mean_pct': round(mean(y(on_o)) * 100, 2) if on_o else None, 'oos_all_mean_pct': round(mean(y(OS)) * 100, 2),
            'stable': (lambda a, b: a is not None and b is not None and a * b > 0)(spearman(x(IS), y(IS)), spearman(x(OS), y(OS))),
            'pass': bool(gap_o is not None and gap_o > 0 and len(on_o) >= 20),
            'why': ('樣本外仍有正差距' if gap_o is not None and gap_o > 0 and len(on_o) >= 20 else
                    '樣本外沒有觸發日' if not on_o else f'樣本外觸發只有 {len(on_o)} 日（< 20）' if len(on_o) < 20 else '樣本外差距 ≤ 0')}


out = {'generated_at': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'daily': {}, 'monthly': {}}
for k, sig in S.items():
    out['daily'][k] = {f'{h}日': daily_test(sig, h) for h in (20, 60)}

# 月口徑：外資持股比月變化，與 F3 月版（月買賣超占成交值，原口徑對照）
Q = json.load(open('data/qfii.json'))['series']
qm = sorted(m for m, v in Q.items() if v.get('ratio') is not None and not v.get('partial'))
mend = {}
for d in dates: mend[d[:7]] = d
months = sorted(mend)


def mret(m, k):
    i = months.index(m) if m in months else None
    if i is None or i + k >= len(months): return None
    return close[mend[months[i + k]]] / close[mend[m]] - 1


mon = {}
mon['F2 外資持股比月變化（百分點）'] = {qm[i]: Q[qm[i]]['ratio'] - Q[qm[i - 1]]['ratio'] for i in range(1, len(qm))}
bm = {}
for d in bd: bm.setdefault(d[:7], []).append(d)
mon['原口徑 外資月買賣超占成交值（%）'] = {m: sum(B[d] for d in L) / sum(value[d] for d in L) * 100 for m, L in bm.items() if len(L) >= 15 and all(value.get(d) for d in L) and m < months[-1]}
for k, sig in mon.items():
    res = {}
    for h in (1, 3):
        ms = [m for m in sorted(sig) if mret(m, h) is not None]
        n = len(ms); cut = int(n * 0.6); IS, OS = ms[:cut], ms[cut:]
        ic_o = spearman([sig[m] for m in OS], [mret(m, h) for m in OS])
        ic_i = spearman([sig[m] for m in IS], [mret(m, h) for m in IS])
        res[f'{h}個月'] = {'n': n, 'range': [ms[0], ms[-1]] if ms else None, 'ic_is': ic_i, 'ic_oos': ic_o, 'stable': bool(ic_i and ic_o and ic_i * ic_o > 0),
                         'pass': bool(n >= 120 and ic_o is not None and ic_o >= 0.05),
                         'why': ('通過' if n >= 120 and ic_o is not None and ic_o >= 0.05 else (f'月數 {n} < 120' if n < 120 else f'樣本外等級相關 {ic_o} < 0.05'))}
    out['monthly'][k] = res

# 目前值
latest = {}
for k, sig in {**S, **mon}.items():
    d = max(sig); latest[k] = {'date': d, 'value': round(sig[d], 3)}
out['latest'] = latest
out['fut_old'] = FUT_OLD or '未併入（r2_fut_old.py 尚未通過自我檢查或尚未回補完成）'
out['source'] = '期交所三大法人期貨（data/chips）、證交所 BFI82U、MI_QFIIS、加權指數歷史（data/taiex_hist.json）'
json.dump(out, open('data/r2_measure.json', 'w'), ensure_ascii=False, indent=1)
for sec in ('daily', 'monthly'):
    for k, v in out[sec].items():
        for h, r in v.items(): print(sec, k, h, {x: r.get(x) for x in ('n', 'range', 'ic_is', 'ic_oos', 'stable', 'rule', 'is_gap_pct', 'oos_on_days', 'oos_gap_pct', 'pass', 'why')})
print(latest)
