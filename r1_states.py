"""R1 風險三狀態（破底／防守／落底）回測 → data/r1_states.json（量化研究員）

資料：data/risk.json hist（週頻風險分數，只用當時以前資料）、data/taiex_hist.json（證交所加權指數日線）、
data/bfi82u_hist.json（外資每日買賣超，2017-08 起）、data/margin_hist.json（融資餘額，2019-07 起）。
條件事前設定、不做參數最佳化；不用隨機數，缺值不補。

第一版（天數為單位）：docs/research/R1.md 2026-12-12 早版。
第二版（本檔）：
  1. 以「段」為單位重算：同一狀態相隔 5 個交易日以內視為同一段，只取每段第一天進場，避免重疊天數灌水。
  2. 加入資金條件（事前設定方向，不挑門檻）：
     - 外資 20 日累計買賣超（億元）< 0＝外資在賣；> 0＝外資回補
     - 融資 60 日變化（%）> 0＝融資還在增加；≤ −10%＝融資已明顯去槓桿
     資金資料 2019-10 起才齊，樣本內外改在「資金資料可用期間」內前 60%／後 40% 切。
"""
import json, bisect, datetime, statistics as st

H = (60, 120)
GAP = 5


def load():
    t = json.load(open('data/taiex_hist.json'))
    rows = [(r[0], r[4]) for r in t['rows'] if r[4] is not None and r[0] >= '2006-01-01']
    dates = [r[0] for r in rows]; close = [r[1] for r in rows]
    risk = json.load(open('data/risk.json'))['hist']
    rd = [r[0] for r in risk]
    f = {r[0]: r[1] for r in json.load(open('data/bfi82u_hist.json'))['rows'] if r[1] is not None}
    m = {r[0]: r[2] for r in json.load(open('data/margin_hist.json'))['rows'] if r[2] is not None}
    return dates, close, risk, rd, f, m


def ma(x, i, n):
    return sum(x[i - n + 1:i + 1]) / n if i >= n - 1 else None


def build():
    dates, close, risk, rd, f, m = load()
    out = []
    for i, d in enumerate(dates):
        if d < '2007-01-02':
            continue
        k = bisect.bisect_right(rd, d) - 1
        if k < 0:
            continue
        s, mid, lg = risk[k][1], risk[k][2], risk[k][3]
        # 前 4 週短期風險最高值（含本週以前 4 筆週資料）
        prev4 = [risk[j][1] for j in range(max(0, k - 4), k) if risk[j][1] is not None]
        c = close[i]
        low120 = min(close[i - 120:i]) if i >= 120 else None
        hi250 = max(close[i - 249:i + 1]) if i >= 249 else None
        m20, ma60 = ma(close, i, 20), ma(close, i, 60)
        # 資金條件：20 個交易日都要有外資資料；融資要有 60 個交易日前的值
        fw = [f.get(dates[j]) for j in range(i - 19, i + 1)] if i >= 19 else [None]
        f20 = round(sum(fw), 1) if None not in fw else None
        mg = m.get(d); mg0 = m.get(dates[i - 60]) if i >= 60 else None
        m60 = round((mg / mg0 - 1) * 100, 2) if mg and mg0 else None
        fl = dict(breakdown=bool(low120 and mid is not None and c < low120 and mid >= 50),
                  bottom=bool(hi250 and c / hi250 - 1 <= -0.15 and prev4 and max(prev4) >= 80 and s is not None and s < 70 and m20 and c > m20),
                  defense=bool(mid is not None and ma60 and mid >= 60 and c < ma60))
        st_ = '持有'
        if low120 and mid is not None and c < low120 and mid >= 50:
            st_ = '破底'
        elif hi250 and c / hi250 - 1 <= -0.15 and prev4 and max(prev4) >= 80 and s is not None and s < 70 and m20 and c > m20:
            st_ = '落底'
        elif mid is not None and ma60 and mid >= 60 and c < ma60:
            st_ = '防守'
        fwd = {}
        for h in H:
            if i + h < len(close):
                seg = close[i + 1:i + h + 1]
                fwd[h] = (close[i + h] / c - 1, min(seg) / c - 1)
        out.append(dict(i=i, d=d, st=st_, fl=fl, close=c, ma60=round(ma60, 2) if ma60 else None, low120=low120, f20=f20, m60=m60, fwd=fwd, short=s, mid=mid))
    return out


