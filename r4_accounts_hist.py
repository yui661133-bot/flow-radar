"""R4 第三版第 3 步：證交所「投資人開戶人數變動統計表」（C02012，月報）歷史回補與解析（AI 應用與自動化工程師；主控代做 2026-12-12）

來源（A 級官方）：https://www.twse.com.tw/rwd/zh/statistics/list?subType=265&response=json
→ /staticFiles/inspection/inspection/02/012/YYYYMM_C02012.xlsx。每個檔案只列近 4～5 年，
所以抓清單上最新檔＋歷年 12 月檔（2003 起，不存在就跳過），逐月合併；同一月份以較新檔為準，
較舊檔與較新檔重疊月份的新開戶數不一致時記錄在 conflicts（不靜默覆蓋）。
輸出 data/r4/accounts.json：{"m": {"YYYY-MM": [新開戶, 註銷, 期末累計]}}。缺月不補。
註：110 年以前註銷人數於隔年 1 月一次扣除、111/8～9 與 115/11 有批次銷戶，期末累計有跳動；檢驗只用新開戶人數。
"""
import glob, io, json, os, re, time, urllib.request, datetime as dt
import openpyxl

TZ = dt.timezone(dt.timedelta(hours=8))
B = 'https://www.twse.com.tw'
RAW = 'data/r4/raw'
OUT = 'data/r4/accounts.json'
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar R4)'}


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as f:
        return f.read()


def parse(body):
    ws = openpyxl.load_workbook(io.BytesIO(body), data_only=True, read_only=True).active
    out, y = {}, None
    for r in ws.iter_rows(max_col=5, values_only=True):
        lab = str(r[0] or '').replace(' ', '').replace('　', '')
        nums = r[1:5]
        if not lab or not all(isinstance(v, (int, float)) for v in nums): continue
        my = re.match(r'^(\d{2,3})年(?:(\d{1,2})月)?$', lab) or re.match(r'^(\d{1,2})月$', lab)
        if not my: continue
        if '年' in lab:
            y = int(my.group(1)) + 1911
            if not my.group(2): continue  # 年度合計列
            mo = int(my.group(2))
        else:
            mo = int(my.group(1))
        if y is None or not 1 <= mo <= 12: continue
        out[f'{y}-{mo:02d}'] = [int(nums[0]), int(nums[1]), int(nums[3])]
    return out


def main():
    os.makedirs(RAW, exist_ok=True)
    log, files = [], []
    try:
        lst = json.loads(get(B + '/rwd/zh/statistics/list?subType=265&response=json'))['data']
        files.append(lst[0][1])
    except Exception as e:
        log.append(f'清單失敗 {e!r}'[:200])
    now = dt.datetime.now(TZ)
    for y in range(now.year - 1, 2021, -1):  # 2021 以前無此檔（12/12 確認）
        files.append(f'/staticFiles/inspection/inspection/02/012/{y}12_C02012.xlsx')
    merged, src, conflicts = {}, {}, []
    for f in files:  # 新到舊
        name = f.rsplit('/', 1)[-1]
        try:
            body = get(B + f)
            if body[:2] != b'PK': log.append(f'{name} 非 xlsx'); continue
            open(os.path.join(RAW, name), 'wb').write(body)
            m = parse(body)
        except Exception as e:
            log.append(f'{name} {e!r}'[:160]); time.sleep(1); continue
        log.append(f'{name} {len(m)} 月 {min(m) if m else "-"}～{max(m) if m else "-"}')
        for k, v in m.items():
            if k not in merged: merged[k], src[k] = v, name
            elif merged[k][0] != v[0]: conflicts.append([k, src[k], merged[k][0], name, v[0]])
        time.sleep(1.5)
    # 第 4 步探測：C02012 只從 2022 起；2021 以前改看「證券市場統計概要」月報（02/001，含累計開戶數、有交易戶數），先下載原檔確認格式與起始年
    p199 = []
    try:
        l199 = json.loads(get(B + '/rwd/zh/statistics/list?subType=199&response=json'))['data']
        p199.append(l199[0][1]); log.append(f'199 清單 {len(l199)} 筆 {l199[-1][0]}～{l199[0][0]}')
    except Exception as e:
        log.append(f'199 清單失敗 {e!r}'[:160])
    for y in (2021, 2016, 2011, 2006, 2001):
        for ext in ('xlsx', 'xls'):
            p199.append(f'/staticFiles/inspection/inspection/02/001/{y}12_C02001.{ext}')
    for f in p199:
        name = f.rsplit('/', 1)[-1]
        try:
            body = get(B + f)
            if body[:2] in (b'PK', b'\xd0\xcf'): open(os.path.join(RAW, name), 'wb').write(body); log.append(f'199 {name} {len(body)} bytes')
            else: log.append(f'199 {name} 非試算表')
        except Exception as e:
            log.append(f'199 {name} {e!r}'[:120])
        time.sleep(1)
    ks = sorted(merged)
    gaps = []
    if ks:
        a = dt.date.fromisoformat(ks[0] + '-01')
        while a.strftime('%Y-%m') < ks[-1]:
            if a.strftime('%Y-%m') not in merged: gaps.append(a.strftime('%Y-%m'))
            a = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    out = {'as_of': now.isoformat(timespec='minutes'), 'source': '證交所 投資人開戶人數變動統計表（C02012）',
           'grade': 'A', 'fields': ['新開戶人數', '註銷人數', '期末累計開戶人數'],
           'status': 'ok' if len(ks) >= 120 and not gaps else f'{len(ks)} 個月、缺 {len(gaps)} 月',
           'months': len(ks), 'gaps': gaps, 'conflicts': conflicts[:50], 'log': log, 'm': {k: merged[k] for k in ks}}
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=0)
    print(out['status'], ks[:1], ks[-1:], len(conflicts), 'conflicts')


if __name__ == '__main__':
    main()
