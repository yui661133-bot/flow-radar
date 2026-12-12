"""短中長期市場風險指標（台股，計算衍生 C 級）

每個分項把「目前值」放回它自己的歷史裡排位（只用當時以前的資料，不偷看未來），
換成 0～100 的風險分數（越高越危險），同一期限的分項取平均。
月資料依公布時差往後挪（國發會＋2 個月、美國失業率＋1 個月），避免用到當時還沒公布的數字。

輸出 data/risk.json：最新分數、分項明細、每週歷史、回測（分數分組後未來最大跌幅）。
權重為等權，屬研究假設；回測只說明歷史關係，不保證未來。
"""
import json, glob, bisect, os, datetime as dt
from statistics import mean

OUT = 'data/risk.json'


def J(p):
    return json.load(open(p, encoding='utf-8'))


def add_months(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) + k
    y += (m - 1) // 12; m = (m - 1) % 12 + 1
    return f'{y:04d}-{m:02d}'


class Pct:
    """擴張視窗百分位：只用 d 以前、最多 window 天的資料。"""
    def __init__(self, obs, window_days=3650, min_n=250):
        self.obs = sorted((d, v) for d, v in obs if v is not None)
        self.dates = [d for d, _ in self.obs]; self.w = window_days; self.min_n = min_n

    def at(self, d):
        i = bisect.bisect_right(self.dates, d)
        if i == 0: return None, None, None
        cur_d, cur = self.obs[i - 1]
        lo = (dt.date.fromisoformat(d) - dt.timedelta(days=self.w)).isoformat()
        j = bisect.bisect_left(self.dates, lo)
        vals = sorted(v for _, v in self.obs[j:i])
        if len(vals) < self.min_n: return None, cur, cur_d
        return bisect.bisect_right(vals, cur) / len(vals) * 100, cur, cur_d


def components():
    """回傳 (交易日, 收盤, 分項清單 C)；risk_parts.py 也用這份做單一成分檢驗。"""
    T = [r for r in J('data/taiex_hist.json')['rows'] if r[4] is not None]
    td = [r[0] for r in T]; close = [r[4] for r in T]
    S = J('data/series.json')['series']; N = J('data/ndc.json')['series']; W = J('data/twhist.json')
    B = J('data/breadth.json')['days']

    # ---- 原始序列 ----
    vix = [tuple(x) for x in S['VIXCLS']['obs']]
    vol20, dev20, dev120, dd250 = [], [], [], []
    for i in range(len(T)):
        if i >= 20:
            rets = [close[k] / close[k - 1] - 1 for k in range(i - 19, i + 1)]
            m = mean(rets); vol20.append((td[i], (sum((x - m) ** 2 for x in rets) / 19) ** .5 * 252 ** .5 * 100))
            dev20.append((td[i], close[i] / mean(close[i - 19:i + 1]) * 100 - 100))
        if i >= 120: dev120.append((td[i], close[i] / mean(close[i - 119:i + 1]) * 100 - 100))
    br = []
    bd = sorted(B)
    for i in range(9, len(bd)):
        w = [B[k] for k in bd[i - 9:i + 1] if isinstance(B[k], list) and len(B[k]) >= 2 and (B[k][0] + B[k][1]) > 0]
        if len(w) >= 8: br.append((bd[i], mean(x[0] / (x[0] + x[1]) * 100 for x in w)))
    fut = []
    for f in sorted(glob.glob('data/chips/20??-??.json')):
        for d, c in J(f).items():
            if isinstance(c, dict) and c.get('tx_f'): fut.append((d, c['tx_f'][2]))
    stl = [tuple(x) for x in S['STLFSI4']['obs']]
    lead = N['領先指標不含趨勢指數']; lead3 = [(add_months(lead[i][0], 2) + '-27', lead[i][1] - lead[i - 3][1]) for i in range(3, len(lead))]
    mg = sorted((v[0], v[1]) for v in W['margin'].values()); mgy = []
    for i in range(12, len(mg)):
        if mg[i - 12][1]: mgy.append((mg[i][0], (mg[i][1] / mg[i - 12][1] - 1) * 100))
    pe = sorted((v[0], v[1]) for v in W['pe_med'].values() if v[1])
    t103 = [tuple(x) for x in S['T10Y3M']['obs']]
    curve = []  # 近 12 個月最低利差（倒掛越深越危險）
    for i in range(len(t103)):
        lo = (dt.date.fromisoformat(t103[i][0]) - dt.timedelta(days=365)).isoformat()
        j = bisect.bisect_left([x[0] for x in t103], lo) if i % 20 == 0 or i == len(t103) - 1 else None
        if j is not None: curve.append((t103[i][0], -min(v for _, v in t103[j:i + 1])))
    sc = N.get('景氣對策信號綜合分數') or []; sc2 = [(add_months(m, 2) + '-27', v) for m, v in sc]
    un = S['UNRATE']['obs']; sahm = []
    for i in range(14, len(un)):
        a3 = mean(x[1] for x in un[i - 2:i + 1]); lo12 = min(mean(x[1] for x in un[k - 2:k + 1]) for k in range(i - 11, i + 1))
        sahm.append((add_months(un[i][0][:7], 1) + '-07', a3 - lo12))

    # 分項：(期限, 名稱, 序列, 方向 +1=越高越危險 / -1=越低越危險, 單位, 說明, 來源, 最小樣本)
    C = [
        ('short', 'VIX 恐慌指數', vix, 1, '', '全球避險情緒，台股常同步受影響', 'FRED VIXCLS', 500),
        ('short', '台股 20 日波動率', vol20, 1, '%', '年化；波動放大代表短線不穩', '證交所加權指數（計算）', 500),
        ('short', '市場廣度（10 日上漲家數比）', br, -1, '%', '上漲家數占比越低，下跌越全面', '證交所 MI_INDEX', 500),
        ('short', '外資台指期淨未平倉', fut, -1, '口', '淨空單越多，外資越防守', '期交所三大法人', 500),
        ('mid', '加權指數距 120 日均線', dev120, -1, '%', '跌破半年線越深，中期趨勢越弱', '證交所加權指數（計算）', 500),
        ('mid', '聖路易金融壓力指數', stl, 1, '', '信用、利率、波動綜合壓力', 'FRED STLFSI4', 260),
        ('mid', '國發會領先指標 3 個月變化', lead3, -1, '點', '領先指標轉弱，景氣下行機率升高（已延後 2 個月避免偷看）', '國發會', 60),
        ('mid', '上市融資餘額年增率', mgy, 1, '%', '槓桿擴張越快，回檔時賣壓越大', '證交所信用交易', 60),
        ('long', '上市個股本益比中位數', pe, 1, '倍', '一般公司評價越貴，長期報酬空間越小', '證交所 BWIBBU', 60),
        ('long', '美債殖利率曲線（近 12 月最深倒掛）', curve, 1, '百分點', '倒掛常領先衰退 6～18 個月', 'FRED T10Y3M', 60),
        ('long', '國發會景氣燈號分數', sc2, 1, '分', '景氣過熱常出現在循環後段（已延後 2 個月）', '國發會', 60),
        ('long', '美國失業率薩姆指標', sahm, 1, '百分點', '3 個月均值較 12 個月低點上升 0.5 以上常代表衰退開始', 'FRED UNRATE（計算）', 60),
    ]
    return td, close, C


