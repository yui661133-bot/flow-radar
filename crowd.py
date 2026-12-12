"""法人擁擠度 第 1 步：外資持股比「水準」口徑的歷史檢驗（量化研究員；docs/decisions/inst-direction.md）

問題：外資持股比偏高（部位擁擠）時，之後加權指數報酬是否較差（反向）？
R2 已檢驗「月變化」（F2，樣本內外方向相反不採用）；這裡改看「水準相對自己過去」：
  C1 持股比偏離過去 12 個月平均（百分點）
  C2 持股比 12 個月變化（百分點）
  C3 持股比在過去 36 個月的百分位（%）
資料：data/qfii.json（證交所 MI_QFIIS×MI_INDEX 收盤價計算，月底值，當月底即可得，不需延後）；
      data/taiex_hist.json（加權指數月底收盤，價格指數、未含息）。
門檻（RESEARCH_DIRECTION 三之 2）：月資料至少 120 個月；前 60% 定方向（等級相關正負號），
  後 40% 樣本外等級相關同方向且絕對值 ≥ 0.05 才算通過。未通過照樣公開。
輸出 data/crowd.json。研究用，不是買賣建議。
"""
import json, math, datetime as dt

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


T = [r for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None]
mend = {}
for r in T: mend[r[0][:7]] = r
months = sorted(mend)
today_m = dt.datetime.now(TZ).strftime('%Y-%m')
months = [m for m in months if m < today_m]  # 當月未結束不算月底


def mret(m, k):
    if m not in months: return None
    i = months.index(m)
    if i + k >= len(months): return None
    return mend[months[i + k]][4] / mend[m][4] - 1


Q = json.load(open('data/qfii.json'))['series']
qm = sorted(m for m, v in Q.items() if v.get('ratio') is not None and not v.get('partial') and m < today_m)
R = {m: Q[m]['ratio'] for m in qm}
sig = {'C1 持股比偏離 12 個月平均（百分點）': {}, 'C2 持股比 12 個月變化（百分點）': {}, 'C3 持股比 36 個月百分位（%）': {}}
for i, m in enumerate(qm):
    if i >= 12:
        past = [R[qm[j]] for j in range(i - 12, i)]
        sig['C1 持股比偏離 12 個月平均（百分點）'][m] = R[m] - sum(past) / 12
        sig['C2 持股比 12 個月變化（百分點）'][m] = R[m] - R[qm[i - 12]]
    if i >= 35:
        win = [R[qm[j]] for j in range(i - 35, i + 1)]
        sig['C3 持股比 36 個月百分位（%）'][m] = sum(1 for v in win if v <= R[m]) / len(win) * 100

# 第 2 步：CFTC COT 非商業淨部位占未平倉（data/cot_hist.json，cot_hist.py 由 Actions 回補）對美股指數（FRED 月底值，data/longrun.json）
import os
RET = {k: mret for k in sig}
SIGNOTE = {}
if os.path.exists('data/cot_hist.json'):
    C = json.load(open('data/cot_hist.json')).get('series', {})
    L = json.load(open('data/longrun.json'))['series']
    for code, idx, nm in (('209742', 'NASDAQCOM', 'Nasdaq 100 E-mini → 那斯達克指數'), ('13874A', 'SP500', 'S&P 500 E-mini → S&P 500')):
        obs = (C.get(code) or {}).get('obs') or []
        px = {o[0][:7]: o[1] for o in (L.get(idx) or {}).get('obs', []) if o[1] is not None and o[0][:7] < today_m}
        if not obs or not px: continue
        pm = sorted(px)
        # 月底已公布的最後一筆（報告日週二＋3 日週五公布）
        mv = {}
        for d, net, oi in obs:
            pub = (dt.date.fromisoformat(d) + dt.timedelta(days=3)).isoformat()[:7]
            mv[pub] = net / oi * 100
        cm = sorted(m for m in mv if m < today_m)
        a, b = f'C4 COT 淨部位占未平倉 36 個月百分位（{nm}）', f'C5 COT 淨部位占未平倉偏離 12 個月平均（{nm}）'
        sig[a], sig[b] = {}, {}
        for i, m in enumerate(cm):
            if i >= 12: sig[b][m] = mv[m] - sum(mv[cm[j]] for j in range(i - 12, i)) / 12
            if i >= 35:
                w = [mv[cm[j]] for j in range(i - 35, i + 1)]; sig[a][m] = sum(1 for v in w if v <= mv[m]) / len(w) * 100

        def r_(m, k, px=px, pm=pm):
            if m not in px: return None
            i = pm.index(m)
            return px[pm[i + k]] / px[m] - 1 if i + k < len(pm) else None
        RET[a] = RET[b] = r_
        SIGNOTE[a] = SIGNOTE[b] = f'{idx} 為 FRED 月底值（價格指數）；COT 以公布日（報告日＋3 日）所在月份歸月'
