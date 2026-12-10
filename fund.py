"""全市場基本面快照（研究助理：企業體檢、隱含成長用）

來源（皆為官方免費 OpenAPI，A 級）：
  證交所：t187ap06_L_ci 綜合損益表（一般業）、t187ap07_L_ci 資產負債表（一般業）、
          BWIBBU_ALL 本益比／殖利率／股價淨值比、STOCK_DAY_ALL 收盤價、t187ap05_L 月營收
  櫃買：  mopsfin_t187ap06_O_ci、mopsfin_t187ap07_O_ci、tpex_mainboard_peratio_analysis、
          tpex_mainboard_daily_close_quotes、mopsfin_t187ap05_O
財報為「最近一季累計」（例：第 3 季＝1～9 月），前端換算年化時要乘 4／季別。
金融、保險、證券業的財報格式不同（_basi、_bd、_ins），此版不收錄，畫面標示「暫不支援」。
缺值一律 null，不補 0；抓不到的來源寫入 status，保留舊檔對應欄位不覆蓋為空。
"""
import json, os, re, time, ssl, urllib.request, datetime as dt

OUT = 'data/fund.json'
TPE = dt.timezone(dt.timedelta(hours=8))
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar research)'}


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60, context=ssl.create_default_context()) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:
            last = e; time.sleep(3 + 4 * i)
    raise last


def num(v):
    if v is None: return None
    s = str(v).replace(',', '').strip()
    if s in ('', '-', '--', 'N/A', 'NaN'): return None
    try: return float(s)
    except ValueError: return None


def K(keys, *must, avoid=()):
    for k in keys:
        if all(m in k for m in must) and not any(a in k for a in avoid): return k
    return None


def rows(url, status, tag):
    try:
        r = get(url)
        status.append(f'{tag}：{len(r)} 筆｜欄位 {list(r[0].keys())[:14] if r else []}')
        return r
    except Exception as e:
        status.append(f'{tag} 失敗：{e}'); return []


