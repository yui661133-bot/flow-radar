"""R5 AI 供應鏈營收是領先指標嗎（第 2 步：檢驗）→ data/r5_lead.json（產業研究員＋量化研究員）

輸入：data/r5/rev_hist.json（公開資訊觀測站 t21sc03，25 家追蹤清單，2010 起，A 級）、data/taiex_hist.json（證交所加權指數）。
訊號（全部「計算衍生」）：
  S1 合計年增率（%）＝ Σ當月營收 ÷ Σ(當月營收 ÷ (1＋官方年增率)) − 1，只算當月有營收與年增率的公司（營收加權，台積電、鴻海占比大）
  S2 年增率轉折（百分點）＝ S1 近 3 個月平均 − 前 3 個月平均
  S3 中位數年增率（%）＝ 各公司官方年增率的中位數（等權，降低大型股主導）
只用當時已知：M 月營收在 M+1 月 10 日前公布，所以 M 月訊號對應「M+1 月底」起算的未來 1／3 個月加權指數報酬。
門檻（RESEARCH_DIRECTION 三之 2）：樣本外（後 40%）等級相關 ≥ 0.05、至少 120 個月、樣本內外同號。
另做：轉折事件（S2 由負轉正／由正轉負）之後報酬、與「過去 3 個月報酬」的相關（檢查是領先還是落後）。
電子類股指數歷史 repo 內尚無，寫「資料不足」。
"""
import json, math, statistics, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))


def rank(a):
    o = sorted(range(len(a)), key=lambda i: a[i]); r = [0.0] * len(a); i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[o[j + 1]] == a[o[i]]: j += 1
        for k in range(i, j + 1): r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def sp(x, y):
    if len(x) < 10: return None
    rx, ry = rank(x), rank(y); n = len(x); mx = sum(rx) / n; my = sum(ry) / n
    c = sum((a - mx) * (b - my) for a, b in zip(rx, ry)); vx = sum((a - mx) ** 2 for a in rx); vy = sum((b - my) ** 2 for b in ry)
    return round(c / math.sqrt(vx * vy), 3) if vx and vy else None


mean = lambda a: sum(a) / len(a) if a else None
pct = lambda v: round(v * 100, 2) if v is not None else None

H = json.load(open('data/r5/rev_hist.json'))
T = [r for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None]
mend = {}
for r in T: mend[r[0][:7]] = r[4]
last_day = T[-1][0]
months_px = sorted(m for m in mend if m < last_day[:7] or last_day[8:] >= '28')  # 只用已收完的月份
IDX = {m: i for i, m in enumerate(months_px)}


def nxt(m, k=1):
    y, mo = int(m[:4]), int(m[5:]) + k
    while mo > 12: y, mo = y + 1, mo - 12
    return f'{y:04d}-{mo:02d}'


def fwd(m, h, px=None):
    """訊號月 m → 從 m+1 月底起算 h 個月報酬（px 預設加權指數月底）"""
    px = px or {k: mend[k] for k in IDX}
    a = nxt(m); b = nxt(m, 1 + h)
    return px[b] / px[a] - 1 if px.get(a) and px.get(b) else None


def past(m, h=3):
    """訊號月 m 之前（到 m+1 月底為止）過去 h 個月報酬，用來看訊號是否只是追隨股價"""
    a = nxt(m, 1 - h); b = nxt(m)
    return mend[b] / mend[a] - 1 if a in IDX and b in IDX else None


S1, S3, NCO = {}, {}, {}
for m in sorted(H['d']):
    row = H['d'][m]; cur = prev = 0.0; ys = []
    for code, v in row.items():
        rev, yoy = (v + [None, None])[:2]
        if rev is None or yoy is None or yoy <= -100: continue
        cur += rev; prev += rev / (1 + yoy / 100); ys.append(yoy)
    if prev > 0 and len(ys) >= 10:
        S1[m] = (cur / prev - 1) * 100; S3[m] = statistics.median(ys); NCO[m] = len(ys)
ms = sorted(S1)
S2 = {ms[i]: mean([S1[x] for x in ms[i - 2:i + 1]]) - mean([S1[x] for x in ms[i - 5:i - 2]]) for i in range(5, len(ms))}