def build():
    td, close, C = components()
    P = [(h, n, Pct(o, 3650 if m >= 260 else 36500, m), s, u, why, src) for h, n, o, s, u, why, src, m in C]

    def score(d):
        out = {'short': [], 'mid': [], 'long': []}; det = []
        for h, n, p, s, u, why, src in P:
            pr, cur, cd = p.at(d)
            if pr is None:
                det.append({'h': h, 'name': n, 'value': cur, 'date': cd, 'risk': None, 'unit': u, 'why': why, 'src': src}); continue
            r = pr if s > 0 else 100 - pr
            out[h].append(r)
            det.append({'h': h, 'name': n, 'value': round(cur, 2), 'date': cd, 'pct': round(pr), 'risk': round(r), 'unit': u, 'why': why, 'src': src})
        return {k: (round(mean(v)) if v else None, len(v)) for k, v in out.items()}, det

    # 歷史（每 5 個交易日）＋回測
    hist = []; start = td.index(next(d for d in td if d >= '2007-01-01'))
    for i in range(start, len(td), 5):
        s, _ = score(td[i]); hist.append([td[i], s['short'][0], s['mid'][0], s['long'][0]])
    cur, det = score(td[-1])
    if hist[-1][0] != td[-1]: hist.append([td[-1], cur['short'][0], cur['mid'][0], cur['long'][0]])

    def fwd_mdd(i, n):
        if i + n >= len(close): return None
        peak = close[i]; m = 0
        for k in range(i + 1, i + n + 1): m = min(m, close[k] / peak - 1)
        return m * 100
    idx = {d: i for i, d in enumerate(td)}
    bt = {}
    for col, h, n in ((1, 'short', 20), (2, 'mid', 120), (3, 'long', 250)):
        rows = [(r[col], fwd_mdd(idx[r[0]], n)) for r in hist if r[col] is not None and fwd_mdd(idx[r[0]], n) is not None]
        grp = []
        for lo, hi in ((0, 30), (30, 50), (50, 70), (70, 101)):
            v = [m for s, m in rows if lo <= s < hi]
            grp.append({'band': f'{lo}–{min(hi, 100)}', 'n': len(v), 'avg_mdd': round(mean(v), 1) if v else None,
                        'p_drop10': round(sum(1 for m in v if m <= -10) / len(v) * 100) if v else None})
        bt[h] = {'horizon_days': n, 'groups': grp, 'samples': len(rows)}

    return {'generated_at': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes'),
            'as_of': td[-1], 'grade': 'C', 'kind': '計算衍生',
            'method': '各分項以自身歷史百分位換成 0～100 風險分數（只用當時以前資料），同期限等權平均；月資料依公布時差延後',
            'score': {k: {'v': v[0], 'n': v[1]} for k, v in cur.items()}, 'parts': det, 'hist': hist, 'backtest': bt,
            'horizons': {'short': '1～4 週', 'mid': '1～6 個月', 'long': '6～24 個月'}}


if __name__ == '__main__':
    o = build()
    json.dump(o, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(o['as_of'], o['score'])
    for h, b in o['backtest'].items(): print(h, b['horizon_days'], [(g['band'], g['n'], g['avg_mdd'], g['p_drop10']) for g in b['groups']])
