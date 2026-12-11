"""上市融資餘額（融資金額）長期歷史：證交所 MI_MARGN 信用交易統計，每日一筆（五條件「融資乾淨」回測用）。
- 交易日曆用 data/taiex_hist.json（證交所 FMTQIK），只請求真正的交易日，不浪費請求。
- 每日增量 + 向前回補（MG_MAX_NEW 天／輪，最早 2004-04）；未補完由工作流程自動接續下一輪。
- 缺值不補 0；查無資料的日期記在 tried，避免重複請求。
輸出 data/margin_hist.json：rows = [[日期, 融資金額前日餘額, 融資金額今日餘額]]（億元）"""
import json, os, time, datetime as dt
from fetch import get, NOW

OUT = 'data/margin_hist.json'
START = '2010-01-04'
MAX_NEW = int(os.environ.get('MG_MAX_NEW', '40'))
PAUSE = float(os.environ.get('MG_PAUSE', '2.2'))


def num(x):
    try: return float(str(x).replace(',', '').strip())
    except Exception: return None


def load():
    try: o = json.load(open(OUT, encoding='utf-8'))
    except Exception: o = {}
    o.setdefault('days', {}); o.setdefault('tried', {})
    return o


def merge_remote(o):
    """與遠端最新版合併（回補與每日更新同時跑時避免互相覆蓋）"""
    import subprocess
    try:
        subprocess.run(['git', 'fetch', '-q', 'origin', 'main'], timeout=60, check=False)
        r = subprocess.run(['git', 'show', 'origin/main:' + OUT], capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            rem = json.loads(r.stdout)
            for row in rem.get('rows', []): o['days'].setdefault(row[0], row[1:])
            for k, v in rem.get('tried', {}).items(): o['tried'].setdefault(k, v)
    except Exception as e: print('merge_remote', e)


def day(d):
    j = json.loads(get(f'https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d.replace("-", "")}&selectType=MS&response=json', timeout=25))
    if j.get('stat') != 'OK': return None
    t = (j.get('tables') or [{}])[0].get('data') or j.get('creditList') or []
    fm = next((r for r in t if '融資金額' in str(r[0])), None)
    if not fm: return None
    return [round(num(fm[4]) / 1e5, 1) if num(fm[4]) is not None else None, round(num(fm[5]) / 1e5, 1) if num(fm[5]) is not None else None]


def calendar():
    try:
        rows = json.load(open('data/taiex_hist.json', encoding='utf-8'))['rows']
        return [r[0] for r in rows if r[0] >= START]
    except Exception:
        d, out = dt.date.fromisoformat(START), []
        while d <= NOW.date():
            if d.weekday() < 5: out.append(d.isoformat())
            d += dt.timedelta(days=1)
        return out


def save(o):
    ks = sorted(o['days'])
    out = {'generated_at': NOW.isoformat(timespec='seconds'),
           'source': 'TWSE MI_MARGN 信用交易統計（融資金額）', 'url': 'https://www.twse.com.tw/zh/trading/margin/mi-margn.html',
           'scope': '上市', 'unit': '億元', 'fields': ['date', 'margin_prev', 'margin'],
           'note': '融資金額（仟元）÷ 100,000 ＝ 億元；官方數字（A 類）。缺值不補 0。',
           'range': [ks[0], ks[-1]] if ks else None, 'n': len(ks),
           'rows': [[k] + o['days'][k] for k in ks], 'tried': o['tried']}
    tmp = OUT + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)


def main():
    o = load()
    cal = calendar()
    # 新的日期優先（每日更新），再往回補舊的
    todo = [d for d in reversed(cal) if d not in o['days'] and d not in o['tried']]
    n = ok = 0; t0 = time.time()
    for d in todo:
        if n >= MAX_NEW: break
        n += 1
        try:
            r = day(d)
            if r is None or r[0] is None: o['tried'][d] = 'empty'
            else: o['days'][d] = r; ok += 1
        except Exception as e:
            print(d, 'fail', e); time.sleep(10)
        time.sleep(PAUSE)
        if n % 200 == 0:
            merge_remote(o); save(o); print(f'{n} 筆，成功 {ok}，{time.time() - t0:.0f}s')
    merge_remote(o); save(o)
    left = sum(1 for d in cal if d not in o['days'] and d not in o['tried'])
    print(f'融資歷史：本輪請求 {n}、成功 {ok}；共 {len(o["days"])} 日，尚缺 {left} 日')


if __name__ == '__main__':
    main()
