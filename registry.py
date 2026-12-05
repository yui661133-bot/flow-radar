"""資料登錄表自動產生與一致性稽核（v35）
從實際資料檔重新產生 docs/DATA_REGISTRY.csv（不再手動維護），並輸出 docs/REGISTRY_AUDIT.md：
- 每個指標：檔案、頻率、來源與原始連結、首末筆日期、筆數、類型（直接觀測／計算／估算／代理／人工）、是否過期
- 稽核：舊登錄表有、新資料沒有的指標；沒有原始連結的指標；過期指標
類型定義：
  直接觀測：官方發布的原始數值（含 FRED 修訂後數據）
  計算值：由官方數值依公開公式計算（例如本益比中位數、百分位）
  估算值：用近似方法推估（例如股數 × 收盤價）
  代理指標：以其他數列代表某概念
  人工整理：非自動擷取"""
import csv, json, os, datetime as dt

TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TPE)
STALE_DAYS = {'月（國發會）': 105, '日（FRED）': 12, '日': 7, '週': 16, '月': 75, '季': 200, '年': 450}
FREQ = {'D': '日', 'W': '週', 'M': '月', 'Q': '季', 'A': '年'}


def load(p):
    try: return json.load(open(os.path.join('data', p), encoding='utf-8'))
    except Exception: return None


def stale(last, freq):
    try:
        d = dt.date.fromisoformat(str(last)[:10] if len(str(last)) >= 10 else str(last)[:7] + '-01')
        return '是' if (NOW.date() - d).days > STALE_DAYS.get(freq, 30) else '否'
    except Exception:
        return '未知'


