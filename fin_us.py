"""#14 公司財報頁 第 1 步（資料工程師）：美股 SEC EDGAR companyfacts 營收與存貨（官方 A 級，免金鑰，需 User-Agent）。
先做起始名單（大型權值＋AI 供應鏈），下一步擴到 S&P 500。
輸出 data/fin/us/<TICKER>.json：{ticker,cik,name,rev:{q:[[期末,值,表單,申報日]],fy:[...]},inv:{raw,wip,fg,net:{q,fy}}} 與 data/fin/us_index.json。
- 營收依序取第一個有資料的標籤：RevenueFromContractWithCustomerExcludingAssessedTax、Revenues、SalesRevenueNet、RevenueFromContractWithCustomerIncludingAssessedTax
- 季資料只取期間約 3 個月（80～100 天）的數值；同一期末多次申報取最新申報日；第四季不自行以全年減前三季推算（避免衍生值冒充申報值）
- 存貨為時點值（期末餘額），取 10-Q／10-K 申報
缺值為 null，不補 0。"""
import json, os, time, datetime as dt, urllib.request

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
# SEC 公平存取規則：User-Agent 需為「名稱 聯絡信箱」；12/12 第 1 輪用含 bot 與網址的字串被 403，改為標準格式
UA = {'User-Agent': 'FlowRadar Research yui661133-bot@users.noreply.github.com', 'Accept-Encoding': 'identity', 'Accept': 'application/json,text/plain'}
START = ['NVDA', 'AAPL', 'MSFT', 'AMZN', 'GOOGL', 'META', 'AVGO', 'TSLA', 'AMD', 'MU', 'INTC', 'QCOM', 'TXN', 'AMAT', 'LRCX', 'KLAC',
         'ORCL', 'CSCO', 'DELL', 'SMCI', 'HPE', 'ANET', 'MRVL', 'WDC', 'STX', 'CAT', 'WMT', 'COST', 'NKE', 'JPM']
CIK0 = {'NVDA': 1045810, 'AAPL': 320193, 'MSFT': 789019, 'AMZN': 1018724, 'GOOGL': 1652044, 'META': 1326801, 'AVGO': 1730168, 'TSLA': 1318605,
        'AMD': 2488, 'MU': 723125, 'INTC': 50863, 'QCOM': 804328, 'TXN': 97476, 'AMAT': 6951, 'LRCX': 707549, 'KLAC': 319201, 'ORCL': 1341439,
        'CSCO': 858877, 'DELL': 1571996, 'SMCI': 1375365, 'HPE': 1645590, 'ANET': 1596532, 'MRVL': 1835632, 'WDC': 106040, 'STX': 1137789,
        'CAT': 18230, 'WMT': 104169, 'COST': 909832, 'NKE': 320187, 'JPM': 19617}
REV = ['RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenues', 'SalesRevenueNet', 'RevenueFromContractWithCustomerIncludingAssessedTax']
INV = {'raw': 'InventoryRawMaterials', 'wip': 'InventoryWorkInProcess', 'fg': 'InventoryFinishedGoods', 'net': 'InventoryNet'}


