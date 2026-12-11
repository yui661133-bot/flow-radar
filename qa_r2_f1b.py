"""獨立稽核與 QA：R2 F1b（外資臺指期淨未平倉 5 日變化）複核

不沿用 r2_measure.py 的程式，從原始輸入重新寫一遍：
  A. 抽 10 個日期，直接向期交所「三大法人－區分各期貨契約」下載（futContractsDateDown，單日查詢），
     核對 data/chips 存的外資臺股期貨多、空、淨未平倉口數。（需要連到 taifex.com.tw，由 GitHub Actions 執行；
     連不到時 A 段寫「無法連線」，不判定。）
  B. 獨立重算 F1b 序列、樣本內／外切分、門檻與樣本外差距，與 data/r2_measure.json 比對。
  C. 稽核口徑問題：期貨序列是否有缺日（5 筆前 ≠ 5 個交易日前）、未來報酬重疊造成的有效樣本數。
輸出 data/qa/r2_f1b.json；結論寫在 docs/research/R2-qa.md。
"""
import csv, glob, io, json, os, random, time, urllib.parse, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
OUT = {'generated_at': NOW.isoformat(timespec='minutes'), 'source': '期交所 futContractsDateDown（A 段）；repo 內 data/chips、data/taiex_hist.json（B、C 段）'}

# ---------- 原始輸入 ----------
T = [r for r in json.load(open('data/taiex_hist.json'))['rows'] if r[4] is not None]
tdays = [r[0] for r in T]; close = {r[0]: r[4] for r in T}; ipos = {d: i for i, d in enumerate(tdays)}
fut = {}
for f in sorted(glob.glob('data/chips/20*.json')):
    for d, v in json.load(open(f)).items():
        tf = v.get('tx_f') if isinstance(v, dict) else None
        if tf and len(tf) > 2 and tf[2] is not None: fut[d] = tf
fd = sorted(fut)


# ---------- A. 期交所原始表 ----------
def taifex(day):
    p = {'queryStartDate': day.replace('-', '/'), 'queryEndDate': day.replace('-', '/'), 'commodityId': ''}
    req = urllib.request.Request('https://www.taifex.com.tw/cht/3/futContractsDateDown', data=urllib.parse.urlencode(p).encode(),
                                 headers={'User-Agent': 'Mozilla/5.0 (flow-radar QA)'})
    with urllib.request.urlopen(req, timeout=60) as f: b = f.read()
    t = None
    for enc in ('utf-8', 'cp950'):
        try: t = b.decode(enc); break
        except UnicodeDecodeError: pass
    rows = list(csv.reader(io.StringIO(t or '')))
    h = [x.strip() for x in rows[0]] if rows else []
    for r in rows[1:]:
        x = dict(zip(h, [c.strip() for c in r]))
        if x.get('商品名稱') == '臺股期貨' and '外資' in (x.get('身份別') or x.get('身分別') or ''):
            L = int(x['多方未平倉口數'].replace(',', '')); S = int(x['空方未平倉口數'].replace(',', ''))
            return [L, S, L - S]
    return None


random.seed(20261212)  # 固定種子，重跑抽到同一批日期
sample = sorted(random.sample(fd, 10)) if len(fd) >= 10 else fd
A = []
for d in sample:
    try:
        raw = taifex(d); time.sleep(3)
        A.append({'d': d, 'repo': fut[d], 'taifex': raw, 'match': raw == fut[d]})
    except Exception as e:
        A.append({'d': d, 'repo': fut[d], 'taifex': None, 'match': None, 'err': f'{type(e).__name__}: {str(e)[:80]}'})
OUT['A_raw_check'] = {'dates': A, 'checked': sum(1 for x in A if x['match'] is not None),
                      'matched': sum(1 for x in A if x['match']), 'mismatched': [x['d'] for x in A if x['match'] is False]}


# ---------- B. 獨立重算 ----------
def fwd(d, h):
    i = ipos.get(d)
    return None if i is None or i + h >= len(tdays) else close[tdays[i + h]] / close[d] - 1


f1b = {fd[i]: fut[fd[i]][2] - fut[fd[i - 5]][2] for i in range(5, len(fd))}
B = {}
mine = json.load(open('data/r2_measure.json'))['daily'].get('F1b 外資期貨淨未平倉 5 日變化（口）', {})
for h in (20, 60):
    ds = [d for d in sorted(f1b) if fwd(d, h) is not None]
    cut = int(len(ds) * 0.6); IS, OS = ds[:cut], ds[cut:]
    best = None
    for side in (1, -1):
        for q in (0.2, 0.3, 0.4):
            v = sorted((f1b[d] for d in IS), reverse=side == 1); th = v[int(len(v) * q) - 1]
            on = [d for d in IS if (f1b[d] >= th if side == 1 else f1b[d] <= th)]
            gap = sum(fwd(d, h) for d in on) / len(on) - sum(fwd(d, h) for d in IS) / len(IS)
            if best is None or gap > best[0]: best = (gap, side, q, th)
    gap, side, q, th = best
    on_o = [d for d in OS if (f1b[d] >= th if side == 1 else f1b[d] <= th)]
    allm = sum(fwd(d, h) for d in OS) / len(OS)
    gap_o = sum(fwd(d, h) for d in on_o) / len(on_o) - allm if on_o else None
    # 觸發日分成幾段（相鄰交易日連續觸發算同一段）：重疊報酬下真正獨立的次數
    seg, prev = 0, None
    for d in on_o:
        if prev is None or ipos[d] - ipos[prev] > 1: seg += 1
        prev = d
    m = mine.get(f'{h}日', {})
    B[f'{h}日'] = {'n': len(ds), 'rule': f'{"≥" if side == 1 else "≤"} {th}（樣本內{"最高" if side == 1 else "最低"} {int(q * 100)}%）',
                  'oos_on_days': len(on_o), 'oos_gap_pct': None if gap_o is None else round(gap_o * 100, 2), 'oos_segments': seg,
                  'oos_independent_windows': len(OS) // h,
                  'r2_measure': {k: m.get(k) for k in ('n', 'rule', 'oos_on_days', 'oos_gap_pct', 'pass')},
                  'same_as_r2_measure': (len(ds) == m.get('n') and len(on_o) == m.get('oos_on_days')
                                         and gap_o is not None and m.get('oos_gap_pct') is not None and abs(round(gap_o * 100, 2) - m['oos_gap_pct']) < 0.01)}
OUT['B_recompute'] = B

# ---------- C. 口徑稽核 ----------
span = [d for d in tdays if fd and fd[0] <= d <= fd[-1]]
missing = [d for d in span if d not in fut]
gaps5 = [fd[i] for i in range(5, len(fd)) if fd[i - 5] in ipos and fd[i] in ipos and ipos[fd[i]] - ipos[fd[i - 5]] != 5]
OUT['C_audit'] = {'fut_range': [fd[0], fd[-1]] if fd else None, 'fut_days': len(fd), 'taiex_days_in_range': len(span),
                  'missing_days': missing[:30], 'missing_count': len(missing), 'f1b_not_5_trading_days': len(gaps5),
                  'f1b_not_5_examples': gaps5[:10]}

os.makedirs('data/qa', exist_ok=True)
json.dump(OUT, open('data/qa/r2_f1b.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(OUT, ensure_ascii=False, indent=1)[:4000])
