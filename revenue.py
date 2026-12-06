"""台灣 AI 供應鏈月營收（官方免費來源，A 級）

來源：
1. 最新月份：證交所 OpenAPI t187ap05_L（上市）、櫃買中心 OpenAPI mopsfin_t187ap05_O（上櫃）
2. 歷史回補：公開資訊觀測站 t21sc03 月營收彙總表（上市 sii／上櫃 otc，HTML）

規則：缺值為 None，不補 0；抓不到就保留上次檔案並在 status 記錄原因，不用舊資料冒充新資料。
單位：千元（官方原值）。輸出 data/revenue.json。
"""
import json, os, re, ssl, time, urllib.request
from datetime import datetime, timezone, timedelta

OUT = 'data/revenue.json'
TPE = timezone(timedelta(hours=8))
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar; +https://github.com/yui661133-bot/flow-radar)'}
BACK_MONTHS = 26  # 回補月數（含去年同月比較）

# 追蹤清單：代號 → (簡稱, 供應鏈位置)
WATCH = {
    '2330': ('台積電', '晶圓代工'), '2454': ('聯發科', 'IC 設計'), '3661': ('世芯-KY', 'IC 設計'),
    '3443': ('創意', 'IC 設計'), '5274': ('信驊', 'IC 設計'), '3529': ('力旺', 'IC 設計'),
    '2317': ('鴻海', '伺服器組裝'), '2382': ('廣達', '伺服器組裝'), '3231': ('緯創', '伺服器組裝'),
    '6669': ('緯穎', '伺服器組裝'), '2356': ('英業達', '伺服器組裝'), '2376': ('技嘉', '伺服器組裝'),
    '3017': ('奇鋐', '散熱'), '3324': ('雙鴻', '散熱'), '2308': ('台達電', '電源'), '2301': ('光寶科', '電源'),
    '2383': ('台光電', 'PCB／材料'), '2368': ('金像電', 'PCB／材料'), '3037': ('欣興', 'PCB／材料'),
    '2345': ('智邦', '網通／連接'), '3533': ('嘉澤', '網通／連接'), '2059': ('川湖', '網通／連接'),
    '3711': ('日月光投控', '封測'), '6515': ('穎崴', '封測'),
    '2412': ('中華電信', '應用端'),
}
SEG = ['晶圓代工', 'IC 設計', '伺服器組裝', '散熱', '電源', 'PCB／材料', '網通／連接', '封測', '應用端']


def get(url, enc=None, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40, context=ssl.create_default_context()) as r:
                b = r.read()
            return b.decode(enc, 'replace') if enc else b
        except Exception as e:
            last = e
            time.sleep(2 + i * 3)
    raise last


def num(v):
    if v is None: return None
    s = str(v).replace(',', '').strip()
    if s in ('', '-', '--', 'N/A', '不適用'): return None
    try: return float(s)
    except ValueError: return None


def roc_ym(s):
    s = re.sub(r'\D', '', str(s))
    if len(s) < 4: return None
    y, m = int(s[:-2]) + 1911, int(s[-2:])
    return f'{y:04d}-{m:02d}' if 1 <= m <= 12 else None


def pick_key(keys, must, avoid=()):
    for k in keys:
        if all(x in k for x in must) and not any(x in k for x in avoid):
            return k
    return None


def from_openapi(url, mkt, status):
    try:
        rows = json.loads(get(url))
    except Exception as e:
        status.append(f'{mkt} OpenAPI 失敗：{e}'); return {}
    if not rows:
        status.append(f'{mkt} OpenAPI 回傳空資料'); return {}
    ks = list(rows[0].keys())
    K = dict(code=pick_key(ks, ['公司代號']), ym=pick_key(ks, ['資料年月']),
             rev=pick_key(ks, ['當月營收'], ['累計']), prev=pick_key(ks, ['上月營收'], ['累計']),
             ly=pick_key(ks, ['去年當月營收'], ['累計']), mom=pick_key(ks, ['上月比較']),
             yoy=pick_key(ks, ['去年同月增減']), cum=pick_key(ks, ['前期比較']),
             cumrev=pick_key(ks, ['當月累計營收']), note=pick_key(ks, ['備註']))
    if not (K['code'] and K['ym'] and K['rev']):
        status.append(f'{mkt} OpenAPI 欄位無法辨識：{ks}'); return {}
    out = {}
    for r in rows:
        c = str(r.get(K['code'], '')).strip()
        if c not in WATCH: continue
        ym = roc_ym(r.get(K['ym']))
        if not ym: continue
        out[c] = dict(ym=ym, mkt=mkt, rev=num(r.get(K['rev'])), prev=num(r.get(K['prev'])) if K['prev'] else None,
                      ly=num(r.get(K['ly'])) if K['ly'] else None, mom=num(r.get(K['mom'])) if K['mom'] else None,
                      yoy=num(r.get(K['yoy'])) if K['yoy'] else None, cum=num(r.get(K['cum'])) if K['cum'] else None,
                      cumrev=num(r.get(K['cumrev'])) if K['cumrev'] else None,
                      note=(str(r.get(K['note']) or '').strip() or None) if K['note'] else None)
    status.append(f'{mkt} OpenAPI 取得 {len(out)} 家（全表 {len(rows)} 筆）')
    return out