def jget(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r: return json.loads(r.read())
        except Exception as e:
            err = e
            if getattr(e, 'code', None) == 403: break  # SEC 封鎖時不重試（12/12 雲端 IP 被擋）
            time.sleep(2 + i * 3)
    raise err


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def flow(units):
    """期間值（營收）：季＝80～100 天、年＝350～380 天；同期末取最新申報"""
    q, fy = {}, {}
    for u in units:
        if u.get('form') not in ('10-Q', '10-K', '10-Q/A', '10-K/A', '20-F', '40-F') or 'start' not in u: continue
        n = days(u['start'], u['end'])
        tgt = q if 80 <= n <= 100 else fy if 350 <= n <= 380 else None
        if tgt is None: continue
        o = tgt.get(u['end'])
        if o is None or u['filed'] > o[3]: tgt[u['end']] = [u['end'], u['val'], u['form'], u['filed']]
    return {'q': [q[k] for k in sorted(q)], 'fy': [fy[k] for k in sorted(fy)]}


def stock(units):
    """時點值（存貨）：同期末取最新申報"""
    o = {}
    for u in units:
        if u.get('form') not in ('10-Q', '10-K', '10-Q/A', '10-K/A', '20-F', '40-F'): continue
        p = o.get(u['end'])
        if p is None or u['filed'] > p[3]: o[u['end']] = [u['end'], u['val'], u['form'], u['filed']]
    return [o[k] for k in sorted(o)]


def main():
    os.makedirs('data/fin/us', exist_ok=True)
    st, idx = [], []
    try:
        T = jget('https://www.sec.gov/files/company_tickers.json')
        cik = {v['ticker']: (int(v['cik_str']), v['title']) for v in T.values()}
    except Exception as e:
        st.append(f'company_tickers 失敗：{e}'); cik = {}
        try:  # 備援：SEC 官方 ticker.txt（代號\tCIK），名稱改由 companyfacts entityName 取得
            with urllib.request.urlopen(urllib.request.Request('https://www.sec.gov/include/ticker.txt', headers=UA), timeout=60) as r:
                for ln in r.read().decode().splitlines():
                    t, c = ln.split('\t'); cik[t.upper()] = (int(c), None)
            st.append(f'改用 ticker.txt：{len(cik)} 檔')
        except Exception as e2:
            st.append(f'ticker.txt 也失敗：{e2}')
    if not cik:
        # 第 2 備援（12/12 第 2 輪）：內建起始名單 CIK，逐家用 submissions API 的 tickers 驗證，代號不符就不採用
        for t, c in CIK0.items():
            try:
                S = jget(f'https://data.sec.gov/submissions/CIK{c:010d}.json')
                if t in [x.upper() for x in S.get('tickers', [])]: cik[t] = (c, S.get('name'))
                else: st.append(f'{t}：內建 CIK {c} 驗證不符（{S.get("tickers")}），不採用')
            except Exception as e:
                st.append(f'{t}：submissions 失敗 {str(e)[:60]}')
            time.sleep(0.3)
    for t in START:
        if t not in cik: st.append(f'{t}：找不到 CIK'); continue
        c, title = cik[t]
        try:
            J = jget(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json')
        except Exception as e:
            st.append(f'{t}：companyfacts 失敗 {str(e)[:60]}'); continue
        G = (J.get('facts') or {}).get('us-gaap') or {}
        rev, tag = {'q': [], 'fy': []}, None
        for k in REV:
            u = ((G.get(k) or {}).get('units') or {}).get('USD')
            if u:
                r = flow(u)
                if r['q'] or r['fy']:
                    # 選最新期末較新的標籤（公司改用新準則標籤時，舊標籤停在早年）
                    if tag is None or (r['fy'] or r['q'])[-1][0] > (rev['fy'] or rev['q'])[-1][0]: rev, tag = r, k
        inv = {}
        for k, tg in INV.items():
            u = ((G.get(tg) or {}).get('units') or {}).get('USD')
            inv[k] = stock(u) if u else []
        out = {'ticker': t, 'cik': c, 'name': J.get('entityName') or title, 'generated_at': NOW.isoformat(timespec='minutes'),
               'source': f'SEC EDGAR companyfacts（https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json）', 'unit': '美元',
               'rev_tag': tag, 'rev': rev, 'inv': inv, 'fields': ['期末', '數值', '表單', '申報日'],
               'note': '季營收只取申報的約 3 個月期間值；第四季多半只在 10-K 申報全年，不自行推算'}
        json.dump(out, open(f'data/fin/us/{t}.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        lq = rev['q'][-1] if rev['q'] else None
        idx.append([t, out['name'], tag, lq[0] if lq else None, len(rev['q']), len(rev['fy']), {k: len(v) for k, v in inv.items()}])
        time.sleep(0.4)  # SEC 上限每秒 10 次
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'fields': ['ticker', 'name', 'rev_tag', 'last_q', 'n_q', 'n_fy', 'n_inv'],
               'source': 'SEC EDGAR companyfacts', 'rows': idx, 'status': st}, open('data/fin/us_index.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(idx), st[:8])


if __name__ == '__main__':
    main()
