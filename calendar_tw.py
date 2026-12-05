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


def main():
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    try:
        hol, trade = parse(json.loads(get(URL)))
    except Exception as e:
        print('calendar fetch failed', e); hol, trade = {}, {}
    if not hol:
        print('calendar: 沒有解析到休市日，保留舊檔'); return
    merged = dict(old.get('holidays_detail', {})); merged.update(hol)
    tr = dict(old.get('trading_exceptions', {})); tr.update(trade)
    out = {'generated_at': NOW.isoformat(timespec='seconds'), 'source': '證交所 開（休）市日期 OpenAPI', 'url': URL,
           'rule': '列出的日期中，說明含「開始交易」「最後交易」視為交易日，其餘為休市；週六日休市',
           'holidays': sorted(merged), 'holidays_detail': merged, 'trading_exceptions': tr,
           'years': sorted({d[:4] for d in merged})}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('calendar ok', len(merged), 'holidays', out['years'])


if __name__ == '__main__':
    main()
