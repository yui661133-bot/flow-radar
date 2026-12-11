"""五條件進場檢核：歷史回測與門檻檢驗 → data/five.json

資料（全部官方）：加權指數收盤與成交值（data/taiex_hist.json，1990 起）、上市融資餘額（data/margin_hist.json，2010 起回補中）、
外資買賣超（data/bfi82u_hist.json，2004 起回補中）。
做法：
  1. 每個條件列出幾個候選門檻（含網站原本的門檻）。
  2. 前 60% 的樣本挑「條件成立時，未來 20 個交易日平均報酬 − 不成立時平均報酬」最大的門檻（樣本內），
     後 40% 檢驗同一門檻是否仍有正的差距（樣本外）。樣本外差距 > 0 才採用，否則維持原門檻並標示「未通過」。
  3. 用採用的門檻算每天成立幾個條件，分組統計未來 20／60 個交易日報酬與上漲機率。
只用當天收盤後已知的資料；未來報酬從隔天起算（以收盤價計）。
"""
import json, datetime as dt
from statistics import mean

OUT = 'data/five.json'
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))


def J(p, d=None):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return d


def main():
    T = [r for r in J('data/taiex_hist.json')['rows'] if r[4] is not None]
    D = [r[0] for r in T]; C = [r[4] for r in T]; V = [r[5] for r in T]; N = len(T)
    MG = {r[0]: r[1:] for r in (J('data/margin_hist.json', {}) or {}).get('rows', [])}
    BF = {r[0]: r[1] for r in (J('data/bfi82u_hist.json', {}) or {}).get('rows', []) if r[1] is not None}
    idx = {d: i for i, d in enumerate(D)}

    def fwd(i, h): return (C[i + h] / C[i] - 1) * 100 if i + h < N else None

    # ---- 各條件：給定門檻 p，在第 i 天是否成立（None＝資料不足） ----
    def c1(i, p):
        s, l = p
        if i < l: return None
        return min(C[i - s + 1:i + 1]) >= min(C[i - l + 1:i - s + 1])
    def c2(i, n):
        if i < n: return None
        return C[i] >= sum(C[i - n + 1:i + 1]) / n
    def c3(i, x):
        if i < 21 or V[i] is None: return None
        prev = [v for v in V[i - 20:i] if v is not None]
        if len(prev) < 15: return None
        return C[i] > C[i - 1] and V[i] / mean(prev) >= x
    def c4(i, t):
        m = MG.get(D[i])
        if not m or m[0] in (None, 0) or m[1] is None: return None
        return (m[1] / m[0] - 1) * 100 < t
    def c5(i, k):
        if i < 4: return None
        xs = [BF.get(D[j]) for j in range(i - 4, i + 1)]
        if any(x is None for x in xs): return None
        return sum(1 for x in xs if x > 0) >= k

    SPEC = [
        ('利空不跌', c1, [(3, 15), (5, 20), (10, 40)], (5, 20), lambda p: f'近 {p[0]} 日最低收盤不破前 {p[1] - p[0]} 日低點'),
        ('站上月線', c2, [10, 20, 60], 20, lambda p: f'收盤高於 {p} 日均線'),
        ('量價確認', c3, [0.8, 1.0, 1.2, 1.5], 1.0, lambda p: f'上漲且成交值 ≥ 20 日均的 {p} 倍'),
        ('融資乾淨', c4, [0.1, 0.3, 0.5, 1.0], 0.3, lambda p: f'上市融資單日增幅 < {p}%'),
        ('法人續買', c5, [2, 3, 4, 5], 3, lambda p: f'外資近 5 日至少 {p} 天買超'),
    ]
    H = 20

    def edge(fn, p, ii):
        t = [fwd(i, H) for i in ii if fn(i, p) is True and fwd(i, H) is not None]
        f = [fwd(i, H) for i in ii if fn(i, p) is False and fwd(i, H) is not None]
        if len(t) < 30 or len(f) < 30: return None
        return {'edge': round(mean(t) - mean(f), 2), 'n_true': len(t), 'n_false': len(f), 'avg_true': round(mean(t), 2), 'avg_false': round(mean(f), 2),
                'up_true': round(sum(1 for x in t if x > 0) / len(t) * 100), 'up_false': round(sum(1 for x in f if x > 0) / len(f) * 100)}

    conds, adopt = [], {}
    for name, fn, cands, default, desc in SPEC:
        ii = [i for i in range(N) if fn(i, default) is not None and fwd(i, H) is not None]
        if len(ii) < 200:
            conds.append({'name': name, 'status': 'insufficient', 'n': len(ii), 'param': default, 'default': default, 'desc': desc(default),
                          'from': D[ii[0]] if ii else None, 'note': f'歷史資料不足（{len(ii)} 天，至少需要 200 天），回補中'})
            adopt[name] = default; continue
        cut = ii[int(len(ii) * .6)]
        ins = [i for i in ii if i < cut]; oos = [i for i in ii if i >= cut]
        res = []
        for p in cands:
            a, b = edge(fn, p, ins), edge(fn, p, oos)
            res.append({'param': p, 'desc': desc(p), 'in': a, 'out': b})
        best = max((r for r in res if r['in']), key=lambda r: r['in']['edge'], default=None)
        dflt = next(r for r in res if r['param'] == default)
        passed = bool(best and best['out'] and best['out']['edge'] > 0)
        keep = not passed and bool(dflt['out'] and dflt['out']['edge'] > 0)
        chosen = best if passed else dflt
        adopt[name] = chosen['param']
        full = edge(fn, chosen['param'], ii)
        conds.append({'name': name, 'status': 'pass' if passed else 'keep' if keep else 'fail', 'param': chosen['param'], 'default': default, 'desc': chosen['desc'],
                      'changed': passed and chosen['param'] != default, 'from': D[ii[0]], 'to': D[ii[-1]], 'n': len(ii), 'split': D[cut],
                      'full': full, 'candidates': res})

    # ---- 成立數分組（只算五個條件都有資料的日子；另給只用前三個價量條件的長期版） ----
    fnmap = {s[0]: s[1] for s in SPEC}
    def count_stats(names):
        G = {}
        for i in range(N):
            vs = [fnmap[n](i, adopt[n]) for n in names]
            if any(v is None for v in vs): continue
            k = sum(1 for v in vs if v); f20, f60 = fwd(i, 20), fwd(i, 60)
            if f20 is None: continue
            g = G.setdefault(k, {'f20': [], 'f60': [], 'd': []}); g['f20'].append(f20); g['d'].append(D[i])
            if f60 is not None: g['f60'].append(f60)
        out = []
        for k in sorted(G):
            g = G[k]
            out.append({'k': k, 'n': len(g['f20']), 'avg20': round(mean(g['f20']), 2), 'up20': round(sum(1 for x in g['f20'] if x > 0) / len(g['f20']) * 100),
                        'avg60': round(mean(g['f60']), 2) if g['f60'] else None, 'up60': round(sum(1 for x in g['f60'] if x > 0) / len(g['f60']) * 100) if g['f60'] else None,
                        'from': g['d'][0], 'to': g['d'][-1]})
        return out
    all5 = count_stats([s[0] for s in SPEC]); px3 = count_stats(['利空不跌', '站上月線', '量價確認'])
    base = [fwd(i, 20) for i in range(N) if fwd(i, 20) is not None]
    o = {'generated_at': NOW.isoformat(timespec='minutes'), 'grade': 'C', 'kind': '計算衍生（官方原始資料）', 'horizon': H,
         'method': '前 60% 樣本挑門檻、後 40% 樣本外檢驗；樣本外仍有正差距才採用，否則維持原門檻',
         'conditions': conds, 'adopted': adopt, 'count_all5': all5, 'count_px3': px3,
         'base20': {'avg': round(mean(base), 2), 'up': round(sum(1 for x in base if x > 0) / len(base) * 100), 'n': len(base), 'from': D[0]},
         'coverage': {'taiex': [D[0], D[-1]], 'margin': [min(MG), max(MG)] if MG else None, 'foreign': [min(BF), max(BF)] if BF else None}}
    json.dump(o, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    for c in conds: print(c['name'], c['status'], c['param'], c.get('n'), c.get('full'), c.get('note', ''))
    print('all5', all5); print('px3', px3); print('coverage', o['coverage'])


if __name__ == '__main__':
    main()
