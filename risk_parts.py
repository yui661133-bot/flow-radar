"""風險分數 12 個單一成分各自樣本外檢驗（量化研究員，docs/research/risk-parts.md）

沿用 risk.py 的分項序列、方向與擴張視窗百分位（只用當時以前資料），每 5 個交易日取樣（自 2007 起，與合成分數歷史相同），
對該分項所屬期限（短 20、中 120、長 250 交易日）的未來最大跌幅檢驗：
  - 方向在 risk.py 事先固定（不是用資料挑的）；前 60% 樣本內只用來確認方向，後 40% 樣本外檢驗。
  - 指標：等級相關（風險分數 vs 未來跌幅深度，正＝風險越高跌越深）、高風險組（≥70）與低風險組（<30）未來平均最大跌幅差距。
  - 通過門檻（docs/RESEARCH_DIRECTION.md 三之 2）：樣本外等級相關 ≥ 0.05、樣本內同方向、樣本外高低組差距為正；
    日資料成分樣本外 ≥ 200 交易日（約 40 個取樣點），月資料成分總樣本 ≥ 120 個月。
  - 切點敏感度：樣本外起點改 50%／70% 重算；任一 < 0.05 標「通過（切點敏感）」。
注意：取樣間隔 5 日、未來視窗 20～250 日互相重疊，等級相關的有效樣本數遠小於取樣點數，結果只作分級參考。
輸出 data/risk_parts.json。
"""
import json, datetime as dt
from statistics import mean
from risk import components, Pct

OUT = 'data/risk_parts.json'
HZ = {'short': 20, 'mid': 120, 'long': 250}
MONTHLY = {'國發會領先指標 3 個月變化', '上市融資餘額年增率', '上市個股本益比中位數', '國發會景氣燈號分數', '美國失業率薩姆指標'}


def rank(x):
    o = sorted(range(len(x)), key=lambda i: x[i]); r = [0.0] * len(x); i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and x[o[j + 1]] == x[o[i]]: j += 1
        for k in range(i, j + 1): r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 10: return None
    ra, rb = rank(a), rank(b); ma, mb = mean(ra), mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** .5
    return num / den if den else None


def stats(rows):
    if not rows: return {'n': 0}
    rs = [r for _, r, _ in rows]; dd = [-m for _, _, m in rows]  # 跌幅深度（正數越深）
    hi = [m for _, r, m in rows if r >= 70]; lo = [m for _, r, m in rows if r < 30]
    o = {'n': len(rows), 'from': rows[0][0], 'to': rows[-1][0], 'rho': spearman(rs, dd),
         'hi_n': len(hi), 'lo_n': len(lo),
         'hi_mdd': round(mean(hi), 1) if hi else None, 'lo_mdd': round(mean(lo), 1) if lo else None,
         'hi_p10': round(sum(1 for m in hi if m <= -10) / len(hi) * 100) if hi else None,
         'lo_p10': round(sum(1 for m in lo if m <= -10) / len(lo) * 100) if lo else None}
    o['gap'] = round(o['lo_mdd'] - o['hi_mdd'], 1) if hi and lo else None  # 正＝高風險組跌得比低風險組深
    if o['rho'] is not None: o['rho'] = round(o['rho'], 3)
    return o


def combos(td, close, C, samp, out, fwd_mdd):
    """合成分數對照：全部 12 項等權（現行） vs 只用「樣本內」等級相關 ≥ 0.05 的成分（選擇只看前 60%，不偷看樣本外）。
    另列「用樣本外結果挑的成分」僅供參考：挑選用到樣本外，結果偏樂觀，不可作為改權重依據。"""
    info = {x['name']: x for x in out}
    P = [(h, n, Pct(o, 3650 if mn >= 260 else 36500, mn), sgn) for h, n, o, sgn, *_r, mn in C]
    res = {}
    for h, n in HZ.items():
        sets = {'all': [x for x in P if x[0] == h],
                'in_sel': [x for x in P if x[0] == h and (info[x[1]]['in'].get('rho') or 0) >= 0.05],
                'oos_sel': [x for x in P if x[0] == h and info[x[1]]['pass']]}
        rows = {k: [] for k in sets}
        for i in samp:
            m = fwd_mdd(i, n)
            if m is None: continue
            for k, ps in sets.items():
                v = []
                for _, _, p, sgn in ps:
                    pr, _, _ = p.at(td[i])
                    if pr is not None: v.append(pr if sgn > 0 else 100 - pr)
                if v: rows[k].append((td[i], mean(v), m))
        split = rows['all'][int(len(rows['all']) * .6)][0]
        res[h] = {'horizon_days': n, 'split': split}
        for k, ps in sets.items():
            r = rows[k]
            res[h][k] = {'parts': [x[1] for x in ps], 'in': stats([x for x in r if x[0] < split]), 'oos': stats([x for x in r if x[0] >= split])}
    return res


