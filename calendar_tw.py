"""台股交易日曆：證交所「有價證券集中交易市場開（休）市日期」OpenAPI。
輸出 data/calendar.json：holidays＝休市日（YYYY-MM-DD）、trading_exceptions＝表上列出但仍交易的日子（例如開始交易日、最後交易日）。
判定：說明含「開始交易」「最後交易」→ 交易日；其餘列出的日子 → 休市。週六日一律休市（不另列）。
抓取失敗或解析不到任何一筆時，保留舊檔，不覆蓋成空值；網站與排程會改用「週一至週五」並標示日曆來源。"""
import json, os, re, datetime as dt
from fetch import get, NOW

OUT = 'data/calendar.json'
URL = 'https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule'


def to_iso(v):
    s = str(v).strip()
    m = re.fullmatch(r'(\d{3})(\d{2})(\d{2})', s)            # 民國 1151225
    if m: return f'{int(m.group(1)) + 1911}-{m.group(2)}-{m.group(3)}'
    m = re.fullmatch(r'(\d{4})(\d{2})(\d{2})', s)             # 20261225
    if m: return f'{m.group(1)}-{m.group(2)}-{m.group(3)}'
    m = re.fullmatch(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})', s)
    if m: return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    m = re.fullmatch(r'(\d{2,3})[-/](\d{1,2})[-/](\d{1,2})', s)
    if m: return f'{int(m.group(1)) + 1911}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    return None


def parse(rows):
    hol, trade = {}, {}
    for r in rows or []:
        vals = list(r.values()) if isinstance(r, dict) else list(r)
        d = next((to_iso(v) for v in vals if to_iso(v)), None)
        if not d: continue
        text = ' '.join(str(v) for v in vals)
        if '開始交易' in text or '最後交易' in text: trade[d] = text.strip()
        else: hol[d] = text.strip()
    return hol, trade


RWD = 'https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?date={y}0101&response=json'


def derived_past():
    """v37：已過去的日子用證交所 FMTQIK 每日成交資訊反推——週一至週五卻沒有成交資料的日子就是休市日（官方資料推導）"""
    try:
        rows = json.load(open('data/taiex_hist.json', encoding='utf-8'))['rows']
        have = {r[0] for r in rows}
        last = max(have); y0 = str(NOW.year - 1)
        d = dt.date.fromisoformat(y0 + '-01-01'); out = {}
        while d.isoformat() <= last:
            if d.weekday() < 5 and d.isoformat() not in have: out[d.isoformat()] = '依 FMTQIK 反推：平日無成交資料'
            d += dt.timedelta(days=1)
        return out, last
    except Exception as e:
        print('derived_past', e); return {}, None


def main():
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    hol, trade = {}, {}
    try:
        h, t = parse(json.loads(get(URL))); hol.update(h); trade.update(t)
    except Exception as e:
        print('openapi calendar failed', e)
    # 證交所網站的年度查詢（OpenAPI 只給一個年度，常是明年）；格式不符就略過
    for y in (NOW.year, NOW.year + 1):
        try:
            j = json.loads(get(RWD.format(y=y)))
            h, t = parse(j.get('data') or [])
            hol.update(h); trade.update(t); print('rwd', y, len(h))
        except Exception as e:
            print('rwd calendar failed', y, e)
    past, past_last = derived_past()
    for d in past: hol.setdefault(d, past[d])
    if not hol:
        print('calendar: 沒有解析到休市日，保留舊檔'); return
    merged = dict(old.get('holidays_detail', {})); merged.update(hol)
    tr = dict(old.get('trading_exceptions', {})); tr.update(trade)
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'source': '證交所 開（休）市日期 OpenAPI', 'url': URL,
           'rule': '列出的日期中，說明含「開始交易」「最後交易」視為交易日，其餘為休市；週六日休市',
           'holidays': sorted(merged), 'holidays_detail': merged, 'trading_exceptions': tr,
           'years': sorted({d[:4] for d in merged}), 'derived_through': past_last,
           'coverage_note': '已過去日期由 FMTQIK 反推（官方成交資料）；未來日期需要證交所年度休市表，若某年份不在 years_official 內，代表該年未來休市日尚未取得',
           'years_official': sorted({d[:4] for d, v in merged.items() if '反推' not in str(v)})}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('calendar ok', len(merged), 'holidays', out['years'])


if __name__ == '__main__':
    main()