def main():
    now = dt.datetime.now(TPE); st = []
    T = 'https://openapi.twse.com.tw/v1'; O = 'https://www.tpex.org.tw/openapi/v1'
    D = {}

    def rec(code):
        return D.setdefault(code, {})

    # ---- 收盤、本益比 ----
    for url, mkt, tag in ((f'{T}/exchangeReport/STOCK_DAY_ALL', '上市', '證交所收盤'), (f'{O}/tpex_mainboard_daily_close_quotes', '上櫃', '櫃買收盤')):
        R = rows(url, st, tag)
        if not R: continue
        ks = list(R[0].keys()); kc = K(ks, 'Code') or K(ks, '代號'); kn = K(ks, 'Name') or K(ks, '名稱'); kp = K(ks, 'Clos') or K(ks, '收盤')
        for r in R:
            c = str(r.get(kc, '')).strip()
            if not re.fullmatch(r'\d{4}', c): continue
            x = rec(c); x['n'] = str(r.get(kn, '')).strip(); x['m'] = mkt; x['p'] = num(r.get(kp))
    for url, tag in ((f'{T}/exchangeReport/BWIBBU_ALL', '證交所本益比'), (f'{O}/tpex_mainboard_peratio_analysis', '櫃買本益比')):
        R = rows(url, st, tag)
        if not R: continue
        ks = list(R[0].keys()); kc = K(ks, 'Code') or K(ks, '代號')
        kpe = K(ks, 'PEratio') or K(ks, 'PriceEarning') or K(ks, '本益比'); kpb = K(ks, 'PBratio') or K(ks, 'PriceBook') or K(ks, '淨值比')
        kdy = K(ks, 'DividendYield') or K(ks, 'YieldRatio') or K(ks, '殖利率')
        for r in R:
            c = str(r.get(kc, '')).strip()
            if c not in D: continue
            x = D[c]; x['pe'] = num(r.get(kpe)); x['pb'] = num(r.get(kpb)); x['dy'] = num(r.get(kdy))
    # ---- 月營收（累計年增、產業別） ----
    for url, tag in ((f'{T}/opendata/t187ap05_L', '證交所月營收'), (f'{O}/mopsfin_t187ap05_O', '櫃買月營收')):
        R = rows(url, st, tag)
        if not R: continue
        ks = list(R[0].keys()); kc = K(ks, '公司代號'); ki = K(ks, '產業別'); ky = K(ks, '資料年月')
        kcy = K(ks, '前期比較'); kyy = K(ks, '去年同月增減'); kr = K(ks, '當月營收', avoid=('累計',))
        for r in R:
            c = str(r.get(kc, '')).strip()
            if c not in D: continue
            x = D[c]; x['ind'] = str(r.get(ki, '') or '').strip() or None
            ym = re.sub(r'\D', '', str(r.get(ky, '')))
            x['rym'] = f'{int(ym[:-2]) + 1911}-{ym[-2:]}' if len(ym) >= 4 else None
            x['rcy'] = num(r.get(kcy)); x['ryy'] = num(r.get(kyy)); x['rm'] = num(r.get(kr))
    # ---- 財報（一般業） ----
    def fin(url_is, url_bs, tag):
        IS = rows(url_is, st, tag + '損益表'); BS = rows(url_bs, st, tag + '資產負債表')
        if IS:
            ks = list(IS[0].keys()); kc = K(ks, '公司代號'); kyr = K(ks, '年度'); kq = K(ks, '季別')
            M = {'rev': K(ks, '營業收入'), 'cogs': K(ks, '營業成本'), 'gp': K(ks, '營業毛利', avoid=('已實現', '未實現')) or K(ks, '毛利'),
                 'opex': K(ks, '營業費用'), 'op': K(ks, '營業利益'), 'pbt': K(ks, '稅前淨利'), 'ni': K(ks, '本期淨利', avoid=('歸屬',)) or K(ks, '本期綜合損益'),
                 'nip': K(ks, '淨利', '歸屬於母公司'), 'eps': K(ks, '基本每股盈餘')}
            st.append(f'{tag}損益表欄位對應：' + '、'.join(f'{a}={b}' for a, b in M.items()))
            for r in IS:
                c = str(r.get(kc, '')).strip()
                if c not in D: continue
                f = D[c].setdefault('f', {}); f['y'] = num(r.get(kyr)); f['q'] = num(r.get(kq))
                for a, b in M.items():
                    if b: f[a] = num(r.get(b))
        if BS:
            ks = list(BS[0].keys()); kc = K(ks, '公司代號')
            M = {'ca': K(ks, '流動資產'), 'ta': K(ks, '資產總') or K(ks, '資產合計'), 'cl': K(ks, '流動負債'), 'tl': K(ks, '負債總') or K(ks, '負債合計'),
                 'eq': K(ks, '權益總') or K(ks, '權益合計'), 'cap': K(ks, '股本'), 'bvps': K(ks, '每股參考淨值')}
            st.append(f'{tag}資產負債表欄位對應：' + '、'.join(f'{a}={b}' for a, b in M.items()))
            for r in BS:
                c = str(r.get(kc, '')).strip()
                if c not in D: continue
                f = D[c].setdefault('f', {})
                for a, b in M.items():
                    if b: f[a] = num(r.get(b))
    fin(f'{T}/opendata/t187ap06_L_ci', f'{T}/opendata/t187ap07_L_ci', '上市')
    fin(f'{O}/mopsfin_t187ap06_O_ci', f'{O}/mopsfin_t187ap07_O_ci', '上櫃')

    old = {}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding='utf-8')).get('d', {})
        except Exception: old = {}
    if len(D) < 500 and old:
        st.append(f'本次只取得 {len(D)} 家，資料不完整，保留舊檔'); D = old
    out = {'generated_at': now.isoformat(timespec='minutes'), 'grade': 'A', 'unit': '金額：千元（財報、月營收）；股價：元',
           'source': '證交所 OpenAPI（t187ap06_L_ci、t187ap07_L_ci、BWIBBU_ALL、STOCK_DAY_ALL、t187ap05_L）、櫃買中心 OpenAPI（對應上櫃資料）',
           'note': '財報為最近一季累計數；金融保險證券業格式不同暫不收錄', 'status': st,
           'n': len(D), 'n_fin': sum(1 for v in D.values() if v.get('f')), 'd': D}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(st)); print('公司', len(D), '有財報', out['n_fin'])
    for c in ('2330', '2317', '6669', '3711'):
        print(c, json.dumps(D.get(c), ensure_ascii=False)[:400])


if __name__ == '__main__':
    main()
