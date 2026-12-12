"""R4 散戶行為是反向指標嗎（第一版：融資）→ data/r4_retail.json（AI 應用與自動化工程師＋量化研究員）

已有足夠歷史的只有融資：
  M1 融資餘額年增率（月底，2002 起）← data/twhist.json margin（證交所 MI_MARGN 月底，億元）
  M2 融資餘額 60 日變化率（日，2019-07 起）← data/margin_hist.json（證交所 MI_MARGN）
目標：加權指數未來 1／3／6 個月報酬（月）、未來 20／60 個交易日報酬（日）。反向指標＝高值之後報酬較差（等級相關為負）。
門檻：月資料樣本外（後 40%）等級相關 ≤ −0.05（反向）且 ≥ 120 個月，樣本內外同號；日資料 ≥ 200 交易日，前 60% 挑門檻，後 40% 觸發日報酬仍低於平均。
其他候選（信貸人數、PTT 情緒、定期定額、新開戶）歷史不足或尚無資料，列出期數與原因，不估算。
"""
import json, math, datetime as dt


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
T = [r for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None]
dates = [r[0] for r in T]; close = {r[0]: r[4] for r in T}; pos = {d: i for i, d in enumerate(dates)}
mend = {}
for d in dates: mend[d[:7]] = d
cur = dates[-1][:7]; months = sorted(m for m in mend if m < cur)


def mret(m, k):
    if m not in months: return None
    i = months.index(m)
    return close[mend[months[i + k]]] / close[mend[m]] - 1 if i + k < len(months) else None


def fwd(d, h):
    i = pos.get(d)
    return close[dates[i + h]] / close[d] - 1 if i is not None and i + h < len(dates) else None