def rows():
    out = []
    def add(i, name, file, freq, src, url, first, last, n, kind, note=''):
        out.append({'indicator_id': i, 'name': name, 'file': file, 'frequency': freq, 'source_name': src, 'source_url': url,
                    'first_obs': first or '', 'last_obs': last or '', 'count': n or 0, 'type': kind,
                    'stale': stale(last, freq) if last else '未知', 'note': note})
    L = load('longrun.json') or {}
    for k, v in (L.get('series') or {}).items():
        o = v.get('obs') or []
        add(k, v.get('name', k), 'data/longrun.json', '季' if k == 'A191RL1Q225SBEA' else '月', 'FRED', f'https://fred.stlouisfed.org/series/{k}',
            o[0][0] if o else None, o[-1][0] if o else None, len(o), '直接觀測', '修訂後資料（非當時版本）' + ('；過期保留' if v.get('stale') else ''))
    S = load('series.json') or {}
    for k, v in (S.get('series') or {}).items():
        o = v.get('obs') or []
        add('HIST:' + k, v.get('name', k), 'data/series.json', FREQ.get(v.get('freq'), v.get('freq') or '日'), v.get('src') or 'FRED', v.get('url') or f'https://fred.stlouisfed.org/series/{k}',
            o[0][0] if o else None, o[-1][0] if o else None, len(o), '直接觀測', '修訂後資料' + ('；過期保留' if v.get('stale') else ''))
    X = load('xasset.json') or {}
    for grp in ('daily', 'liq'):
        for k, v in (X.get(grp) or {}).items():
            o = v.get('obs') or []
            add('XA:' + k, v.get('name', k), 'data/xasset.json', '日（FRED）' if grp == 'daily' else '週', 'FRED', f'https://fred.stlouisfed.org/series/{k}',
                o[0][0] if o else None, o[-1][0] if o else None, len(o), '直接觀測')
    T = load('taiex_hist.json') or {}
    if T.get('range'):
        add('TAIEX', '加權指數收盤／成交金額', 'data/taiex_hist.json', '日', '證交所 FMTQIK、MI_5MINS_HIST', 'https://www.twse.com.tw/zh/trading/historical/fmtqik.html',
            T['range'][0], T['range'][1], T.get('n'), '直接觀測', '價格指數不含息')
    B = load('bfi82u_hist.json') or {}
    add('BFI82U_HIST', '三大法人買賣金額（上市，長期）', 'data/bfi82u_hist.json', '日', '證交所 BFI82U', 'https://www.twse.com.tw/zh/trading/foreign/bfi82u.html',
        (B.get('range') or [None, None])[0], (B.get('range') or [None, None])[1], B.get('n'), '直接觀測', '2004 起回補中' if B else '尚未產生')
    F = load('flows.json') or {}
    fo = F.get('foreign') or {}
    if fo.get('dates'):
        add('T86_EST', '外資／投信產業與個股金額（估算）', 'data/flows.json', '日', '證交所 T86、櫃買中心三大法人', 'https://www.twse.com.tw/zh/trading/foreign/t86.html',
            fo['dates'][-1], fo['dates'][0], len(fo['dates']), '估算值', '股數 × 當日收盤價；期間加總需每天有資料')
    bf = (F.get('bfi82u') or {}).get('rows') or []
    if bf:
        add('BFI82U', '三大法人買賣金額（上市，近 60 日）', 'data/flows.json', '日', '證交所 BFI82U', 'https://www.twse.com.tw/zh/trading/foreign/bfi82u.html',
            bf[-1]['d'], bf[0]['d'], len(bf), '直接觀測')
    if F.get('tdcc_date'):
        add('TDCC_BIG', '千張大戶持股比（全市場）', 'data/flows.json', '週', 'TDCC 集保戶股權分散表', 'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5',
            F['tdcc_date'], F['tdcc_date'], 1, '計算值', 'Σ大戶股數 ÷ Σ集保股數')
    TI = load('tdcc/index.json') or {}
    if TI.get('weeks'):
        w = sorted(TI['weeks'])
        add('TDCC_WEEKS', '集保週存檔（個股大戶比、股東人數）', 'data/tdcc/', '週', 'TDCC 集保戶股權分散表', 'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5',
            w[0], w[-1], len(w), '直接觀測', '官方只給最新一週，自存檔週起累積')
    BR = load('breadth.json') or {}
    if BR.get('range'):
        add('BREADTH', '上市漲跌家數', 'data/breadth.json', '日', '證交所 MI_INDEX', 'https://www.twse.com.tw/zh/trading/historical/mi-index.html',
            BR['range'][0], BR['range'][1], BR.get('n'), '直接觀測')
    V = load('valuation.json') or {}
    if V.get('range'):
        add('TW_VAL', '大盤本益比／淨值比／殖利率（市值加權）', 'data/valuation.json', '日', '證交所 BWIBBU、MI_INDEX', 'https://www.twse.com.tw/zh/trading/historical/bwibbu-day.html',
            V['range'][0], V['range'][1], V.get('n'), '計算值', '自行彙總，每日累積')
    TW = load('twhist.json') or {}
    for k, name, url in (('margin', '上市融資餘額（月底）', 'https://www.twse.com.tw/zh/trading/margin/mi-margn.html'),
                         ('pe_med', '上市個股本益比中位數（月）', 'https://www.twse.com.tw/zh/trading/historical/bwibbu-day.html')):
        d = TW.get(k) or {}
        if d:
            ks = sorted(d)
            add('TWH_' + k.upper(), name, 'data/twhist.json', '月', '證交所', url, ks[0], ks[-1], len(ks), '直接觀測' if k == 'margin' else '計算值')
    N = load('ndc.json') or {}
    for k, v in list((N.get('series') or {}).items()):
        o = v if isinstance(v, list) else (v.get('obs') if isinstance(v, dict) else None) or []
        if o and isinstance(o[0], (list, tuple)):
            add('NDC:' + k, k, 'data/ndc.json', '月（國發會）', '國發會 景氣指標及燈號', 'https://data.gov.tw/dataset/6099', o[0][0], o[-1][0], len(o), '直接觀測', '晚 1 個月公布')
    M = load('market.json') or {}
    for k, v in (M.get('cot') or {}).items():
        o = v.get('obs') or []
        add('COT_' + k, f"{v.get('name', k)} 投機淨部位", 'data/market.json', '週', 'CFTC Legacy（6dca-aqww）', 'https://publicreporting.cftc.gov/',
            o[0][0] if o else None, o[-1][0] if o else None, len(o), '直接觀測', '非商業淨部位')
    NW = load('news.json') or {}
    if NW.get('items'):
        ds = sorted(str(x.get('date') or x.get('t') or '')[:10] for x in NW['items'] if (x.get('date') or x.get('t')))
        add('NEWS', '新聞（多來源 RSS／官方公告）', 'data/news.json', '日', '多來源（每則附原始連結）', 'https://news.google.com/',
            ds[0] if ds else None, (NW.get('generated_at') or '')[:10], len(NW['items']), '人工整理', '分類為關鍵字自動判斷；每則新聞連到原文')
    C = load('chips/index.json') or {}
    if C.get('latest'):
        ks = sorted(C['latest'])
        add('TAIFEX_CHIPS', '期貨法人／大額交易人留倉', 'data/chips/', '日', '期交所', 'https://www.taifex.com.tw/cht/3/futContractsDate', ks[0], ks[-1], len(ks), '直接觀測')
    return out


