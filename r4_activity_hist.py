"""R4 第三版第 4 步：證交所「證券市場統計概要」月報（C02001，Form3）歷史回補與解析（AI 應用與自動化工程師；主控代做 2026-12-12）

來源（A 級官方）：https://www.twse.com.tw/rwd/zh/statistics/list?subType=199&response=json
→ /staticFiles/inspection/inspection/02/001/YYYYMM_C02001.zip（內含 .xls）。每份 12 月檔列上年 12 月＋當年 1～12 月，
所以抓清單最新檔＋歷年 12 月檔（2003 起，不存在就跳過），逐月合併；重疊月份以較新檔為準，不一致記錄 conflicts。
欄位：投資人累計開戶數、累計開戶人數、有交易戶數、有交易人數、本國自然人交易比重（%）。
輸出 data/r4/activity.json：{"m": {"YYYY-MM": [累計開戶數, 累計開戶人數, 有交易戶數, 有交易人數, 本國自然人比重]}}。缺值不補。
"""
import io, json, os, re, time, urllib.request, zipfile, datetime as dt
import xlrd

TZ = dt.timezone(dt.timedelta(hours=8))
B = 'https://www.twse.com.tw'
OUT = 'data/r4/activity.json'
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar R4)'}


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as f:
        return f.read()


def num(v):
    return float(v) if isinstance(v, (int, float)) and v != '' else None


def parse(xls):
    wb = xlrd.open_workbook(file_contents=xls)
    ws = next((s for s in wb.sheets() if s.name == 'Form3'), None)
    if ws is None:  # 舊檔表名可能不同：找含「有交易人數」的表
        ws = next((s for s in wb.sheets() if any('有交易人數' in str(c) for i in range(min(s.nrows, 15)) for c in s.row_values(i))), None)
    if ws is None: return {}
    hdr = [' '.join(str(ws.cell_value(i, j)) for i in range(min(ws.nrows, 13))) for j in range(ws.ncols)]
    col = lambda k: next((j for j, h in enumerate(hdr) if k in h.replace(' ', '')), None)
    cA, cP, cTA, cTP, cNat = col('累計開戶數'), col('累計開戶人數'), col('有交易戶數'), col('有交易人數'), col('本國自然人')
    out, y = {}, None
    for i in range(ws.nrows):
        lab = str(ws.cell_value(i, 0)).replace(' ', '').replace('　', '')
        m = re.match(r'^(\d{2,3})年(\d{1,2})月$', lab) or re.match(r'^(\d{1,2})月$', lab)
        if not m: continue
        if '年' in lab: y, mo = int(m.group(1)) + 1911, int(m.group(2))
        else: mo = int(m.group(1))
        if y is None or not 1 <= mo <= 12: continue
        r = ws.row_values(i)
        g = lambda c: num(r[c]) if c is not None and c < len(r) else None
        out[f'{y}-{mo:02d}'] = [g(cA), g(cP), g(cTA), g(cTP), g(cNat)]
    # 12 月檔：第一列是上年 12 月（「114年12月」），其後「115年1月」… 已由年份標記處理
    return out


def main():
    os.makedirs('data/r4', exist_ok=True)
    log, files = [], []
    try:
        lst = json.loads(get(B + '/rwd/zh/statistics/list?subType=199&response=json'))['data']; files.append(lst[0][1])
    except Exception as e:
        log.append(f'清單失敗 {e!r}'[:160])
    now = dt.datetime.now(TZ)
    files += [f'/staticFiles/inspection/inspection/02/001/{y}12_C02001.zip' for y in range(now.year - 1, 2002, -1)]
    merged, src, conflicts = {}, {}, []
    for f in files:
        name = f.rsplit('/', 1)[-1]
        try:
            body = get(B + f)
            if body[:2] != b'PK': log.append(f'{name} 非 zip'); continue
            z = zipfile.ZipFile(io.BytesIO(body))
            xn = next(n for n in z.namelist() if n.lower().endswith(('.xls', '.xlsx')))
            m = parse(z.read(xn))
        except Exception as e:
            log.append(f'{name} {e!r}'[:160]); time.sleep(1); continue
        log.append(f'{name} {len(m)} 月 {min(m) if m else "-"}～{max(m) if m else "-"}')
        for k, v in m.items():
            if k not in merged: merged[k], src[k] = v, name
            elif merged[k][3] != v[3]: conflicts.append([k, src[k], merged[k][3], name, v[3]])
        time.sleep(1.5)
    ks = sorted(merged); gaps = []
    if ks:
        a = dt.date.fromisoformat(ks[0] + '-01')
        while a.strftime('%Y-%m') < ks[-1]:
            if a.strftime('%Y-%m') not in merged: gaps.append(a.strftime('%Y-%m'))
            a = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    out = {'as_of': now.isoformat(timespec='minutes'), 'source': '證交所 證券市場統計概要（C02001 Form3）', 'grade': 'A',
           'fields': ['累計開戶數', '累計開戶人數', '有交易戶數', '有交易人數', '本國自然人交易比重%'],
           'status': 'ok' if len(ks) >= 120 and not gaps else f'{len(ks)} 個月、缺 {len(gaps)} 月',
           'months': len(ks), 'gaps': gaps, 'conflicts': conflicts[:50], 'log': log, 'm': {k: merged[k] for k in ks}}
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=0)
    print(out['status'], ks[:1], ks[-1:], len(conflicts), 'conflicts')


if __name__ == '__main__':
    main()
