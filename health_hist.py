"""盤勢體檢：歷史驗證版（台股）→ data/health.json

目的：拿掉「研究假設權重」。五個面向各自建立歷史紀錄（只用當時已公布的資料），
用未來 1／3／6 個月加權指數報酬檢驗每個面向是否真的有用，權重由歷史檢驗結果決定。

面向（每月底取樣，分數 0～100，皆為「當時以前資料」的擴張視窗百分位）：
  資金面  外資及陸資月買賣超 ÷ 當月上市成交值（證交所 BFI82U 月報、加權指數成交金額）
  總經面  國發會景氣對策信號綜合分數、領先指標 3 個月變化（延後 2 個月，避免用到當時未公布的數字）
  位階    上市個股本益比中位數、加權指數距 10 個月均線（越貴分數越低）
  情緒    上市融資餘額年增率（越熱分數越低，反向）
  風險    data/risk.json 中期風險分數（越危險分數越低）
權重：每個月只用「當時已經知道結果」的樣本（未來 3 個月報酬已實現）計算各面向的等級相關係數（Spearman IC），
      權重 ∝ IC；IC < 0.05 的面向權重為 0（歷史上沒有預測力或只是雜訊）。至少 60 個月樣本才開始。
回測：用上述「當時的權重」算出的綜合分數（樣本外），分組看未來報酬與上漲機率。
"""
import json, bisect, os, ssl, time, urllib.request, datetime as dt
from statistics import mean

OUT = 'data/health.json'
CACHE = 'data/bfi82u_month.json'
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar research; +https://github.com/yui661133-bot/flow-radar)'}


def J(p): return json.load(open(p, encoding='utf-8'))


def num(x):
    try: return float(str(x).replace(',', ''))
    except Exception: return None


def ym_add(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) + k
    y += (m - 1) // 12; m = (m - 1) % 12 + 1
    return f'{y:04d}-{m:02d}'


# ---------- 外資月買賣超（BFI82U 月報，逐月快取） ----------
def bfi_month():
    try: C = J(CACHE)
    except Exception: C = {'source': '證交所 BFI82U 三大法人買賣金額統計表（月報）', 'url': 'https://www.twse.com.tw/zh/trading/foreign/bfi82u.html', 'unit': '億元', 'rows': {}, 'empty': []}
    R = C['rows']; ym = '2004-04'; cur = NOW.strftime('%Y-%m'); n = 0; fail = 0
    while ym <= cur:
        need = (ym not in R and ym not in C['empty'] or ym >= ym_add(cur, -1)) and not os.environ.get('NOFETCH')
        if need and n < 400:
            y, m = int(ym[:4]), int(ym[5:7]); last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
            if last > NOW.date(): last = NOW.date()
            url = f'https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=month&monthDate={y:04d}{m:02d}01&response=json'
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r: d = json.loads(r.read().decode('utf-8'))
                n += 1
                rows = d.get('data') or []
                f = [x for x in rows if x and ('外資' in x[0] and '自營' not in x[0])]
                tot = [x for x in rows if x and '合計' in x[0]]
                if f:
                    R[ym] = {'foreign': round(num(f[0][3]) / 1e8, 2), 'total': round(num(tot[0][3]) / 1e8, 2) if tot else None}
                    if ym in C['empty']: C['empty'].remove(ym)
                elif d.get('stat') and ym < ym_add(cur, -1) and ym not in C['empty']: C['empty'].append(ym)
                fail = 0
            except Exception as e:
                print('BFI82U', ym, e); fail += 1
                if fail >= 6: print('BFI82U 連續失敗，停止本次補抓'); break
            time.sleep(1.2)
        ym = ym_add(ym, 1)
    C['updated'] = NOW.isoformat(timespec='minutes')
    json.dump(C, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('BFI82U 月報：', len(R), '個月；本次請求', n)
    return R


class Pct:
    """擴張視窗百分位：只用 key ≤ k 的資料（至少 min_n 筆）。"""
    def __init__(self, obs, min_n=36):
        self.o = sorted((k, v) for k, v in obs if v is not None); self.k = [a for a, _ in self.o]; self.min_n = min_n

    def at(self, k):
        i = bisect.bisect_right(self.k, k)
        if i < self.min_n: return None, (self.o[i - 1][1] if i else None)
        vals = sorted(v for _, v in self.o[:i]); cur = self.o[i - 1][1]
        lo = bisect.bisect_left(vals, cur); hi = bisect.bisect_right(vals, cur)
        return (lo + hi) / 2 / len(vals) * 100, cur


def spearman(a, b):
    n = len(a)
    if n < 12: return None
    def rk(x):
        o = sorted(range(n), key=lambda i: x[i]); r = [0] * n; i = 0
        while i < n:
            j = i
            while j + 1 < n and x[o[j + 1]] == x[o[i]]: j += 1
            for k in range(i, j + 1): r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = rk(a), rk(b); ma, mb = mean(ra), mean(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)); va = sum((x - ma) ** 2 for x in ra) ** .5; vb = sum((y - mb) ** 2 for y in rb) ** .5
    return cov / (va * vb) if va and vb else None


