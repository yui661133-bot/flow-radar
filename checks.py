"""數據規則檢查（第一層，不用 AI）：合理範圍、異常跳動、兩來源核對、新鮮度、檔案一致性。
每次資料更新後執行，輸出 data/checks.json；網站「資料健康中心」顯示結果。
狀態：ok 通過｜warn 警示（可能是正常延遲或估算差異）｜fail 失敗（數字可能錯）｜skip 檔案不存在、無法檢查"""
import json, datetime as dt
from fetch import NOW
TZ = dt.timezone(dt.timedelta(hours=8)); TODAY = NOW.astimezone(TZ)
R = []

def J(p):
    try: return json.load(open(f'data/{p}.json', encoding='utf-8'))
    except Exception: return None

def add(cat, name, st, val, rule, why=''):
    R.append({'cat': cat, 'name': name, 'st': st, 'val': val, 'rule': rule, 'why': why})

def expect_tw():
    """台股應有的最新交易日：平日 18:30 後＝今天，否則前一個平日；休市日以官方交易日曆修正"""
    cal = J('calendar'); hol = set()
    if cal:
        for k in ('holidays', 'closed', 'non_trading'):
            v = cal.get(k)
            if isinstance(v, list): hol |= {str(x)[:10] for x in v}
    d = TODAY.date()
    if not (d.weekday() < 5 and (TODAY.hour, TODAY.minute) >= (18, 30) and d.isoformat() not in hol):
        d -= dt.timedelta(days=1)
        while d.weekday() >= 5 or d.isoformat() in hol: d -= dt.timedelta(days=1)
    return d.isoformat()

def tw_gap(d, ex):
    """兩個日期之間相差幾個平日"""
    if not d: return None
    a, b = dt.date.fromisoformat(d[:10]), dt.date.fromisoformat(ex); n = 0
    while a < b:
        a += dt.timedelta(days=1)
        if a.weekday() < 5: n += 1
    return n

