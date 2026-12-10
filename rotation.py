"""資金星盤：族群法人資金輪動（由資金羅盤 v138 lib/market.ts 公式整合而來）

讀 data/flows.json（flows.py 產出的產業別法人金額）與 data/t86/（逐日個股法人快取），
輸出 data/rotation.json。不另抓 T86，避免與 flows.py 重複擷取。

公式（計算衍生，金額單位：億元）：
  個股當日金額 F ＝ 淨買股數 × 當日收盤價（flows.py 已算好）
  X ＝ 近 5 日合計；Y ＝ 近 5 日平均 − 近 20 日平均；面積 ＝ 近 20 日 |族群每日金額| 合計
  象限：X>0,Y>0 漲潮｜X>0,Y≤0 輪動｜X≤0,Y>0 觀望｜X≤0,Y≤0 退潮｜X 或 Y 為 0 邊界｜缺值 資料不足
缺值一律 null，不補 0。
"""
import json, os, glob, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
FLOWS = 'data/flows.json'
T86 = 'data/t86'
IMAP = 'data/industry_map.json'
OUT = 'data/rotation.json'
ACTORS = {'all': '三大法人合計', 'f': '外資', 't': '投信', 'd': '自營商'}
FORMULA = 'F＝淨買股數×當日收盤價；X＝近5日合計；Y＝近5日平均−近20日平均；面積＝近20日|族群每日金額|合計（億元）'


def r2(x):
    return None if x is None else round(x, 2)


def quadrant(x, y):
    if x is None or y is None: return '資料不足'
    if x == 0 or y == 0: return '邊界'
    return ('漲潮' if y > 0 else '輪動') if x > 0 else ('觀望' if y > 0 else '退潮')


def add(*xs):
    """全部有值才相加；任一缺值回傳 None（不把缺值當 0）"""
    return None if any(x is None for x in xs) else sum(xs)


def actor_xy(g, a):
    """由 flows.json 產業列取得某法人別的 X、Y。a='all' 時三法人皆需有值。"""
    keys = ('f', 't', 'd') if a == 'all' else (a,)
    x = add(*[g.get(f'{k}5') for k in keys])
    s20 = add(*[g.get(f'{k}20') for k in keys])
    y = None if x is None or s20 is None else x / 5 - s20 / 20
    return r2(x), r2(y)


def daily_total(g):
    """族群每日三法人合計（新到舊）；任一法人缺值該日為 None"""
    return [None if None in (a, b, c) else round(a + b + c, 2)
            for a, b, c in zip(g.get('daily') or [], g.get('tdaily') or [], g.get('ddaily') or [])]


def streak(series):
    """series 新到舊；回傳最新起同號連續天數（正＝連買，負＝連賣），遇缺值或 0 停止"""
    if not series or series[0] in (None, 0): return 0
    sign, n = (1 if series[0] > 0 else -1), 0
    for v in series:
        if v is None or v == 0 or (v > 0) != (sign > 0): break
        n += 1
    return n * sign


def concentration(members_f5):
    """members_f5：{代號: 近5日三法人合計(億)}。回傳 (最大單一成分占比%, 淨買為正比例%, 代號, 檔數)"""
    vals = {c: v for c, v in members_f5.items() if v is not None}
    tot = sum(abs(v) for v in vals.values())
    if not vals or tot == 0: return None, None, None, len(vals)
    top = max(vals, key=lambda c: abs(vals[c]))
    return (round(abs(vals[top]) / tot * 100, 1), round(sum(1 for v in vals.values() if v > 0) / len(vals) * 100, 1),
            top, len(vals))


def stock_f5(dates, imap):
    """由 t86 快取算個股近 5 日三法人金額（億）；5 日內任一天缺就不列入。回傳 {產業: {代號: 金額}}"""
    out = {}
    days = []
    for d in dates[:5]:
        try: days.append(json.load(open(f'{T86}/{d}.json', encoding='utf-8')))
        except Exception: return None
    codes = set()
    for c in days:
        for m in ('twse', 'tpex'): codes |= set((c.get(m) or {}).keys())
    for code in codes:
        if len(code) != 4 or code.startswith('0'): continue
        ind = imap.get(code)
        if not ind: continue
        tot = 0.0
        for c in days:
            row = (c.get('twse') or {}).get(code) or (c.get('tpex') or {}).get(code)
            if not row or None in row[1:5]: tot = None; break
            tot += (row[1] + row[2] + row[3]) * row[4] / 1e8
        if tot is not None: out.setdefault(ind, {})[code] = round(tot, 2)
    return out