VARIANTS = {
    '破底': [('基本', lambda r: True),
           ('＋外資20日賣超', lambda r: r['f20'] is not None and r['f20'] < 0),
           ('＋融資60日仍增加', lambda r: r['m60'] is not None and r['m60'] > 0)],
    '防守': [('基本', lambda r: True),
           ('＋外資20日賣超', lambda r: r['f20'] is not None and r['f20'] < 0),
           ('＋融資60日仍增加', lambda r: r['m60'] is not None and r['m60'] > 0)],
    '落底': [('基本', lambda r: True),
           ('＋外資20日回補', lambda r: r['f20'] is not None and r['f20'] > 0),
           ('＋融資60日減逾10%', lambda r: r['m60'] is not None and r['m60'] <= -10)],
}


def episodes(rows, pred):
    """回傳每段第一天（rows 已依日期排序；同段＝前後相隔 ≤ GAP 個交易日）"""
    eps, last = [], None
    for r in rows:
        if not pred(r):
            continue
        if last is None or r['i'] - last > GAP:
            eps.append(r)
        last = r['i']
    return eps


def summ(rs, h):
    v = [r['fwd'][h] for r in rs if h in r['fwd']]
    if not v:
        return None
    return dict(n=len(v), ret=round(st.mean(x[0] for x in v) * 100, 1),
                med=round(st.median(x[0] for x in v) * 100, 1),
                dd10=round(sum(1 for x in v if x[1] <= -0.10) / len(v) * 100),
                mdd=round(st.mean(x[1] for x in v) * 100, 1))


def evaluate(rows, split):
    res = {}
    for name, vs in VARIANTS.items():
        res[name] = []
        for vname, vp in vs:
            pred = lambda r, n=name, p=vp: r['st'] == n and p(r)
            item = {'variant': vname}
            for part, sub in (('in', [r for r in rows if r['d'] < split]), ('out', [r for r in rows if r['d'] >= split])):
                days = [r for r in sub if pred(r)]
                eps = episodes(sub, pred)
                item[part] = {'days': len(days), 'eps': len(eps),
                              **{f'd{h}': summ(days, h) for h in H}, **{f'e{h}': summ(eps, h) for h in H}}
            res[name].append(item)
    base = {}
    for part, sub in (('in', [r for r in rows if r['d'] < split]), ('out', [r for r in rows if r['d'] >= split])):
        base[part] = {f'd{h}': summ(sub, h) for h in H}
    return res, base


def _since(rows):
    """目前若為防守，回傳這一段的起始日（同段＝中斷 ≤ GAP 交易日）"""
    if not rows[-1]['fl']['defense']:
        return None
    start, last = rows[-1]['d'], rows[-1]['i']
    for r in reversed(rows):
        if r['fl']['defense']:
            if last - r['i'] > GAP:
                break
            start, last = r['d'], r['i']
    return start


def main():
    rows = build()
    # A：全期 2007 起（只有基本條件有意義）；B：資金資料可用期間
    n = len(rows); splitA = rows[int(n * 0.6)]['d']
    fund = [r for r in rows if r['f20'] is not None and r['m60'] is not None]
    splitB = fund[int(len(fund) * 0.6)]['d']
    resA, baseA = evaluate(rows, splitA)
    resB, baseB = evaluate(fund, splitB)
    last = rows[-1]
    o = {
        'generated_at': (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).isoformat(timespec='minutes'),
        'source': '本站風險分數歷史（data/risk.json）、證交所加權指數、證交所 BFI82U 外資買賣超、MI_MARGN 融資餘額',
        'method': '狀態條件事前設定；段＝同狀態相隔 ≤5 交易日合併、取首日；報酬不含息；dd10＝之後期間最大跌幅 ≥10% 的比例',
        'A': {'range': [rows[0]['d'], rows[-1]['d']], 'split': splitA, 'base': baseA, 'res': resA},
        'B': {'range': [fund[0]['d'], fund[-1]['d']], 'split': splitB, 'base': baseB, 'res': resB},
        'now': {'date': last['d'], 'state': last['st'], **last['fl'], 'close': last['close'], 'ma60': last['ma60'], 'low120': last['low120'], 'short': last['short'], 'mid': last['mid'], 'f20': last['f20'], 'm60': last['m60']},
        'def_since': _since(rows),
        'recent': [[r['d'], r['st']] for r in rows[-30:]],
    }
    json.dump(o, open('data/r1_states.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    for tag, R, B in (('A', resA, baseA), ('B', resB, baseB)):
        print('==', tag, o[tag]['range'], 'split', o[tag]['split'])
        print('  全部天數', 'in', B['in'], '\n            out', B['out'])
        for k, items in R.items():
            for it in items:
                print(' ', k, it['variant'])
                for part in ('in', 'out'):
                    p = it[part]
                    print('    ', part, 'days', p['days'], 'eps', p['eps'], '| 天 60:', p['d60'], '| 段 60:', p['e60'], '| 段 120:', p['e120'])
    print('now', o['now'])


if __name__ == '__main__':
    main()