def build():
    td, close, C = components()
    idx = {d: i for i, d in enumerate(td)}
    start = td.index(next(d for d in td if d >= '2007-01-01'))
    samp = list(range(start, len(td), 5))

    def fwd_mdd(i, n):
        if i + n >= len(close): return None
        peak = close[i]; m = 0
        for k in range(i + 1, i + n + 1): m = min(m, close[k] / peak - 1)
        return m * 100

    out = []
    for h, name, obs, sgn, unit, why, src, mn in C:
        p = Pct(obs, 3650 if mn >= 260 else 36500, mn); n = HZ[h]
        rows = []
        for i in samp:
            pr, cur, cd = p.at(td[i])
            if pr is None: continue
            m = fwd_mdd(i, n)
            if m is None: continue
            rows.append((td[i], pr if sgn > 0 else 100 - pr, m))
        k = int(len(rows) * .6)
        ins, oos = stats(rows[:k]), stats(rows[k:])
        sens = {}  # 切點敏感度：樣本外起點改 50%／70% 的等級相關
        for f in (.5, .7):
            q = rows[int(len(rows) * f):]; r = spearman([x[1] for x in q], [-x[2] for x in q])
            sens[f'{int(f * 100)}%'] = round(r, 3) if r is not None else None
        monthly = name in MONTHLY
        months = None
        if rows:
            a, b = rows[0][0], rows[-1][0]; months = (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) + 1
        oos_days = (idx[oos['to']] - idx[oos['from']] + 1) if oos.get('n') else 0
        reasons = []
        if oos.get('rho') is None or oos['rho'] < 0.05: reasons.append('樣本外等級相關未達 0.05')
        if ins.get('rho') is None or ins['rho'] <= 0: reasons.append('樣本內方向不符')
        if oos.get('gap') is None: reasons.append('樣本外高或低風險組無樣本')
        elif oos['gap'] <= 0: reasons.append('樣本外高風險組跌幅未較深')
        if monthly and (months or 0) < 120: reasons.append(f'總樣本 {months} 個月未達 120')
        if not monthly and oos_days < 200: reasons.append(f'樣本外 {oos_days} 交易日未達 200')
        out.append({'h': h, 'name': name, 'src': src, 'freq': '月' if monthly else '日／週', 'dir': '越高越危險' if sgn > 0 else '越低越危險',
                    'horizon_days': n, 'samples': len(rows), 'months': months, 'oos_days': oos_days,
                    'in': ins, 'oos': oos, 'split_sens': sens,
                    'fragile': (not reasons) and any(v is None or v < 0.05 for v in sens.values()),
                    'pass': not reasons, 'why_fail': reasons})
        x = out[-1]; x['status'] = '未通過' if reasons else ('通過（切點敏感）' if x['fragile'] else '通過')
    combo = combos(td, close, C, samp, out, fwd_mdd)
    return {'combo': combo, 'generated_at': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes'),
            'as_of': td[-1], 'grade': 'C', 'kind': '計算衍生（研究）',
            'method': '沿用 risk.py 分項與方向；每 5 交易日取樣，前 60% 確認方向、後 40% 樣本外；未來最大跌幅（短 20／中 120／長 250 交易日）；視窗重疊，有效樣本較少',
            'threshold': '樣本外等級相關 ≥ 0.05、樣本內同方向、樣本外高（≥70）低（<30）風險組跌幅差距為正；日資料樣本外 ≥ 200 交易日，月資料總樣本 ≥ 120 個月',
            'parts': out, 'passed': sum(1 for x in out if x['pass']), 'total': len(out)}


if __name__ == '__main__':
    o = build()
    json.dump(o, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    for x in o['parts']:
        print(x['h'], x['name'], x['samples'], x['months'], x['oos_days'], 'in', x['in'].get('rho'), 'oos', x['oos'].get('rho'),
              x['oos'].get('hi_n'), x['oos'].get('hi_mdd'), x['oos'].get('lo_n'), x['oos'].get('lo_mdd'), x['status'], x['why_fail'])
    print('通過', o['passed'], '/', o['total'])
    for h, c in o['combo'].items():
        for k in ('all', 'in_sel', 'oos_sel'):
            x = c[k]; print(h, c['split'], k, len(x['parts']), 'in', x['in'].get('rho'), 'oos', x['oos'].get('rho'), x['oos'].get('n'), 'hi', x['oos'].get('hi_n'), x['oos'].get('hi_mdd'), x['oos'].get('hi_p10'), 'lo', x['oos'].get('lo_n'), x['oos'].get('lo_mdd'), x['oos'].get('lo_p10'))