out = {'generated_at': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes'), 'monthly': {}, 'daily': {}, 'insufficient': []}
M = json.load(open('data/twhist.json'))['margin']
mm = sorted(m for m in M if m < cur and M[m] and M[m][1])
m1 = {}
for m in mm:
    y = f'{int(m[:4]) - 1}{m[4:]}'
    if y in M and M[y] and M[y][1]: m1[m] = (M[m][1] / M[y][1] - 1) * 100
res = {}
for h in (1, 3, 6):
    ms = [m for m in sorted(m1) if mret(m, h) is not None]; n = len(ms); c = int(n * 0.6)
    a = sp([m1[m] for m in ms[:c]], [mret(m, h) for m in ms[:c]]); b = sp([m1[m] for m in ms[c:]], [mret(m, h) for m in ms[c:]])
    # 高檔（樣本內前 20%）之後的平均報酬
    th = sorted(m1[m] for m in ms[:c])[int(c * 0.8)]
    hi_o = [mret(m, h) for m in ms[c:] if m1[m] >= th]
    ok = n >= 120 and b is not None and b <= -0.05 and a is not None and a < 0
    res[f'{h}個月'] = {'n': n, 'range': [ms[0], ms[-1]], 'ic_is': a, 'ic_oos': b, 'hi_threshold_pct': round(th, 1), 'oos_hi_months': len(hi_o),
                     'oos_hi_mean_pct': round(mean(hi_o) * 100, 2) if hi_o else None, 'oos_all_mean_pct': round(mean([mret(m, h) for m in ms[c:]]) * 100, 2),
                     'pass': ok, 'why': '通過（反向且方向穩定）' if ok else ('月數不足' if n < 120 else '樣本外不是反向或方向不穩')}
out['monthly']['M1 融資餘額年增率（%）'] = res
D = {r[0]: r[2] for r in json.load(open('data/margin_hist.json'))['rows'] if r[2]}
dd = [d for d in dates if d in D]
m2 = {dd[i]: (D[dd[i]] / D[dd[i - 60]] - 1) * 100 for i in range(60, len(dd))}
res = {}
for h in (20, 60):
    ds = [d for d in sorted(m2) if fwd(d, h) is not None]; n = len(ds); c = int(n * 0.6); IS, OS = ds[:c], ds[c:]
    best = None
    for q in (0.2, 0.3, 0.4):
        th = sorted((m2[d] for d in IS), reverse=True)[int(len(IS) * q) - 1]
        on = [fwd(d, h) for d in IS if m2[d] >= th]; gap = mean([fwd(d, h) for d in IS]) - mean(on)
        if best is None or gap > best[0]: best = (gap, q, th, len(on))
    gap, q, th, non = best
    on_o = [fwd(d, h) for d in OS if m2[d] >= th]; gap_o = mean([fwd(d, h) for d in OS]) - mean(on_o) if on_o else None
    a = sp([m2[d] for d in IS], [fwd(d, h) for d in IS]); b = sp([m2[d] for d in OS], [fwd(d, h) for d in OS])
    ok = n >= 200 and gap_o is not None and gap_o > 0 and len(on_o) >= 20
    res[f'{h}日'] = {'n': n, 'range': [ds[0], ds[-1]], 'ic_is': a, 'ic_oos': b, 'rule': f'≥ {round(th, 1)}%（樣本內最高 {int(q * 100)}%）', 'is_gap_pct': round(gap * 100, 2),
                    'oos_on_days': len(on_o), 'oos_gap_pct': round(gap_o * 100, 2) if gap_o is not None else None, 'pass': ok,
                    'why': '通過（觸發後報酬低於平均）' if ok else '樣本外觸發後報酬未低於平均或觸發不足'}
out['daily']['M2 融資餘額 60 日變化率（%）'] = res
# M3～M5 信貸、消費貸款戶數、證券劃撥餘額年增率（月／季）：用 data/retail_money_hist.json 完整歷史；
# 依公布延遲平移（聯徵約 4 個月、金管會銀行局 2 個月、央行 1 個月），訊號在「資料月＋延遲」月底才算已知。
LAG = {'jcic_n': 4, 'loan_pl_n': 2, 'settle': 1}
try: RH = json.load(open('data/retail_money_hist.json'))['series']
except Exception: RH = None
R = RH or json.load(open('data/retail_money.json'))['series']


def madd(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    y += (mo - 1) // 12; mo = (mo - 1) % 12 + 1
    return f'{y}-{mo:02d}'


for k in ('jcic_n', 'loan_pl_n', 'settle'):
    s = R.get(k)
    if not s: out['insufficient'].append({'name': k, 'periods': 0, 'why': '來源無資料'}); continue
    ob = {p[:7]: v for p, v in s['obs'] if v}
    yoy = {m: (v / ob[madd(m, -12)] - 1) * 100 for m, v in ob.items() if madd(m, -12) in ob}
    sig = {madd(m, LAG[k]): v for m, v in yoy.items() if madd(m, LAG[k]) < cur}  # 已知月份 → 年增率
    span = (lambda a: (int(a[-1][:4]) - int(a[0][:4])) * 12 + int(a[-1][5:]) - int(a[0][5:]) + 1)(sorted(sig)) if sig else 0
    nm = f"{s['name']}年增率（%，延後 {LAG[k]} 個月）"
    if span < 120:
        out['insufficient'].append({'name': s['name'], 'periods': len(s['obs']), 'freq': s['freq'],
                                    'why': ('完整歷史仍不足 120 個月' if RH else '尚未有完整歷史檔（retail_money_hist.json），只有網站用 60 期') + f'（可檢驗跨度 {span} 個月）'})
        continue
    res = {}
    for h in (1, 3, 6):
        ms = [m for m in sorted(sig) if mret(m, h) is not None]; n = len(ms); c = int(n * 0.6)
        a = sp([sig[m] for m in ms[:c]], [mret(m, h) for m in ms[:c]]); b = sp([sig[m] for m in ms[c:]], [mret(m, h) for m in ms[c:]])
        sp_ = span if h == 1 else span - h
        ok = sp_ >= 120 and b is not None and b <= -0.05 and a is not None and a < 0
        res[f'{h}個月'] = {'n': n, 'span_months': sp_, 'range': [ms[0], ms[-1]] if ms else None, 'ic_is': a, 'ic_oos': b, 'pass': ok,
                         'why': '通過（反向且方向穩定）' if ok else ('跨度不足 120 個月' if sp_ < 120 else '樣本外不是反向或方向不穩')}
    out['monthly'][nm] = res
# M7 有交易人數年增率、M8 本國自然人交易比重（證交所 C02001 統計概要，月；次月初公布 → 延後 1 個月）← data/r4/activity.json
try: AV = json.load(open('data/r4/activity.json'))['m']
except Exception: AV = {}


def mtest(sig, span):
    res = {}
    for h in (1, 3, 6):
        ms = [m for m in sorted(sig) if mret(m, h) is not None]; n = len(ms); c = int(n * 0.6)
        a = sp([sig[m] for m in ms[:c]], [mret(m, h) for m in ms[:c]]); b = sp([sig[m] for m in ms[c:]], [mret(m, h) for m in ms[c:]])
        sp_ = span if h == 1 else span - h
        th = sorted(sig[m] for m in ms[:c])[int(c * 0.8)] if c else None
        hi_o = [mret(m, h) for m in ms[c:] if th is not None and sig[m] >= th]
        ok = sp_ >= 120 and b is not None and b <= -0.05 and a is not None and a < 0
        res[f'{h}個月'] = {'n': n, 'span_months': sp_, 'range': [ms[0], ms[-1]] if ms else None, 'ic_is': a, 'ic_oos': b,
                         'hi_threshold': round(th, 2) if th is not None else None, 'oos_hi_months': len(hi_o),
                         'oos_hi_mean_pct': round(mean(hi_o) * 100, 2) if hi_o else None,
                         'oos_all_mean_pct': round(mean([mret(m, h) for m in ms[c:]]) * 100, 2) if ms[c:] else None, 'pass': ok,
                         'why': '通過（反向且方向穩定）' if ok else ('跨度不足 120 個月' if sp_ < 120 else '樣本外不是反向或方向不穩')}
    return res


spanf = lambda a: (int(a[-1][:4]) - int(a[0][:4])) * 12 + int(a[-1][5:]) - int(a[0][5:]) + 1 if a else 0
tp = {m: v[3] for m, v in AV.items() if v and v[3]}
m7 = {m: (v / tp[madd(m, -12)] - 1) * 100 for m, v in tp.items() if madd(m, -12) in tp}
s7 = {madd(m, 1): v for m, v in m7.items() if madd(m, 1) < cur}
s8 = {madd(m, 1): v[4] for m, v in AV.items() if v and v[4] is not None and madd(m, 1) < cur}
s9 = {m: v - s8[madd(m, -12)] for m, v in s8.items() if madd(m, -12) in s8}  # 去除長期下降趨勢：12 個月變化（百分點）
for nm, sg in (('有交易人數年增率（%，延後 1 個月）', s7), ('本國自然人成交比重（%，延後 1 個月）', s8), ('本國自然人成交比重 12 個月變化（百分點，延後 1 個月）', s9)):
    if spanf(sorted(sg)) < 120:
        out['insufficient'].append({'name': nm, 'periods': len(sg), 'freq': 'M', 'why': f'證交所 C02001 可檢驗跨度 {spanf(sorted(sg))} 個月，未達 120 個月'})
    else:
        out['monthly'][nm] = mtest(sg, spanf(sorted(sg)))
S = json.load(open('data/social.json'))
out['insufficient'].append({'name': 'PTT 股票版情緒', 'periods': len(S['days']), 'freq': 'D', 'why': '只有近期資料，未達 200 交易日'})
out['insufficient'].append({'name': '定期定額投資戶數', 'periods': 0, 'freq': 'M', 'why': '證交所官方排行月報表 2021-08 起，最多約 64 個月，未達 120 個月門檻'})
# M6 證券新開戶人數年增率（證交所 C02012，月；每月第 1 個營業日公布 → 延後 1 個月）← data/r4/accounts.json
try: AC = json.load(open('data/r4/accounts.json'))['m']
except Exception: AC = {}
ob = {m: v[0] for m, v in AC.items() if v and v[0]}
yoy = {m: (v / ob[madd(m, -12)] - 1) * 100 for m, v in ob.items() if madd(m, -12) in ob and ob[madd(m, -12)] > 0}
sig = {madd(m, 1): v for m, v in yoy.items() if madd(m, 1) < cur}
span = (lambda a: (int(a[-1][:4]) - int(a[0][:4])) * 12 + int(a[-1][5:]) - int(a[0][5:]) + 1)(sorted(sig)) if sig else 0
if span < 120:
    out['insufficient'].append({'name': '證券新開戶人數', 'periods': len(ob), 'freq': 'M', 'why': f'證交所 C02012 已取得 {len(ob)} 個月，年增率可檢驗跨度 {span} 個月，未達 120 個月'})
else:
    res = {}
    for h in (1, 3, 6):
        ms = [m for m in sorted(sig) if mret(m, h) is not None]; n = len(ms); c = int(n * 0.6)
        a = sp([sig[m] for m in ms[:c]], [mret(m, h) for m in ms[:c]]); b = sp([sig[m] for m in ms[c:]], [mret(m, h) for m in ms[c:]])
        sp_ = span if h == 1 else span - h
        ok = sp_ >= 120 and b is not None and b <= -0.05 and a is not None and a < 0
        res[f'{h}個月'] = {'n': n, 'span_months': sp_, 'range': [ms[0], ms[-1]] if ms else None, 'ic_is': a, 'ic_oos': b, 'pass': ok,
                         'why': '通過（反向且方向穩定）' if ok else ('跨度不足 120 個月' if sp_ < 120 else '樣本外不是反向或方向不穩')}
    out['monthly']['證券新開戶人數年增率（%，延後 1 個月）'] = res
out['latest'] = {'M1': [max(m1), round(m1[max(m1)], 1)], 'M2': [max(m2), round(m2[max(m2)], 1)]}
if yoy: out['latest']['M6'] = [max(yoy), round(yoy[max(yoy)], 1)]
if m7: out['latest']['M7'] = [max(m7), round(m7[max(m7)], 1)]
if AV: out['latest']['M8'] = [max(AV), AV[max(AV)][4]]
out['source'] = '證交所 MI_MARGN（data/twhist.json、data/margin_hist.json）、加權指數（data/taiex_hist.json）、央行／金管會銀行局／聯徵中心（data/retail_money_hist.json）、證交所投資人開戶人數變動統計表 C02012（data/r4/accounts.json）、證交所證券市場統計概要 C02001（data/r4/activity.json）'
json.dump(out, open('data/r4_retail.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in ('monthly', 'daily', 'latest')}, ensure_ascii=False, indent=0))
