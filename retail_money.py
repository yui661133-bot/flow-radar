"""散戶資金流向（台灣官方月／季資料，自動擷取）→ data/retail_money.json

來源（全部為政府開放資料，A 級）：
  中央銀行  證券劃撥上網資料.csv  證券劃撥存款月底餘額、月增減；股票市場融資月底餘額
  中央銀行  EF15M01.csv          貨幣總計數（日平均）M1B、M2 年增率
  中央銀行  EF03M01.csv          全體貨幣機構存款月底：企業及個人活期性、定期及定期儲蓄、外匯存款
  金管會銀行局 banking66.csv     信用卡：簽帳金額、循環信用餘額、預借現金（全體發卡機構加總）
  金管會銀行局 banking65.csv     消費者貸款：其他個人消費貸款（信貸）戶數與餘額、購置住宅貸款戶數與餘額
  聯徵中心   Credit_Age.CSV      個人信用貸款總人數、總金額、平均利率（各年齡層加總，季資料）
缺值不補 0；某一來源失敗時沿用舊檔該項並標示 stale。
"""
import csv, io, json, re, urllib.parse, urllib.request, datetime as dt
from fetch import UA


def get(url, timeout=60):
    u = urllib.parse.urlsplit(url)
    url = urllib.parse.urlunsplit((u.scheme, u.netloc, urllib.parse.quote(u.path), u.query, ''))
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        b = r.read()
    for enc in ('utf-8-sig', 'cp950'):
        try: return b.decode(enc)
        except UnicodeDecodeError: pass
    return b.decode('utf-8', 'replace')

OUT = 'data/retail_money.json'
NOW = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
KEEP = 100000  # 抓取時保留官方檔完整歷史（R4 檢驗用）
SITE_KEEP = 60  # 網站用 data/retail_money.json 只放最近 60 期；完整歷史另存 data/retail_money_hist.json
HIST = 'data/retail_money_hist.json'


def rows(url):
    t = get(url, timeout=60)
    if isinstance(t, bytes):
        t = t.decode('utf-8-sig', 'replace')
    t = t.lstrip('﻿')
    return list(csv.reader(io.StringIO(t)))


def num(x):
    if x is None: return None
    x = str(x).replace(',', '').replace('，', '').strip()
    if x in ('', '-', '—', '...', 'NA', 'N/A'): return None
    try: return float(x)
    except ValueError: return None


def ym_any(s):
    """1991M01、80/01、2026-10、115/10 → YYYY-MM"""
    s = str(s).strip()
    m = re.match(r'^(\d{4})M(\d{1,2})$', s) or re.match(r'^(\d{4})[-/](\d{1,2})$', s)
    if m: return f'{int(m[1])}-{int(m[2]):02d}'
    m = re.match(r'^(\d{2,3})[/年](\d{1,2})', s)
    if m: return f'{int(m[1]) + 1911}-{int(m[2]):02d}'
    return None


def col(head, *keys):
    for i, h in enumerate(head):
        h2 = re.sub(r'\s', '', h)
        if all(k in h2 for k in keys): return i
    return None


def series(R, ci, period_col=0):
    out = []
    for r in R:
        if len(r) <= ci: continue
        p = ym_any(r[period_col]); v = num(r[ci])
        if p and v is not None: out.append([p, v])
    out.sort(); return out[-KEEP:]


def segs(tok, n):
    """央行劃撥 CSV 的千分位逗號沒有加引號（41,963 會被拆成 41 與 963），列舉所有把 tok 切成 n 個數字的方法"""
    out = []
    def rec(i, acc):
        if len(out) > 400: return
        if len(acc) == n:
            if i == len(tok): out.append(acc)
            return
        if i >= len(tok) or not re.fullmatch(r'-?\d+(\.\d+)?', tok[i]): return
        cur = tok[i]; rec(i + 1, acc + [float(cur)])
        j = i + 1
        if '.' in cur or not re.fullmatch(r'-?\d{1,3}', cur): return
        while j < len(tok) and re.fullmatch(r'\d{3}(\.\d+)?', tok[j]):
            cur += tok[j]; j += 1; rec(j, acc + [float(cur)])
            if '.' in cur: break
    rec(0, []); return out