else:
    SIGNOTE['C4/C5'] = '資料不足：data/cot_hist.json 尚未回補（cot_hist.py 由 Actions 執行）'

out = {'generated_at': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'grade': 'A（官方原始值計算衍生）',
       'source': '證交所 MI_QFIIS、MI_INDEX（data/qfii.json）、加權指數月底收盤（data/taiex_hist.json）',
       'formula': {'C1': '當月持股比 − 前 12 個月平均', 'C2': '當月持股比 − 12 個月前', 'C3': '當月持股比在含當月 36 個月中的百分位'},
       'rule': '前 60% 定方向；後 40% 等級相關同方向且 |值| ≥ 0.05、月數 ≥ 120 才通過',
       'note': '研究用，不是買賣建議。報酬為價格指數，未含息。', 'tests': {}, 'latest': {}}
for k, s in sig.items():
    mret = RET.get(k, mret); res = {}
    for h in (1, 3, 6):
        ms = [m for m in sorted(s) if mret(m, h) is not None]
        n = len(ms); cut = int(n * 0.6); IS, OS = ms[:cut], ms[cut:]
        ic_i = spearman([s[m] for m in IS], [mret(m, h) for m in IS])
        ic_o = spearman([s[m] for m in OS], [mret(m, h) for m in OS])
        stable = bool(ic_i and ic_o and ic_i * ic_o > 0)
        ok = bool(n >= 120 and stable and abs(ic_o) >= 0.05)
        why = '通過' if ok else (f'月數 {n} < 120（資料不足）' if n < 120 else ('樣本內外方向相反' if not stable else f'樣本外 |等級相關| {abs(ic_o)} < 0.05'))
        # 樣本外：訊號最高 30%（最擁擠）對全部的平均報酬
        hi = sorted(OS, key=lambda m: s[m])[-max(1, round(len(OS) * 0.3)):] if OS else []
        res[f'{h}個月'] = {'n': n, 'range': [ms[0], ms[-1]] if ms else None, 'ic_is': ic_i, 'ic_oos': ic_o,
                         'direction': ('反向（越擁擠之後越差）' if ic_i and ic_i < 0 else '順向') if ic_i else None,
                         'stable': stable, 'pass': ok, 'why': why,
                         'oos_top30_mean_pct': round(sum(mret(m, h) for m in hi) / len(hi) * 100, 2) if hi else None,
                         'oos_all_mean_pct': round(sum(mret(m, h) for m in OS) / len(OS) * 100, 2) if OS else None}
    out['tests'][k] = res
    m = max(s); out['latest'][k] = {'month': m, 'value': round(s[m], 2)}
out['notes'] = SIGNOTE
out['as_of'] = qm[-1]
out['status'] = []
json.dump(out, open('data/crowd.json', 'w'), ensure_ascii=False, indent=1)
for k, v in out['tests'].items():
    for h, r in v.items(): print(k, h, {x: r[x] for x in ('n', 'range', 'ic_is', 'ic_oos', 'stable', 'pass', 'why', 'oos_top30_mean_pct', 'oos_all_mean_pct')})
print(out['latest'])
