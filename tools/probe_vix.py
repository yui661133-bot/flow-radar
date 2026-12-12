"""一次性探查：期交所 TAIWAN VIX 頁面下載按鈕的實際連結（只印到 log）。"""
import re, requests
H = {'User-Agent': 'Mozilla/5.0 flow-radar research'}
r = requests.get('https://www.taifex.com.tw/cht/7/vixDaily3MNew', headers=H, timeout=30)
t = r.text; i = t.find('<table'); j = t.find('</table>', i)
print(t[i:j + 8][:3000])
for m in re.finditer(r'function\s+\w+\s*\([^)]*\)\s*\{[^}]{0,400}', t):
    if 'vix' in m.group(0).lower() or 'download' in m.group(0).lower(): print('JS', m.group(0)[:400])
for s in re.findall(r'<script[^>]*src="([^"]+)"', t): print('SRC', s)