def industry_map(status):
    """官方產業別：讀 flows.py 維護的快取 data/industry_map.json（不另行抓取，避免重複）"""
    m = {}
    try:
        c = json.load(open(IMAP, encoding='utf-8'))
        for mkt in ('twse', 'tpex'):
            part = (c.get(mkt) or {})
            if part.get('map'):
                m.update(part['map']); status.append(f'{mkt} 產業別快取 {part.get("generated_at")}，{len(part["map"])} 檔')
            else: status.append(f'{mkt} 產業別快取不存在')
    except Exception:
        status.append('產業別快取不存在：集中度與廣度留空（下次 flows.py 成功執行後產生）')
    return m


def flows_warnings(flows, status):
    """把 flows.py 的產業對照失敗訊息帶進來；無快取時「其他」族群不可信"""
    bad = [l for l in (flows or {}).get('log') or [] if '產業對照失敗' in l]
    status.extend(bad)
    return any('無快取' in l or '改用快取' not in l for l in bad)


def build(flows, imap, now, status):
    ff = (flows or {}).get('foreign') or {}
    inds, dates = ff.get('industries') or [], ff.get('dates') or []
    if not inds or len(dates) < 20:
        status.append(f'flows.json 產業資料不足（{len(dates)} 個交易日，需 20）')
        return None
    per = stock_f5(dates, imap) if imap else None
    if imap and per is None: status.append('t86 快取缺近 5 日檔案：集中度與廣度留空')
    other_bad = flows_warnings(flows, status)
    sectors = []
    for g in inds:
        if g.get('ind') == 'ETF': continue
        if g.get('ind') == '其他' and other_bad:
            status.append(f'「其他」族群含因產業對照失敗而歸類的個股（{g.get("n")} 檔，其中上櫃 {g.get("n_otc")}），本日不列入；其他族群本日也缺這些上櫃成分')
            continue
        dt_all = daily_total(g)[:20]
        area = None if len(dt_all) < 20 or None in dt_all else round(sum(abs(v) for v in dt_all), 2)
        row = {'ind': g['ind'], 'n': g.get('n'), 'n_otc': g.get('n_otc'), 'n_ok5': (g.get('n_ok') or {}).get('f5'),
               'n_ok20': (g.get('n_ok') or {}).get('f20'), 'area': area, 'streak': streak(dt_all),
               'today': dt_all[0] if dt_all else None}
        for a in ACTORS:
            x, y = actor_xy(g, a)
            row[a] = {'x': x, 'y': y, 'q': quadrant(x, y)}
        top_pct, breadth, top_code, n5 = concentration((per or {}).get(g['ind'], {})) if per else (None, None, None, None)
        row.update(top1_pct=top_pct, breadth_pct=breadth, top1=top_code, n_conc=n5,
                   driven_by=None if top_pct is None else ('少數大型股' if top_pct >= 50 else '多數成分股'))
        sectors.append(row)
    sectors.sort(key=lambda r: -(r['area'] or 0))
    count = {}
    for r in sectors: count[r['all']['q']] = count.get(r['all']['q'], 0) + 1
    return {
        'generated_at': now.isoformat(timespec='minutes'),
        'as_of': dates[0],
        'grade': 'C',
        'derived': True,
        'formula': FORMULA,
        'scope': ff.get('scope'),
        'actors': ACTORS,
        'window': {'from': dates[19], 'to': dates[0], 'days': 20},
        'quadrant_count': count,
        'sectors': sectors,
        'source': '由 data/flows.json（TWSE T86、MI_INDEX、t187ap03_L；TPEx 三大法人、上櫃收盤行情、mopsfin_t187ap03_O）計算衍生；公式來自資金羅盤 v138 lib/market.ts',
        'limits': ['金額為估算（股數×收盤價），非實際成交金額',
                   'X、Y 只計 5／20 日內每天都有資料的成分股（n_ok5、n_ok20）；面積以每日有資料的成分股計算，僅表示資金活躍度',
                   '族群採官方產業別；羅盤的主題族群（軍工、航太等）成分為代理，未併入',
                   '集中度：近 5 日最大單一成分 |金額| 占全族群比例，≥50% 標「少數大型股」'],
        'status': status,
    }


def main():
    now = dt.datetime.now(TZ)
    status = []
    try: flows = json.load(open(FLOWS, encoding='utf-8'))
    except Exception as e:
        flows = None; status.append(f'讀取 flows.json 失敗：{e}')
    imap = industry_map(status)
    out = build(flows, imap, now, status)
    if out is None:
        try:
            old = json.load(open(OUT, encoding='utf-8'))
            old['status'] = status + ['本次未更新，保留上一版']
            out = old
        except Exception:
            out = {'generated_at': now.isoformat(timespec='minutes'), 'as_of': None, 'sectors': [], 'status': status}
    tmp = OUT + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print('rotation', out.get('as_of'), len(out.get('sectors') or []), 'sectors;', status)


if __name__ == '__main__':
    main()
