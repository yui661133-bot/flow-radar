"""R5 AI 供應鏈營收領先性：月營收長歷史回補（產業研究員；資料工程師協助）

R5 門檻（RESEARCH_DIRECTION 三之 2）要月資料至少 120 個月，data/revenue.json 只留 26 個月，
所以另存長歷史：公開資訊觀測站 t21sc03 月營收彙總表（上市 sii／上櫃 otc，官方 A 級），2010-01 起，
只取 revenue.py 的 25 家追蹤清單。可續跑：已抓到的月份不重抓；R5_MINUTES 控制本輪時間。
輸出 data/r5/rev_hist.json：{"d": {"YYYY-MM": {"代號": [營收千元, 年增率%]}}, "status": [...]}。
缺值為 null，不補 0。注意：追蹤清單是 2026 年選的，回測有「事後挑選」偏誤，報告要寫明。
"""
import json, os, time, datetime as dt
import revenue as R

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
P = 'data/r5/rev_hist.json'
LIMIT = float(os.environ.get('R5_MINUTES', '40')) * 60
T0 = time.time()


def main():
    c = json.load(open(P)) if os.path.exists(P) else {'d': {}, 'fail': {}}
    st = []
    y, m = 2010, 1
    months = []
    while (y, m) < (NOW.year, NOW.month):
        months.append((y, m)); m += 1
        if m == 13: y, m = y + 1, 1
    for (y, m) in months:
        ym = f'{y:04d}-{m:02d}'
        if len(c['d'].get(ym, {})) >= len(R.WATCH) - 2: continue  # 已大致齊（少數當時未上市）
        if c['fail'].get(ym, 0) >= 3: continue
        if time.time() - T0 > LIMIT: st.append('本輪時間到，下輪接續'); break
        got = dict(c['d'].get(ym, {}))
        for kind in ('sii', 'otc'):
            try:
                for code, (rev, yoy, mom, cum) in R.from_mops(y, m, kind).items():
                    got[code] = [rev, yoy]
            except Exception as e:
                st.append(f'{ym} {kind}: {str(e)[:60]}')
            time.sleep(1.5)
        if got: c['d'][ym] = got
        else: c['fail'][ym] = c['fail'].get(ym, 0) + 1
    need = len(months)
    done = sum(1 for (y, m) in months if c['d'].get(f'{y:04d}-{m:02d}'))
    c.update(generated_at=NOW.isoformat(timespec='minutes'), source='公開資訊觀測站 t21sc03 月營收彙總表（上市、上櫃）', unit='千元',
             row=['營收（千元）', '年增率（%）'], months=need, months_done=done,
             complete=done + sum(1 for v in c['fail'].values() if v >= 3) >= need, status=st[-40:])
    os.makedirs('data/r5', exist_ok=True)
    json.dump(c, open(P, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(json.dumps({k: c[k] for k in ('months', 'months_done', 'complete')}, ensure_ascii=False), st[:5])


if __name__ == '__main__':
    main()
