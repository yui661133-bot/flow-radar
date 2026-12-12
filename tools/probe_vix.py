"""一次性探查：TAIWAN VIX 每日收盤檔格式與可回溯月份（只印到 log）。"""
import requests
H = {'User-Agent': 'Mozilla/5.0 flow-radar research'}
B = 'https://www.taifex.com.tw/file/taifex/Dailydownload/vix/log2data/'
x = requests.get(B + '202611new.txt', headers=H, timeout=30); t = x.content.decode('big5', 'ignore')
L = t.splitlines(); print('202611', x.status_code, len(L)); print('\n'.join(L[:12])); print('...'); print('\n'.join(L[-4:]))
for ym in ['202608', '202501', '202001', '201501', '201001', '200701', '200612']:
    for suf in ['new.txt', '.txt']:
        r = requests.get(B + ym + suf, headers=H, timeout=30)
        print(ym + suf, r.status_code, len(r.content), r.content[:120].decode('big5', 'ignore').replace('\n', ' | ') if r.status_code == 200 else '')