TD = re.compile(r'<td[^>]*>(.*?)</td>', re.S | re.I)
TR = re.compile(r'<tr[^>]*>(.*?)</tr>', re.S | re.I)
TAG = re.compile(r'<[^>]+>')


def from_mops(y, m, kind):
    """kind: sii 上市 / otc 上櫃。回傳 {code: (rev, yoy, mom, cum)}；失敗丟例外。"""
    roc = y - 1911
    last = None
    # _0＝國內公司、_1＝外國企業（KY 股，例如世芯-KY）
    for host in ('https://mopsov.twse.com.tw', 'https://mops.twse.com.tw'):
        out = {}
        for suf in ('_0', '_1'):
            url = f'{host}/nas/t21/{kind}/t21sc03_{roc}_{m}{suf}.html'
            try:
                html = get(url, 'cp950', tries=2)
            except Exception as e:
                last = e; continue
            for tr in TR.findall(html):
                cells = [TAG.sub('', c).replace('&nbsp;', '').strip() for c in TD.findall(tr)]
                if len(cells) >= 10 and cells[0] in WATCH:
                    out[cells[0]] = (num(cells[2]), num(cells[6]), num(cells[5]), num(cells[9]))
        if out: return out
        last = last or RuntimeError(f'{host} 無追蹤公司資料')
    raise last or RuntimeError('MOPS 無回應')


def main():
    now = datetime.now(TPE)
    old = {}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding='utf-8'))
        except Exception: old = {}
    hist = {c: {r[0]: r for r in v} for c, v in (old.get('hist') or {}).items()}
    tried = set(old.get('mops_tried') or []) if old.get('mops_v') == 2 else set()
    status = []

    latest = {}
    latest.update(from_openapi('https://openapi.twse.com.tw/v1/opendata/t187ap05_L', '上市', status))
    latest.update(from_openapi('https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O', '上櫃', status))
    for c, r in latest.items():
        hist.setdefault(c, {})[r['ym']] = [r['ym'], r['rev'], r['yoy'], r['mom'], r['cum']]

    # 歷史回補：往前 BACK_MONTHS 個月，每月只試一次（已有資料或已試過且成功就跳過）
    y, m = now.year, now.month
    months = []
    for _ in range(BACK_MONTHS):
        m -= 1
        if m == 0: y, m = y - 1, 12
        months.append((y, m))
    fill = 0
    for (yy, mm) in months:
        ym = f'{yy:04d}-{mm:02d}'
        have = sum(1 for c in WATCH if ym in hist.get(c, {}))
        if have >= len(WATCH) or ym in tried: continue
        got = 0
        for kind in ('sii', 'otc'):
            try:
                for c, (rev, yoy, mom, cum) in from_mops(yy, mm, kind).items():
                    if ym not in hist.setdefault(c, {}):
                        hist[c][ym] = [ym, rev, yoy, mom, cum]
                    got += 1
            except Exception as e:
                status.append(f'MOPS {ym} {kind} 失敗：{str(e)[:80]}')
            time.sleep(1.5)
        if got: tried.add(ym); fill += 1
    if fill: status.append(f'MOPS 回補 {fill} 個月')

    if not latest and not hist:
        status.append('全部來源失敗，保留舊檔')
        if old:
            old['status'] = status; old['checked_at'] = now.isoformat(timespec='minutes')
            json.dump(old, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        return

    # 最新月份：以 OpenAPI 為準；OpenAPI 失敗時用歷史最後一筆，並標示來源
    rows = []
    for c, (name, seg) in WATCH.items():
        h = sorted(hist.get(c, {}).values())
        L = latest.get(c)
        if not L and h:
            ym, rev, yoy, mom, cum = h[-1]
            L = dict(ym=ym, rev=rev, yoy=yoy, mom=mom, cum=cum, mkt=None, src='MOPS 歷史表')
        rows.append(dict(code=c, name=name, seg=seg, **({k: L.get(k) for k in ('ym', 'mkt', 'rev', 'prev', 'ly', 'yoy', 'mom', 'cum', 'cumrev', 'note')} if L else {'ym': None}),
                         src=(L or {}).get('src', 'OpenAPI' if L else None)))
    yms = [r['ym'] for r in rows if r.get('ym')]
    out = dict(
        generated_at=now.isoformat(timespec='minutes'), checked_at=now.isoformat(timespec='minutes'),
        as_of=max(yms) if yms else None, grade='A', unit='千元',
        source='證交所 OpenAPI t187ap05_L、櫃買中心 OpenAPI mopsfin_t187ap05_O、公開資訊觀測站 t21sc03',
        segs=SEG, rows=rows, status=status, mops_tried=sorted(tried), mops_v=2,
        hist={c: [v[k] for k in sorted(v)][-BACK_MONTHS - 2:] for c, v in hist.items() if c in WATCH})
    os.makedirs('data', exist_ok=True)
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(status)); print('as_of', out['as_of'], 'rows', sum(1 for r in rows if r.get('rev') is not None))


if __name__ == '__main__':
    main()