def main():
    ex = expect_tw()
    H, M, F, B, C, N, W, V = J('taiex_hist'), J('market'), J('flows'), J('breadth'), J('chips/index'), J('ndc'), J('world_idx'), J('verify')
    rows = [r for r in (H or {}).get('rows', []) if r[4] is not None]
    # ---------- 新鮮度 ----------
    fresh = [('加權指數歷史', rows[-1][0] if rows else None), ('三大法人（T86）', F and F['foreign']['dates'][0]),
             ('三大法人官方金額（BFI82U）', F and F.get('bfi82u') and F['bfi82u']['rows'][0]['d']),
             ('融資餘額', M and M.get('margin') and f"{M['margin']['date'][:4]}-{M['margin']['date'][4:6]}-{M['margin']['date'][6:]}"),
             ('期貨籌碼', C and C.get('latest') and sorted(C['latest'])[-1]), ('市場廣度', B and B['range'][1])]
    for n, d in fresh:
        g = tw_gap(d, ex)
        add('新鮮度', n, 'skip' if g is None else 'ok' if g <= 0 else 'warn' if g == 1 else 'fail', d or '—',
            f'應有 {ex} 的資料', '' if not g else f'落後 {g} 個交易日' + ('（官方可能尚未公布或排程尚未執行）' if g == 1 else '（排程或來源異常）'))
    # ---------- 合理範圍與異常跳動 ----------
    if rows:
        bad = [r[0] for r in rows[-250:] if None not in r[1:6] and not (r[2] >= max(r[1], r[4]) - 1e-6 and r[3] <= min(r[1], r[4]) + 1e-6)]
        add('合理範圍', '加權指數開高低收（近 250 日）', 'ok' if not bad else 'fail', f'{len(bad)} 日異常', '最高 ≥ 開盤與收盤、最低 ≤ 開盤與收盤', '、'.join(bad[:5]))
        jumps = [(rows[i][0], round((rows[i][4] / rows[i - 1][4] - 1) * 100, 2)) for i in range(len(rows) - 250, len(rows)) if i > 0 and abs(rows[i][4] / rows[i - 1][4] - 1) > .10]
        add('異常跳動', '加權指數單日漲跌（近 250 日）', 'ok' if not jumps else 'fail', f'{len(jumps)} 日', '單日漲跌不超過 10%（漲跌停限制）', '、'.join(f'{d} {p}%' for d, p in jumps[:5]))
    if M and M.get('margin'):
        mg = M['margin']; ch = (mg['margin_amt'] / mg['margin_amt_prev'] - 1) * 100 if mg.get('margin_amt_prev') else None
        add('異常跳動', '融資餘額單日變動', 'skip' if ch is None else 'ok' if abs(ch) <= 15 else 'fail', f'{mg["margin_amt"]:,.1f} 億（{ch:+.2f}%）' if ch is not None else '—', '單日變動不超過 15%')
    if B:
        d = B['range'][1]; u, dn, fl = (B['days'][d] + [None])[:3]; tot = u + dn + (fl or 0)
        add('合理範圍', f'漲跌家數總和（{d}）', 'ok' if 800 <= tot <= 1300 else 'fail', f'{u}／{dn}／{fl}＝{tot} 家', '上市股票約 900–1,100 家')
    if N:
        S = N['series']
        def last(k):
            a = [x for x in S.get(k, []) if isinstance(x[1], (int, float))]; return a[-1] if a else None
        for k, lo, hi in (('景氣對策信號綜合分數', 9, 45), ('外銷訂單動向指數(以家數計)', 0, 100)):
            x = last(k)
            if x: add('合理範圍', f'國發會 {k}（{x[0]}）', 'ok' if lo <= x[1] <= hi else 'fail', x[1], f'應在 {lo}–{hi}')
    if W:
        out = [f'{k} {v["pct"]}%' for k, v in W['markets'].items() if abs(v['pct']) > 15]
        add('異常跳動', '各國指數單日漲跌（首頁地球）', 'ok' if not out else 'warn', f'{len(W["markets"])} 個市場', '單日漲跌不超過 15%', '、'.join(out))
    # ---------- 兩來源核對 ----------
    if F and F.get('bfi82u'):
        r = F['bfi82u']['rows'][0]; s = sum(x for x in (r['f'], r['t'], r['d_']) if x is not None)
        add('兩來源核對', f'三大法人加總＝官方合計（{r["d"]}）', 'ok' if r['tot'] is not None and abs(s - r['tot']) <= 1 else 'fail', f'{s:.2f} vs {r["tot"]}', '外資＋投信＋自營商與官方「合計」差距 ≤ 1 億')
        est = None
        try: est = sum(g['daily60'][0] for g in F['foreign']['industries'] if g.get('daily60') and g['daily60'][0] is not None)
        except Exception: pass
        if est is not None and r['f'] is not None:
            same = (est >= 0) == (r['f'] >= 0)
            add('兩來源核對', f'外資：產業估算 vs 官方（{r["d"]}）', 'ok' if same else 'warn', f'估算 {est:+.1f}（含上櫃）／官方 {r["f"]:+.1f}（上市）', '兩者方向一致', '' if same else '方向相反：口徑不同（估算含上櫃、以收盤價換算），請以官方為準')
    if rows and M and M.get('taiex'):
        a = M['taiex'][-1]; b = next((x for x in rows if x[0] == a[0]), None)
        add('兩來源核對', f'加權收盤：每日行情 vs 歷史檔（{a[0]}）', 'skip' if not b else 'ok' if abs(a[4] - b[4]) < .02 else 'fail', f'{a[4]} vs {b[4] if b else "—"}', '同一天收盤應相同')
    if B and rows:
        add('兩來源核對', '市場廣度與加權指數最新交易日一致', 'ok' if B['range'][1] == rows[-1][0] else 'warn', f'{B["range"][1]} vs {rows[-1][0]}', '兩個來源最新日期相同')
    # ---------- 官方抽樣（verify.py） ----------
    if V:
        add('官方抽樣', '最近 5 個交易日官方核對', 'ok' if not V.get('fail') else 'warn', f'通過 {V.get("pass")}／未通過 {V.get("fail")}', '每週與官方原始資料抽樣比對', '詳見 docs/DATA_VERIFY.md' if V.get('fail') else '')
    sm = {s: sum(1 for x in R if x['st'] == s) for s in ('ok', 'warn', 'fail', 'skip')}
    json.dump({'generated_at': TODAY.isoformat(timespec='seconds'), 'expect_tw': ex, 'summary': sm, 'items': R}, open('data/checks.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(sm); [print(x['st'], x['cat'], x['name'], x['val'], x['why']) for x in R if x['st'] != 'ok']

if __name__ == '__main__': main()