def test(sig, name, formula, px=None):
    F = lambda m, h: fwd(m, h, px)
    res = {}
    for h in (1, 3):
        xs = [m for m in sorted(sig) if F(m, h) is not None]; n = len(xs); c = int(n * 0.6)
        a = sp([sig[m] for m in xs[:c]], [F(m, h) for m in xs[:c]]); b = sp([sig[m] for m in xs[c:]], [F(m, h) for m in xs[c:]])
        # 樣本內前 30% 高／後 30% 低的門檻，樣本外看高低組報酬差
        srt = sorted(sig[m] for m in xs[:c]); hi_t, lo_t = srt[int(c * 0.7)], srt[int(c * 0.3)]
        hi = [F(m, h) for m in xs[c:] if sig[m] >= hi_t]; lo = [F(m, h) for m in xs[c:] if sig[m] <= lo_t]
        ok = n >= 120 and a is not None and b is not None and b >= 0.05 and a > 0
        why = '通過（樣本外等級相關 ≥ 0.05，方向穩定）' if ok else ('月數不足 120' if n < 120 else ('樣本外 < 0.05' if (b or 0) < 0.05 else '樣本內外方向不一致'))
        res[f'{h}個月'] = {'n': n, 'range': [xs[0], xs[-1]], 'oos_from': xs[c], 'ic_is': a, 'ic_oos': b,
                          'oos_hi_n': len(hi), 'oos_hi_mean_pct': pct(mean(hi)), 'oos_lo_n': len(lo), 'oos_lo_mean_pct': pct(mean(lo)),
                          'oos_all_mean_pct': pct(mean([F(m, h) for m in xs[c:]])), 'pass': ok, 'why': why}
    xs = [m for m in sorted(sig) if past(m) is not None]
    lag = sp([sig[m] for m in xs], [past(m) for m in xs])
    return {'name': name, 'formula': formula, 'tests': res, 'corr_with_past_3m_return': lag,
            'latest': [max(sig), round(sig[max(sig)], 2)]}


out = {'generated_at': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'grade': 'A（原始資料）／計算衍生（訊號）',
       'source': '公開資訊觀測站 t21sc03 月營收彙總表（data/r5/rev_hist.json）、證交所加權指數（data/taiex_hist.json）',
       'as_of': max(ms), 'months': len(ms), 'range': [ms[0], ms[-1]], 'companies_min': min(NCO.values()), 'companies_max': max(NCO.values()),
       'timing': 'M 月營收→M+1 月底起算未來報酬（月營收次月 10 日前公布）', 'threshold': '樣本外（後 40%）等級相關 ≥ 0.05、≥ 120 個月、樣本內外同號',
       'signals': {
           'S1': test(S1, '25 家合計營收年增率（%）', 'Σ營收 ÷ Σ(營收 ÷ (1＋年增率)) − 1'),
           'S2': test(S2, '年增率轉折（百分點）', 'S1 近 3 月平均 − 前 3 月平均'),
           'S3': test(S3, '25 家年增率中位數（%）', '各公司官方年增率中位數')}}
# 轉折事件：S2 由負轉正（向上轉折）、由正轉負（向下轉折）
ev = {'up': [], 'down': []}
k2 = sorted(S2)
for i in range(1, len(k2)):
    p, c = S2[k2[i - 1]], S2[k2[i]]
    if p < 0 <= c: ev['up'].append(k2[i])
    if p >= 0 > c: ev['down'].append(k2[i])
base3 = [fwd(m, 3) for m in k2 if fwd(m, 3) is not None]
out['turns'] = {t: {'n': len(v), 'fwd3_mean_pct': pct(mean([fwd(m, 3) for m in v if fwd(m, 3) is not None])),
                    'fwd3_hit_pct': round(100 * mean([1 if fwd(m, 3) > 0 else 0 for m in v if fwd(m, 3) is not None]), 1) if v else None,
                    'last': v[-3:]} for t, v in ev.items()}
out['turns']['all_fwd3_mean_pct'] = pct(mean(base3))
out['turns']['note'] = '轉折事件不設門檻、樣本重疊（3 個月報酬互相重疊），只作描述，不作上架依據'
try:
    _E = json.load(open('data/r5/elec_m.json'))
    EL = {m: v.get('電子類指數') for m, v in _E['d'].items() if v and v.get('電子類指數') and m in IDX}
except FileNotFoundError:
    EL = {}
if len(EL) >= 125:
    out['electronics'] = {'source': '證交所 MI_INDEX type=IND 電子類指數（月底，data/r5/elec_m.json）', 'months': len(EL), 'range': [min(EL), max(EL)],
                          'signals': {k: test(v, n, '同上', EL) for k, v, n in (('S1', S1, '合計年增率'), ('S2', S2, '年增率轉折'), ('S3', S3, '年增率中位數'))}}
else:
    out['electronics'] = f'資料不足：電子類指數月底值只有 {len(EL)} 個月（r5_elec.py 回補中，需 ≥ 125 個月）'
out['bias'] = ['追蹤清單是 2026 年依 AI 題材挑選（事後挑選偏誤），通過也要以全市場電子業月營收重做對照',
               '台積電、鴻海、廣達營收占比大，S1 近似大型權值股營收；S3 中位數用來對照']
out['latest_series'] = {m: [round(S1[m], 2), round(S2[m], 2) if m in S2 else None, round(S3[m], 2), NCO[m]] for m in ms[-24:]}
out['pass_any'] = any(t['pass'] for s in out['signals'].values() for t in s['tests'].values())
out['pass_any_electronics'] = any(t['pass'] for s in out['electronics']['signals'].values() for t in s['tests'].values()) if isinstance(out['electronics'], dict) else None
json.dump(out, open('data/r5_lead.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in ('months', 'range', 'companies_min', 'pass_any', 'electronics', 'pass_any_electronics')}, ensure_ascii=False, indent=1))
