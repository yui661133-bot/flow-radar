"""R2 延長期貨樣本：外資臺股期貨未平倉 2020-01～2023-11（資料工程師；主控代做 2026-12-12）

背景：chips.py 用 futContractsDateDown（CSV 下載），期交所只提供近約 3 年，data/chips 2023-11 以前 tx_f 全空。
本程式改試期交所網頁查詢「三大法人－區分各期貨契約」futContractsDate（單日 HTML，queryDate），
解析「臺股期貨」外資列的未平倉多方、空方、多空淨額口數（A 級官方，同一份表的網頁版）。

自我檢查（不通過就不採用任何舊資料）：先抓 5 個 data/chips 已有 tx_f 的日期（2024 起），
網頁解析值必須與 CSV 值完全一致，才開始回補；不一致或解析失敗時把回應片段寫進 status，complete 標 false。
可續跑；R2_MINUTES 控制本輪時間。輸出 data/r2/fut_old.json：{"verified": bool, "d": {"YYYY-MM-DD": [多, 空, 淨]}, ...}
2026-12-12 結果：網頁查詢也只開放近 3 年（2023/12/12 以前回應「無法查詢」），953 日全部失敗，標 blocked；舊樣本無法由期交所免費來源回補。
缺值不補 0；交易日取自 data/taiex_hist.json（證交所），與期交所交易日相同。
"""
import glob, html, json, os, re, time, urllib.error, urllib.parse, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
P = 'data/r2/fut_old.json'
LIMIT = float(os.environ.get('R2_MINUTES', '40')) * 60
T0 = time.time()
URL = 'https://www.taifex.com.tw/cht/3/futContractsDate'
START, END = '2020-01-01', '2023-11-30'


def get(day):
    q = day.replace('-', '/')
    p = {'queryType': '1', 'goDay': '', 'doQuery': '1', 'dateaddcnt': '', 'queryDate': q, 'commodityId': 'TXF'}
    req = urllib.request.Request(URL, data=urllib.parse.urlencode(p).encode(), headers={'User-Agent': 'Mozilla/5.0 (flow-radar R2)'})
    with urllib.request.urlopen(req, timeout=60) as f: b = f.read()
    for enc in ('utf-8', 'cp950'):
        try: return b.decode(enc)
        except UnicodeDecodeError: pass
    return ''


def parse(t):
    """回傳 (多, 空, 淨) 或 None。表格每列數字：交易口數多、金額、空、金額、淨、金額，未平倉多、金額、空、金額、淨、金額。"""
    rows = []
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S | re.I):
        cells = [re.sub(r'\s+', '', html.unescape(re.sub(r'<[^>]+>', '', c))) for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', tr, re.S | re.I)]
        if cells: rows.append(cells)
    i0 = next((i for i, c in enumerate(rows) if '臺股期貨' in c), None)
    if i0 is None: return None
    for c in rows[i0:i0 + 3]:  # 臺股期貨三列：自營商、投信、外資（商品名稱用 rowspan）
        if any('外資' in x for x in c):
            nums = [int(x.replace(',', '')) for x in c if re.fullmatch(r'-?[\d,]+', x)]
            if c and re.fullmatch(r'\d+', c[0]) and len(nums) >= 13: nums = nums[1:]  # 去掉序號
            if len(nums) >= 12:
                L, S, N = nums[6], nums[8], nums[10]
                if L - S == N: return [L, S, N]
            return None
    return None


def main():
    c = json.load(open(P)) if os.path.exists(P) else {'d': {}, 'fail': {}, 'verified': False, 'check': []}
    st = []
    if not c.get('verified'):
        ref = {}
        for f in sorted(glob.glob('data/chips/202[4-6]-*.json')):
            for d, v in json.load(open(f)).items():
                if isinstance(v, dict) and v.get('tx_f') and None not in v['tx_f'][:3]: ref[d] = v['tx_f'][:3]
        ks = sorted(ref); pick = [ks[i] for i in (0, len(ks) // 4, len(ks) // 2, 3 * len(ks) // 4, -1)]
        chk = []
        for d in pick:
            try:
                t = get(d); v = parse(t)
                chk.append({'date': d, 'web': v, 'csv': ref[d], 'ok': v == ref[d]} | ({} if v else {'head': re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))[:300]}))
            except Exception as e:
                chk.append({'date': d, 'web': None, 'csv': ref[d], 'ok': False, 'err': str(e)[:120]})
            time.sleep(2)
        c['check'] = chk; c['verified'] = all(x['ok'] for x in chk)
        if not c['verified']: st.append('自我檢查未通過：網頁解析值與 CSV 不一致或無法解析，不回補')
    if c['verified']:
        tdays = [r[0] for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None and START <= r[0] <= END]
        why = c.setdefault('why', {}); busy = 0
        for d in tdays:
            if d in c['d'] or c['fail'].get(d, 0) >= 3: continue
            if time.time() - T0 > LIMIT: st.append('本輪時間到，下輪接續'); break
            try:
                t = get(d); v = parse(t); busy = 0
                if v: c['d'][d] = v
                else:
                    c['fail'][d] = c['fail'].get(d, 0) + 1
                    if len(why) < 5: why[d] = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))[:300]  # 解析失敗時留回應片段（例如「查無資料」）
            except urllib.error.HTTPError as e:
                if e.code == 429:  # 期交所限流：不算失敗，等 90 秒；連 3 次就結束本輪
                    busy += 1; st.append(f'{d}: 429 限流，暫停')
                    if busy >= 3: st.append('連續限流，本輪結束，下輪接續'); break
                    time.sleep(90); continue
                c['fail'][d] = c['fail'].get(d, 0) + 1; st.append(f'{d}: HTTP {e.code}')
            except Exception as e:
                c['fail'][d] = c['fail'].get(d, 0) + 1; st.append(f'{d}: {str(e)[:60]}')
            time.sleep(4)
        need = len(tdays); done = sum(1 for d in tdays if d in c['d'])
        c.update(days=need, days_done=done, complete=done + sum(1 for d in tdays if c['fail'].get(d, 0) >= 3 and d not in c['d']) >= need)
        # 期交所網頁查詢同樣只開放近 3 年（回應「無法查詢YYYY/MM/DD日以前資料」）：標 blocked，complete 不代表回補成功
        lim = next((re.search(r'無法查詢([\d\\/]+)日以前', w) for w in why.values() if '無法查詢' in w), None)
        c['blocked'] = bool(lim) and done == 0
        if c['blocked']: st.append('官方限制：期交所網頁查詢只開放 ' + lim.group(1).replace('\\', '') + ' 以後資料，2020-01～2023-11 無法由此回補')
    else:
        c['complete'] = False
    c.update(generated_at=NOW.isoformat(timespec='minutes'), grade='A', source='期交所 三大法人－區分各期貨契約（網頁查詢 futContractsDate，臺股期貨外資未平倉口數）',
             row=['多方未平倉口數', '空方未平倉口數', '多空淨額口數'], range=[START, END], status=st[-40:])
    os.makedirs('data/r2', exist_ok=True)
    json.dump(c, open(P, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(json.dumps({k: c.get(k) for k in ('verified', 'check', 'days', 'days_done', 'complete')}, ensure_ascii=False), st[:5])


if __name__ == '__main__':
    main()