def build():
    T = [r for r in J('data/taiex_hist.json')['rows'] if r[4] is not None]
    # 月底收盤、當月成交值合計
    M = {}
    for r in T:
        ym = r[0][:7]; m = M.setdefault(ym, {'close': None, 'date': None, 'val': 0.0, 'nval': 0})
        m['close'] = r[4]; m['date'] = r[0]
        if r[5] is not None: m['val'] += r[5]; m['nval'] += 1
    months = sorted(M)
    cur_ym = months[-1]
    closes = [M[k]['close'] for k in months]

    def fwd(i, h):
        return (closes[i + h] / closes[i] - 1) * 100 if i + h < len(closes) else None

    # ---- 各面向原始序列（key＝當月 YYYY-MM，代表「該月底已知」） ----
    BF = dict(bfi_month())
    # 2018 起證交所月報查不到，改用每日 BFI82U（data/bfi82u_hist.json）加總；當月交易日覆蓋 ≥ 95% 才採用
    try:
        DY = {}
        for r in J('data/bfi82u_hist.json')['rows']:
            if r[1] is not None: d = DY.setdefault(r[0][:7], [0.0, 0]); d[0] += r[1]; d[1] += 1
        for k, (tot, n) in DY.items():
            if k not in BF and k in M and n >= M[k]['nval'] * .95 and k < cur_ym: BF[k] = {'foreign': round(tot, 2), 'src': 'daily'}
    except Exception as e:
        print('每日外資加總失敗', e)
    flow = [(k, v['foreign'] / M[k]['val'] * 100) for k, v in BF.items() if k in M and M[k]['val'] > 0 and M[k]['nval'] >= 10 and v.get('foreign') is not None]
    print('資金面月資料', len(flow), '個月', min(k for k, _ in flow), '～', max(k for k, _ in flow))
    N = J('data/ndc.json')['series']
    sc = [(ym_add(m, 2), v) for m, v in N.get('景氣對策信號綜合分數', [])]
    ld = N.get('領先指標不含趨勢指數', [])
    ld3 = [(ym_add(ld[i][0], 2), ld[i][1] - ld[i - 3][1]) for i in range(3, len(ld))]
    W = J('data/twhist.json')
    pe = [(k, v[1]) for k, v in W.get('pe_med', {}).items() if v and v[1]]
    dev10 = [(months[i], (closes[i] / mean(closes[i - 9:i + 1]) - 1) * 100) for i in range(9, len(months))]
    mg = sorted((k, v[1]) for k, v in W.get('margin', {}).items() if v and v[1])
    mgy = [(mg[i][0], (mg[i][1] / mg[i - 12][1] - 1) * 100) for i in range(12, len(mg)) if mg[i - 12][1] and ym_add(mg[i - 12][0], 12) == mg[i][0]]
    rk = J('data/risk.json'); rmid = {}
    for d, s, m, l in rk['hist']:
        if m is not None: rmid[d[:7]] = m  # 每月最後一筆
    risk = sorted(rmid.items())

    P = {k: Pct(o) for k, o in {'flow': flow, 'sc': sc, 'ld3': ld3, 'pe': pe, 'dev10': dev10, 'mgy': mgy, 'risk': risk}.items()}

    def facet(k, ym):
        def g(n, inv=False):
            p, v = P[n].at(ym)
            return (None if p is None else (100 - p if inv else p)), v
        if k == '資金面': a, v = g('flow'); return a, {'外資月買賣超占成交值 %': v}
        if k == '總經面':
            a, v1 = g('sc'); b, v2 = g('ld3'); xs = [x for x in (a, b) if x is not None]
            return (mean(xs) if len(xs) == 2 else None), {'景氣燈號分數': v1, '領先指標 3 個月變化': v2}
        if k == '位階':
            a, v1 = g('pe', True); b, v2 = g('dev10', True); xs = [x for x in (a, b) if x is not None]
            return (mean(xs) if xs else None), {'本益比中位數': v1, '距 10 個月均線 %': v2}
        if k == '情緒': a, v = g('mgy', True); return a, {'融資餘額年增率 %': v}
        if k == '風險':
            p, v = P['risk'].at(ym)
            return (None if v is None else 100 - v), {'中期風險分數': v}  # risk.json 本身已是百分位分數
    F = ['資金面', '總經面', '位階', '情緒', '風險']

    rows = []
    for i, ym in enumerate(months):
        if ym < '2005-01': continue
        sc_ = {k: facet(k, ym)[0] for k in F}
        rows.append({'ym': ym, 'i': i, 's': sc_, 'f1': fwd(i, 1), 'f3': fwd(i, 3), 'f6': fwd(i, 6), 'f12': fwd(i, 12), 'f24': fwd(i, 24), 'f36': fwd(i, 36)})

    # ---- 每個面向的全期檢驗（描述用） ----
    def stats(key, getter, H=('f1', 'f3', 'f6')):
        out = {}
        for h in H:
            pr = [(getter(r), r[h]) for r in rows if getter(r) is not None and r[h] is not None]
            if len(pr) < 24: out[h] = None; continue
            ic = spearman([a for a, _ in pr], [b for _, b in pr])
            grp = []
            for lo, hi in ((0, 30), (30, 50), (50, 70), (70, 101)):
                v = [b for a, b in pr if lo <= a < hi]
                grp.append({'band': f'{lo}–{min(hi, 100)}', 'n': len(v), 'avg': round(mean(v), 2) if v else None, 'up': round(sum(1 for x in v if x > 0) / len(v) * 100) if v else None})
            out[h] = {'n': len(pr), 'ic': round(ic, 3) if ic is not None else None, 'groups': grp,
                      'base_avg': round(mean(b for _, b in pr), 2), 'base_up': round(sum(1 for _, b in pr if b > 0) / len(pr) * 100)}
        return out

    facets = {k: stats(k, lambda r, k=k: r['s'][k]) for k in F}
    # 位階另做長線檢驗（12／24／36 個月；重疊樣本，次數有限，只當長線背景）
    facets['位階_長線'] = stats('位階', lambda r: r['s']['位階'], ('f12', 'f24', 'f36'))

    # ---- 樣本外權重與綜合分數 ----
    H = 3
    IC_MIN = 0.05  # 低於此值視為雜訊（月資料、3 個月重疊樣本，|IC| < 0.05 不具統計意義）
    def weights_at(j):
        """第 j 列（月底）時，只用未來 3 個月報酬已經實現的樣本（列 ≤ j-3）。"""
        known = [r for r in rows[:max(0, j - H + 1)] if r['f3'] is not None]
        w, ic = {}, {}
        for k in F:
            pr = [(r['s'][k], r['f3']) for r in known if r['s'][k] is not None]
            c = spearman([a for a, _ in pr], [b for _, b in pr]) if len(pr) >= 60 else None
            ic[k] = (round(c, 3) if c is not None else None, len(pr)); w[k] = c if c is not None and c >= IC_MIN else 0
        s = sum(w.values())
        return ({k: (v / s if s else 0) for k, v in w.items()}, ic)

    comp = []
    for j, r in enumerate(rows):
        w, ic = weights_at(j)
        avail = {k: r['s'][k] for k in F if r['s'][k] is not None and w[k] > 0}
        ws = sum(w[k] for k in avail)
        c = round(sum(r['s'][k] * w[k] for k in avail) / ws) if ws > 0 else None
        r['A'] = c; r['w'] = w; r['ic'] = ic; r['cov'] = round(ws * 100) if sum(w.values()) else 0
        comp.append([r['ym'], c])
    A_bt = stats('A', lambda r: r['A'])

    last = rows[-1]
    cur = {k: {'score': None if last['s'][k] is None else round(last['s'][k]), 'raw': {a: (None if b is None else round(b, 2)) for a, b in facet(k, last['ym'])[1].items()},
               'weight': round(last['w'][k] * 100), 'ic_oos': last['ic'][k][0], 'ic_n': last['ic'][k][1]} for k in F}
    first_oos = next((r['ym'] for r in rows if r['A'] is not None), None)
    return {
        'generated_at': NOW.isoformat(timespec='minutes'), 'as_of': M[cur_ym]['date'], 'grade': 'C', 'kind': '計算衍生（官方原始資料）',
        'method': '五面向各自以當時以前的歷史百分位換成 0～100；權重＝各面向與未來 3 個月加權指數報酬的等級相關（只用當時已實現的樣本），低於 0.05、負相關或樣本不足給 0',
        'sources': {'資金面': '證交所 BFI82U 月報、加權指數成交金額', '總經面': '國發會景氣指標（延後 2 個月）', '位階': '證交所 BWIBBU 本益比中位數、加權指數',
                    '情緒': '證交所信用交易（融資餘額）', '風險': 'data/risk.json 中期風險分數'},
        'current': {'A': last['A'], 'coverage': last['cov'], 'facets': cur},
        'facet_tests': facets, 'A_test': A_bt, 'A_hist': comp, 'oos_start': first_oos,
        'sample': {'from': rows[0]['ym'], 'to': rows[-1]['ym'], 'months': len(rows)},
        'risk_test': rk.get('backtest', {}).get('mid'), 'risk_now': (rk.get('score', {}).get('mid') or {}).get('v'),
    }


if __name__ == '__main__':
    o = build()
    json.dump(o, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('as_of', o['as_of'], 'A', o['current']['A'], 'coverage', o['current']['coverage'], 'oos from', o['oos_start'])
    for k, v in o['current']['facets'].items(): print(k, v)
    for k, t in o['facet_tests'].items(): print(k, {h: (x['n'], x['ic']) if x else None for h, x in t.items()})
    print('A', {h: (x['n'], x['ic'], [(g['band'], g['n'], g['avg'], g['up']) for g in x['groups']]) if x else None for h, x in o['A_test'].items()})
