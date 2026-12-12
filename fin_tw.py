"""#14 公司財報頁 第 1 步（資料工程師）：台股全市場月營收 2010-01 起。
來源：公開資訊觀測站 t21sc03 月營收彙總表（上市 sii／上櫃 otc，國內 _0＋外國企業 _1，官方 A 級）。
- 每月快取 data/fin/tw_month/YYYY-MM.json：{代號: [名稱, 營收千元, 年增率%, 產業別]}，已抓的月份不重抓；FIN_MINUTES 控制本輪時間
- 產業別：彙總表依產業分段，段落標題含「產業別：XX」，抓不到就是 null（不猜）
- 全部月份到齊後組成每家公司一檔 data/fin/tw/<代號>.json：{code,name,industry,m:[[YYYY-MM,營收千元,年增率%]]}
  與 data/fin/tw_index.json（代號、名稱、產業別、最新月、最新年增率），之後公司財報頁與同業比較用
缺值為 null，不補 0。"""
import json, os, re, time, glob, datetime as dt
from revenue import get, num, TR, TD, TAG

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
D = 'data/fin/tw_month'
LIMIT = float(os.environ.get('FIN_MINUTES', '40')) * 60
T0 = time.time()
IND = re.compile(r'產業別[：:]\s*([^<\s]+)')


def month(y, m, kind):
    roc = y - 1911
    last = None
    for host in ('https://mopsov.twse.com.tw', 'https://mops.twse.com.tw'):
        out = {}
        for suf in ('_0', '_1'):
            try: html = get(f'{host}/nas/t21/{kind}/t21sc03_{roc}_{m}{suf}.html', 'cp950', tries=2)
            except Exception as e: last = e; continue
            # 依「產業別：」切段，每段內的列屬於該產業
            pos = [(mm.start(), mm.group(1)) for mm in IND.finditer(html)] or [(0, None)]
            for i, (st, ind) in enumerate(pos):
                seg = html[st: pos[i + 1][0] if i + 1 < len(pos) else len(html)]
                for tr in TR.findall(seg):
                    c = [TAG.sub('', x).replace('&nbsp;', '').strip() for x in TD.findall(tr)]
                    if len(c) >= 10 and re.fullmatch(r'\d{4,6}[A-Z]?', c[0]):
                        out[c[0]] = [c[1], num(c[2]), num(c[6]), ind]
        if out: return out
    raise last or RuntimeError('MOPS 無資料')


def ytd(m):
    """累計營收年增率（%）：最新月所在年度 1 月起，對去年同期；任一月缺值回 null，不補"""
    if not m: return None
    d = {k: v for k, v, _ in m}
    y, mm = int(m[-1][0][:4]), int(m[-1][0][5:7])
    cur = [d.get(f'{y}-{i:02d}') for i in range(1, mm + 1)]
    pre = [d.get(f'{y - 1}-{i:02d}') for i in range(1, mm + 1)]
    if any(v is None for v in cur + pre) or sum(pre) <= 0: return None
    return round((sum(cur) / sum(pre) - 1) * 100, 2)


def build():
    files = sorted(glob.glob(f'{D}/*.json'))
    per = {}
    for f in files:
        ym = os.path.basename(f)[:7]
        for code, (name, rev, yoy, ind) in json.load(open(f, encoding='utf-8')).items():
            p = per.setdefault(code, {'code': code, 'name': name, 'industry': ind, 'm': []})
            p['name'] = name; p['industry'] = ind or p['industry']
            p['m'].append([ym, rev, yoy])
    os.makedirs('data/fin/tw', exist_ok=True)
    idx = []
    for code, p in per.items():
        p['source'] = '公開資訊觀測站 t21sc03 月營收彙總表'; p['unit'] = '千元'; p['as_of'] = p['m'][-1][0]
        json.dump(p, open(f'data/fin/tw/{code}.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        idx.append([code, p['name'], p['industry'], p['m'][-1][0], p['m'][-1][2], len(p['m']), p['m'][-1][1], ytd(p['m'])])
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'fields': ['code', 'name', 'industry', 'last_month', 'last_yoy', 'n_months', 'last_rev', 'ytd_yoy'],
               'note': 'last_rev 單位千元；ytd_yoy＝最新月所在年度 1 月起累計營收對去年同期（兩年同月份都有值才算，否則 null）',
               'source': '公開資訊觀測站 t21sc03 月營收彙總表（上市、上櫃）', 'rows': sorted(idx)},
              open('data/fin/tw_index.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    return len(idx)


def main():
    os.makedirs(D, exist_ok=True)
    st, fail = [], {}
    fp = 'data/fin/tw_status.json'
    if os.path.exists(fp): fail = json.load(open(fp)).get('fail', {})
    y, m, months = 2010, 1, []
    while (y, m) < (NOW.year, NOW.month):
        months.append((y, m)); m += 1
        if m == 13: y, m = y + 1, 1
    for (y, m) in months:
        ym = f'{y:04d}-{m:02d}'
        f = f'{D}/{ym}.json'
        # 最近 2 個月每次重抓（補公布中與更正），其餘有檔就跳過
        if os.path.exists(f) and (y, m) < months[-2]: continue
        if fail.get(ym, 0) >= 3: continue
        if time.time() - T0 > LIMIT: st.append('本輪時間到，下輪接續'); break
        got = {}
        for kind in ('sii', 'otc'):
            try: got.update(month(y, m, kind))
            except Exception as e: st.append(f'{ym} {kind}: {str(e)[:80]}')
            time.sleep(1.5)
        if got: json.dump(got, open(f, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        else: fail[ym] = fail.get(ym, 0) + 1
    done = len(glob.glob(f'{D}/*.json'))
    complete = done + sum(1 for v in fail.values() if v >= 3) >= len(months)
    n = build() if complete else None
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'months': len(months), 'months_done': done, 'complete': complete,
               'companies': n, 'fail': fail, 'status': st[-40:]}, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(months), done, complete, n, st[:5])


if __name__ == '__main__':
    main()
