"""指標驗證覆蓋率（獨立稽核與 QA，每週五）→ data/qa/coverage.json、docs/research/coverage.md

定義（docs/RESEARCH_DIRECTION.md 三之 1、五）：
  「訊號指標」＝網站上會讓人據以判斷多空、風險或進出場的分數、燈號、條件、狀態（不含行情、買賣超等描述性資料）。
  「有歷史紀錄卡」＝網站上同時給出樣本期間、次數、之後表現與樣本外結果（未通過也算有卡，標「研究中／未通過」）。
  「事後研究」＝有歷史回顧但未做樣本外，不算覆蓋。
覆蓋率＝有歷史紀錄卡的訊號指標 ÷ 全部訊號指標。目標 2027-03 達 80%。
每一項都由資料檔或 index.html 內容實際檢查，不手填；卡片或檔案不見會自動變成「無」。
"""
import json, os, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
HTML = open('index.html', encoding='utf-8').read()


def j(p):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return None


def has(s): return s in HTML


items = []


def add(group, name, status, evidence):
    items.append({'group': group, 'name': name, 'status': status, 'evidence': evidence})


H = j('data/health.json') or {}
ft = H.get('facet_tests') or {}
for k in ('資金面', '總經面', '位階', '情緒', '風險', '位階_長線'):
    t = ft.get(k) or {}
    ok = any((v or {}).get('n') for v in t.values()) and bool(H.get('oos_start'))
    add('盤勢體檢', f'面向：{k}', '有卡' if ok else '無', f"data/health.json facet_tests（樣本外自 {H.get('oos_start')}）" if ok else 'facet_tests 無此面向')
add('盤勢體檢', 'A 趨勢分數', '有卡' if (H.get('A_test') and has('樣本外')) else '無', 'data/health.json A_test')
R = j('data/risk.json') or {}
add('風險', '短中長期風險分數（合成）', '有卡' if (R.get('backtest') or {}).get('short') else '無', 'data/risk.json backtest')
RP = {x['name']: x for x in (j('data/risk_parts.json') or {}).get('parts') or []}
for p in R.get('parts') or []:
    nm = p.get('name') if isinstance(p, dict) else str(p)
    t = RP.get(nm)
    if t and (t.get('oos') or {}).get('n') and has('單一成分樣本外檢驗'):
        add('風險', f'風險成分：{nm}', '有卡', f"data/risk_parts.json（{t['status']}，樣本外自 {t['oos']['from']}）＋風險區單一成分表")
    else:
        add('風險', f'風險成分：{nm}', '無', '只在合成分數內回測，單一成分沒有歷史紀錄卡')
R4 = j('data/r4_retail.json') or {}
for k, w in (R4.get('monthly') or {}).items():
    if k.startswith('M1'):
        ok = any((x or {}).get('n') for x in w.values()) and has('散戶行為是反向指標嗎（R4）')
        add('散戶（R4）', '融資餘額年增率（反向）', '有卡' if ok else '無', 'data/r4_retail.json＋恐慌指數頁 R4 卡')
F = j('data/five.json') or {}
for c in F.get('conditions') or []:
    ok = c.get('status') in ('pass', 'fail') and c.get('split')
    add('五條件進場', c.get('name'), '有卡' if ok else '無', f"data/five.json（{c.get('status')}，樣本外自 {c.get('split')}）")
S = j('data/r1_states.json') or {}
for nm, key in (('防守', '防守還是持有'), ('破底', '破底<span class="tag">研究中'), ('落底', '落底<span class="tag">研究中')):
    add('市場狀態（R1）', nm, '有卡' if (S.get('A') and has(key)) else '無', 'data/r1_states.json＋首頁市場狀態卡')
add('景氣情境（R3）', '景氣情境卡', '有卡' if has('樣本外檢驗，情境順序') else '無', 'index.html renderR3（前端計算，樣本外等級相關）')
add('組合', 'HRP 階層風險平價', '有卡' if has('樣本外回測') else '無', 'index.html 研究助理 HRP 樣本外回測')
if has('cwOOSHtml'):
    add('事件研究', '崩盤前預警檢驗', '有卡', 'index.html cwOOSHtml（前 60%／後 40% 樣本外切分，提升倍數判定）')
else:
    add('事後研究', '崩盤前預警檢驗', '事後研究' if has('崩盤前預警檢驗') else '無', '頁面標「事後研究」：未做樣本外')
if has('fxeOOSHtml'):
    add('事件研究', '外資極端買賣超之後大盤', '有卡', 'index.html fxeOOSHtml（前 60%／後 40% 樣本外切分，20 日超額報酬同方向判定）')
else:
    add('事後研究', '外資極端買賣超之後大盤', '事後研究' if has('外資極端買賣超') else '無', '頁面標「事後研究」：未做樣本外')

tot = len(items); cov = sum(1 for x in items if x['status'] == '有卡')
res = {'generated_at': NOW.isoformat(timespec='minutes'), 'total': tot, 'covered': cov,
       'pct': round(cov / tot * 100, 1) if tot else None, 'target': {'pct': 80, 'by': '2027-03'},
       'definition': __doc__.split('定義')[1].split('每一項')[0].strip(), 'items': items}
os.makedirs('data/qa', exist_ok=True)
json.dump(res, open('data/qa/coverage.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# 報告：每週一列趨勢（同一天重跑覆蓋該列）＋本週明細
md = 'docs/research/coverage.md'
hist = []
if os.path.exists(md):
    for l in open(md, encoding='utf-8'):
        if l.startswith('| 20'): hist.append(l.rstrip('\n'))
day = NOW.strftime('%Y-%m-%d')
hist = [l for l in hist if not l.startswith(f'| {day}')] + [f'| {day} | {cov} | {tot} | {res["pct"]}% |']
gap = [x for x in items if x['status'] != '有卡']
need = max(0, -(-80 * tot // 100) - cov)
out = f"""# 指標驗證覆蓋率（獨立稽核與 QA，每週五）

程式：`python3 qa_coverage.py` → data/qa/coverage.json。目標：2027-03 達 80%。

{res['definition']}

## 每週趨勢

| 日期 | 有歷史紀錄卡 | 訊號指標 | 覆蓋率 |
|---|---|---|---|
""" + '\n'.join(sorted(hist)) + f"""

## 本週明細（{day}）

| 群組 | 指標 | 狀態 | 依據 |
|---|---|---|---|
""" + '\n'.join(f"| {x['group']} | {x['name']} | {x['status']} | {x['evidence']} |" for x in items) + f"""

## 缺口

距 80% 還差 {need} 項。未覆蓋 {len(gap)} 項中，{sum(1 for x in gap if x['group'] == '風險')} 項是風險分數的單一成分（只在合成分數內回測），{sum(1 for x in gap if x['status'] == '事後研究')} 項是事後研究（未做樣本外）。
建議：量化研究員為風險 12 成分各做單一成分樣本外檢驗（可沿用 risk.json 歷史）；崩盤前預警與外資極端買賣超補樣本外切分。
"""
open(md, 'w', encoding='utf-8').write(out)
print(json.dumps({k: res[k] for k in ('total', 'covered', 'pct')}, ensure_ascii=False))
