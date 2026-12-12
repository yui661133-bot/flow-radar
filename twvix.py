"""臺指選擇權波動率指數（TAIWAN VIX，台灣版恐慌指數）→ data/twvix.json

來源：臺灣期貨交易所「每日收盤之臺指選擇權波動率指數」月檔
  https://www.taifex.com.tw/file/taifex/Dailydownload/vix/log2data/YYYYMMnew.txt
期交所只開放「當月＋前 3 個月」免費下載，所以每次抓 4 個月並累積保存；更早的歷史需向期交所申請（付費），不補估計值。
欄位：date、vix（13:45 收盤值）、vix_1m（收盤前 1 分鐘平均）。官方數字（A 類）；缺值不補 0。
"""
import datetime as dt, json, os, re, requests

TZ = dt.timezone(dt.timedelta(hours=8)); NOW = dt.datetime.now(TZ)
B = 'https://www.taifex.com.tw/file/taifex/Dailydownload/vix/log2data/'
OUT = 'data/twvix.json'
H = {'User-Agent': 'Mozilla/5.0 flow-radar (+https://yui661133-bot.github.io/flow-radar/)'}


def months(n=4):
    y, m = NOW.year, NOW.month
    for _ in range(n):
        yield f'{y}{m:02d}'
        m -= 1
        if m == 0: y, m = y - 1, 12


def fetch(ym):
    r = requests.get(B + ym + 'new.txt', headers=H, timeout=30)
    t = r.content.decode('big5', 'ignore')
    if r.status_code != 200 or '<HTML' in t[:200].upper(): return []
    out = []
    for ln in t.splitlines():
        m = re.match(r'^(\d{8})\s+\d+\s+([\d.]+)\s*([\d.]+)?', ln.strip())
        if m:
            d = f'{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]}'
            out.append([d, float(m.group(2)), float(m.group(3)) if m.group(3) else None])
    return out


def main():
    old = {}
    if os.path.exists(OUT):
        try: old = {r[0]: r for r in json.load(open(OUT, encoding='utf-8'))['rows']}
        except Exception: old = {}
    got = 0
    for ym in months():
        try:
            for r in fetch(ym): old[r[0]] = r; got += 1
        except Exception as e: print('ERR', ym, e)
    rows = sorted(old.values())
    if not rows: raise SystemExit('沒有取得任何資料，不寫檔')
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'source': '臺灣期貨交易所 臺指選擇權波動率指數（每日收盤）', 'url': 'https://www.taifex.com.tw/cht/7/vixDaily3MNew',
               'grade': 'A', 'fields': ['date', 'vix', 'vix_1m'], 'note': '期交所免費提供當月＋前 3 個月，本站自 2026-12 起每日累積；更早歷史需向期交所申請，不補估計值。', 'rows': rows},
              open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
    print('OK', len(rows), 'rows; this run', got, 'latest', rows[-1])


if __name__ == '__main__':
    main()
