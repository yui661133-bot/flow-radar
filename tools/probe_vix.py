"""一次性探查：期交所臺指選擇權波動率指數（TAIWAN VIX）可下載的檔案格式（只印到 log，不寫資料）。"""
import re, requests
H = {'User-Agent': 'Mozilla/5.0 flow-radar research'}
for page in ['https://www.taifex.com.tw/cht/7/vixDaily3MNew', 'https://www.taifex.com.tw/cht/7/vixMinNew']:
    r = requests.get(page, headers=H, timeout=30); print('==', page, r.status_code, len(r.text))
    links = sorted(set(re.findall(r'(?:href|onclick)="([^"]*(?:vix|VIX|log2data|Dailydownload)[^"]*)"', r.text)))
    for l in links[:30]: print('  link', l)
    m = re.findall(r'(/file/[^"\'\s<>]+)', r.text)
    for l in sorted(set(m))[:30]: print('  file', l)
    t = re.sub(r'<[^>]+>', ' ', r.text); t = re.sub(r'\s+', ' ', t)
    i = t.find('交易日期'); print('  text', t[i:i + 600])
    for l in (sorted(set(m)) or [])[:2]:
        u = l if l.startswith('http') else 'https://www.taifex.com.tw' + l
        try:
            x = requests.get(u, headers=H, timeout=30); print('  GET', u, x.status_code, len(x.content)); print(x.content[:800].decode('big5', 'ignore'))
        except Exception as e: print('  ERR', u, e)