def cbc_settle(S, log):
    R = rows('https://www.cbc.gov.tw/public/data/OpenData/經研處/證券劃撥上網資料.csv')
    head = [h for h in R[0] if h.strip()]; n = len(head) - 1
    log.append(f'劃撥 欄位 {len(head)}；{len(R)} 列；樣本 {R[-1]}')
    C = []
    for r in R[1:]:
        p = ym_any(r[0]) if r else None
        tok = [t.strip() for t in r[1:] if t.strip()]
        if p and tok: C.append((p, {(c[0], c[1]) for c in segs(tok, n)}))
    obs, bad = [], 0
    for i, (p, cs) in enumerate(C):
        if i == 0: continue
        ok = {(b, d) for b, d in cs if any(abs(b - b0 - d) < 1.5 for b0, _ in C[i - 1][1])}
        if len(ok) == 1: b, d = ok.pop(); obs.append([p, b, d])
        else: bad += 1  # 無法唯一判讀：寧缺勿錯
    log.append(f'劃撥 判讀 {len(obs)} 期，無法唯一判讀 {bad} 期')
    S['settle'] = {'name': '證券劃撥存款餘額', 'unit': '億元', 'freq': 'M', 'src': '中央銀行 證券劃撥存款', 'obs': [[p, v] for p, v, _ in obs][-KEEP:],
                   'chg': [[p, d] for p, _, d in obs][-KEEP:]}


def cbc_money(S, log):
    R = rows('https://www.cbc.gov.tw/public/data/OpenData/經研處/EF15M01.csv')
    head = R[0]; log.append(f'貨幣總計數 {len(R)} 列；樣本 {R[-1][:3]}')
    b = [i for i, h in enumerate(head) if 'Ｍ１Ｂ' in h or 'M1B' in h.upper()]
    m2 = [i for i, h in enumerate(head) if 'Ｍ２' in h or re.search(r'M2(?!.*M1)', h.upper())]
    gb = [i for i in b if '年增' in head[i]]; g2 = [i for i in m2 if '年增' in head[i]]
    if gb and g2:
        S['m1b_yoy'] = {'name': 'M1B 年增率（日平均）', 'unit': '%', 'freq': 'M', 'src': '中央銀行 貨幣總計數', 'obs': series(R[1:], gb[0])}
        S['m2_yoy'] = {'name': 'M2 年增率（日平均）', 'unit': '%', 'freq': 'M', 'src': '中央銀行 貨幣總計數', 'obs': series(R[1:], g2[0])}
    else:
        log.append(f'貨幣總計數 找不到年增率欄：{head}')


def cbc_dep(S, log):
    R = rows('https://www.cbc.gov.tw/public/data/OpenData/經研處/EF03M01.csv')
    head = R[0]; log.append(f'存款 {len(R)} 列；樣本 {R[-1][:3]}')
    for k, keys, nm in [('dep_demand', ('活期性存款', '餘額'), '企業及個人活期性存款'), ('dep_time', ('定期', '餘額'), '企業及個人定期及定期儲蓄存款'), ('dep_fx', ('外匯存款', '餘額'), '外匯存款')]:
        i = col(head, *keys)
        if i is None: log.append(f'存款 找不到欄 {keys}：{head}'); continue
        S[k] = {'name': nm, 'unit': '億元', 'freq': 'M', 'src': '中央銀行 全體貨幣機構存款（月底）', 'obs': series(R[1:], i)}


def fsc_sum(url, fields, log, tag):
    R = rows(url); head = [h.strip() for h in R[0]]; log.append(f'{tag} {len(R)} 列；欄 {head[:6]}')
    iy, im = col(head, '年'), col(head, '月')
    idx = {k: col(head, *ks) for k, ks in fields.items()}
    iname = col(head, '機構名稱') or col(head, '銀行別')
    agg = {}
    for r in R[1:]:
        if len(r) < len(head): continue
        if any(re.search(r'合計|總計|小計|全體', c) for c in r[:4]): continue  # 避免重複加總
        y, m = num(r[iy]), num(r[im])
        if not y or not m: continue
        p = f'{int(y) + 1911 if y < 1911 else int(y)}-{int(m):02d}'
        a = agg.setdefault(p, {'_n': 0}); a['_n'] += 1
        for k, i in idx.items():
            v = num(r[i]) if i is not None else None
            if v is not None: a[k] = a.get(k, 0) + v
    A = sorted(agg.items())[-KEEP:]
    log.append(f'{tag} 各月機構數（近 6 期）：' + '、'.join(f"{p}:{a['_n']}" for p, a in A[-6:]))
    return A


def fsc_card(S, log):
    A = fsc_sum('https://www.banking.gov.tw/webdowndoc?file=/stat/opendata/banking66.csv',
                {'spend': ('簽帳金額',), 'revolve': ('循環信用餘額',), 'cash': ('預借現金金額',)}, log, '信用卡')
    for k, nm in [('spend', '信用卡簽帳金額（全體發卡機構）'), ('revolve', '信用卡循環信用餘額'), ('cash', '信用卡預借現金')]:
        S['card_' + k] = {'name': nm, 'unit': '億元', 'freq': 'M', 'src': '金管會銀行局 信用卡重要業務與財務資訊', 'obs': [[p, round(a[k] / 100, 1)] for p, a in A if k in a]}