UNCONNECTED_CHECK = [  # (UNCONNECTED_DATA 項目關鍵字, 對應登錄表 id, 說明)
    ('市場廣度', 'BREADTH', '已每日累積並回補至 2004'),
    ('台股估值', 'TW_VAL', '已每日累積（另有 twhist 本益比中位數月資料）'),
    ('台股景氣燈號', 'NDC:', '已串接國發會 6099'),
    ('台股季節性', 'TAIEX', '加權指數已回補至 1990'),
]


def main():
    R = rows()
    old = []
    try: old = list(csv.DictReader(open('docs/DATA_REGISTRY.csv', encoding='utf-8-sig')))
    except Exception: pass
    keys = ['indicator_id', 'name', 'file', 'frequency', 'type', 'source_name', 'source_url', 'first_obs', 'last_obs', 'count', 'stale', 'note']
    with open('docs/DATA_REGISTRY.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); [w.writerow({k: r.get(k, '') for k in keys}) for r in R]
    ids = {r['indicator_id'] for r in R}
    cmp = ids | {x.split(':', 1)[1] for x in ids if ':' in x} | ({'TAIEX_OHLC'} if 'TAIEX' in ids else set()) | ({'TWSE_T86'} if 'T86_EST' in ids else set())  # 改名的項目
    gone = [o for o in old if next(iter(o.values()), None) not in cmp]
    nourl = [r for r in R if not str(r['source_url']).startswith('http')]
    st = [r for r in R if r['stale'] == '是']
    try: un = open('docs/UNCONNECTED_DATA.md', encoding='utf-8').read()
    except Exception: un = ''
    incons = [(k, i, why) for k, i, why in UNCONNECTED_CHECK if k in un and any(x.startswith(i) for x in ids) and '待' in un.split(k, 1)[1].split('\n', 1)[0]]
    L = [f'# 資料登錄表一致性稽核（{NOW:%Y-%m-%d %H:%M} 台北，registry.py 自動產生）', '',
         f'- 登錄表指標數：{len(R)}（直接觀測 {sum(r["type"] == "直接觀測" for r in R)}、計算值 {sum(r["type"] == "計算值" for r in R)}、估算值 {sum(r["type"] == "估算值" for r in R)}）',
         f'- 沒有原始連結：{len(nourl)} 項' + ('：' + '、'.join(r['indicator_id'] for r in nourl) if nourl else ''),
         f'- 過期（超過頻率容許天數）：{len(st)} 項' + ('：' + '、'.join(f"{r['indicator_id']}（{r['last_obs']}）" for r in st) if st else ''),
         f'- 舊登錄表有、目前資料檔沒有：{len(gone)} 項' + ('：' + '、'.join(o.get('indicator_id') or o.get('﻿indicator_id') or '?' for o in gone) if gone else ''),
         f'- UNCONNECTED_DATA 標示「待串接」但實際已有資料：{len(incons)} 項' + ('：' + '、'.join(f'{k}（{why}）' for k, _, why in incons) if incons else ''), '',
         '類型定義見 registry.py 開頭；FRED 皆為修訂後數據，回測時不等於當時可見的數值（未使用 ALFRED 歷史版本）。']
    open('docs/REGISTRY_AUDIT.md', 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('\n'.join(L))


if __name__ == '__main__':
    main()