def fsc_loan(S, log):
    A = fsc_sum('https://www.banking.gov.tw/webdowndoc?file=/stat/opendata/banking65.csv',
                {'pl_n': ('其他個人消費貸款戶數',), 'pl_v': ('其他個人消費貸款餘額',), 'hl_n': ('購置住宅貸款戶數',), 'hl_v': ('購置住宅貸款餘額',)}, log, '消費者貸款')
    S['loan_pl_n'] = {'name': '其他個人消費貸款（信貸等）戶數', 'unit': '戶', 'freq': 'M', 'src': '金管會銀行局 消費者貸款業務項目', 'obs': [[p, a['pl_n']] for p, a in A if 'pl_n' in a]}
    S['loan_pl_v'] = {'name': '其他個人消費貸款（信貸等）餘額', 'unit': '億元', 'freq': 'M', 'src': '金管會銀行局 消費者貸款業務項目', 'obs': [[p, round(a['pl_v'] / 100, 1)] for p, a in A if 'pl_v' in a]}
    S['loan_hl_n'] = {'name': '購置住宅貸款戶數', 'unit': '戶', 'freq': 'M', 'src': '金管會銀行局 消費者貸款業務項目', 'obs': [[p, a['hl_n']] for p, a in A if 'hl_n' in a]}


def jcic(S, log):
    R = rows('https://www.jcic.org.tw/jcweb/en/services/inquiry/public/files/Credit_Age.CSV')
    head = [h.strip() for h in R[0]]; log.append(f'聯徵 {len(R)} 列；欄 {head}')
    iy, im, ip, iv, ir = col(head, '年'), col(head, '月'), col(head, '人數'), col(head, '金額'), col(head, '利率')
    agg = {}
    for r in R[1:]:
        if len(r) < len(head): continue
        y, m, n, v, rt = num(r[iy]), num(r[im]), num(r[ip]), num(r[iv]), num(r[ir])
        if not y or not m or n is None: continue
        a = agg.setdefault(f'{int(y)}-{int(m):02d}', [0, 0, 0])
        a[0] += n; a[1] += v or 0; a[2] += (rt or 0) * (v or 0)
    A = sorted(agg.items())[-KEEP:]
    S['jcic_n'] = {'name': '個人信用貸款借款人數', 'unit': '人', 'freq': 'Q', 'src': '金融聯合徵信中心 信貸借款人統計', 'obs': [[p, a[0]] for p, a in A]}
    S['jcic_v'] = {'name': '個人信用貸款總額', 'unit': '億元', 'freq': 'Q', 'src': '金融聯合徵信中心 信貸借款人統計', 'obs': [[p, round(a[1] / 1e5, 1)] for p, a in A]}
    S['jcic_r'] = {'name': '個人信貸平均利率（金額加權）', 'unit': '%', 'freq': 'Q', 'src': '金融聯合徵信中心 信貸借款人統計', 'obs': [[p, round(a[2] / a[1], 3)] for p, a in A if a[1]]}


def main():
    try: old = json.load(open(OUT, encoding='utf-8'))['series']
    except Exception: old = {}
    S, log = {}, []
    for fn in (cbc_settle, cbc_money, cbc_dep, fsc_card, fsc_loan, jcic):
        try: fn(S, log)
        except Exception as e: log.append(f'{fn.__name__} 失敗：{e!r}')
    for k, v in list(S.items()):
        if not v.get('obs'): log.append(f'{k} 無資料'); del S[k]
    for k, v in old.items():
        if k not in S: v['stale'] = True; S[k] = v
    if not S: raise SystemExit('全部來源失敗，不寫檔\n' + '\n'.join(log))
    stamp = NOW.isoformat(timespec='minutes')
    fresh = {k: v for k, v in S.items() if not v.get('stale')}
    if fresh:  # 完整歷史只寫這次實際抓到的序列（舊檔留下的 stale 序列只有 60 期，不寫入）
        try: H = json.load(open(HIST, encoding='utf-8'))['series']
        except Exception: H = {}
        H.update(fresh)
        json.dump({'generated_at': stamp, 'grade': 'A', 'note': '官方檔完整歷史（R4 檢驗用）；網站用 retail_money.json 只放最近 60 期', 'series': H},
                  open(HIST, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    site = {}
    for k, v in S.items():
        v = dict(v)
        for f in ('obs', 'chg'):
            if f in v: v[f] = v[f][-SITE_KEEP:]
        site[k] = v
    json.dump({'generated_at': stamp, 'grade': 'A', 'log': log, 'series': site},
              open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(log))
    for k, v in S.items(): print(k, v['name'], len(v['obs']), v['obs'][-3:], '(stale)' if v.get('stale') else '')


if __name__ == '__main__':
    main()
