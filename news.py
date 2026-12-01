"""資金星盤：最新新聞擷取（Google News RSS、Federal Register BIS、TWSE 重大訊息）
輸出 data/news.json（最新 200 則）＋ data/news_archive/YYYY-MM.json（只新增不覆蓋）
分類為關鍵字規則自動判斷，網站上標「自動分類・未經人工確認」。
"""
import json, os, re, html, datetime as dt, urllib.parse, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from fetch import get, NOW

QUERIES = [('台股 外資', '台股'), ('台積電', '台股'), ('AI 伺服器 供應鏈', '產業'), ('晶片 出口管制', '政策'),
           ('聯準會 利率', '總經'), ('台灣 央行', '總經'), ('川普 關稅', '政策'), ('輝達', '產業'),
           ('hyperscaler capex AI data center', '產業'), ('export controls chips China', '政策'), ('high yield credit spreads', '總經')]
SYS = ['利率', '升息', '降息', '聯準會', 'Fed', '違約', '信用', '公司債', '流動性', '銀行', '殖利率', '融資', '斷頭', '追繳', 'VIX', 'credit', 'default', 'yield', 'spread', 'liquidity']
STR = ['出口管制', '實體清單', '關稅', '供應鏈', '晶片', '資本支出', '產能', '中國', '算力', '先進製程', 'export', 'tariff', 'capex', 'Entity List', 'supply chain']
BLOCK = ['Facebook', 'YouTube', 'PTT', 'Dcard', '爆料', 'Threads', 'Instagram', 'TikTok', 'shattered']
WATCH = {'2330', '2317', '2454', '2382', '3231', '6669', '2308', '2303', '3711', '2412', '2881', '2882', '2603', '2408', '3661'}

def classify(t):
    s = sum(k.lower() in t.lower() for k in SYS); r = sum(k.lower() in t.lower() for k in STR)
    return '系統' if s > r else '結構' if r > 0 else '一般'

def gnews(q, topic):
    lang = 'en-US&gl=US&ceid=US:en' if re.match(r'^[A-Za-z ]+$', q) else 'zh-TW&gl=TW&ceid=TW:zh-Hant'
    url = f'https://news.google.com/rss/search?q={urllib.parse.quote(q + " when:2d")}&hl={lang}'
    out = []
    for it in ET.fromstring(get(url)).iter('item'):
        title = html.unescape(it.findtext('title') or ''); src = it.findtext('source') or ''
        title = re.sub(r'\s+-\s+' + re.escape(src) + r'$', '', title) if src else title
        try: t = parsedate_to_datetime(it.findtext('pubDate')).astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes')
        except Exception: continue
        if any(b.lower() in (src + title).lower() for b in BLOCK): continue  # 排除社群與爆料來源
        out.append({'t': title, 'url': it.findtext('link'), 'src': src, 'time': t, 'topic': topic, 'type': '新聞報導', 'k': classify(title)})
    return out[:15]

def bis():
    url = ('https://www.federalregister.gov/api/v1/documents.json?per_page=10&order=newest'
           '&conditions[agencies][]=industry-and-security-bureau')
    j = json.loads(get(url)); out = []
    for d in j.get('results', []):
        out.append({'t': d['title'], 'url': d['html_url'], 'src': 'Federal Register／BIS', 'time': d['publication_date'] + 'T09:00+08:00',
                    'topic': '政策', 'type': '正式政策', 'k': '結構'})
    return out

def twse_material():
    rows = json.loads(get('https://openapi.twse.com.tw/v1/opendata/t187ap04_L')); out = []
    for r in rows:
        code = str(r.get('公司代號', '')).strip()
        if code not in WATCH: continue
        d = str(r.get('發言日期', '')).strip(); tm = str(r.get('發言時間', '')).strip().zfill(6)
        try: y = int(d[:3]) + 1911; iso = f'{y}-{d[3:5]}-{d[5:7]}T{tm[:2]}:{tm[2:4]}+08:00'
        except Exception: iso = NOW.isoformat(timespec='minutes')
        title = f"{code} {r.get('公司名稱','').strip()}：{str(r.get('主旨','')).strip()}"
        out.append({'t': title, 'url': 'https://mops.twse.com.tw/mops/web/t05sr01_1', 'src': '公開資訊觀測站', 'time': iso, 'topic': '台股', 'type': '公司公告', 'k': classify(title)})
    return out

CNYES = [('tw_stock', '台股'), ('wd_stock', '總經'), ('tw_macro', '總經')]
def cnyes():
    out = []
    for cat, topic in CNYES:
        j = json.loads(get(f'https://api.cnyes.com/media/api/v1/newslist/category/{cat}?limit=30'))
        for d in (j.get('items') or {}).get('data', []):
            t = html.unescape(d.get('title', ''))
            if re.match(r'^鉅亨速報\s*-\s*Factset', t, re.I): continue  # 個股目標價快訊，雜訊太多
            img = ((d.get('coverSrc') or {}).get('m') or (d.get('coverSrc') or {}).get('l') or {}).get('src')
            out.append({'t': t, 'url': f"https://news.cnyes.com/news/id/{d['newsId']}", 'src': '鉅亨網', 'img': img,
                        'time': dt.datetime.fromtimestamp(d['publishAt'], dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='minutes'),
                        'topic': topic, 'type': '新聞報導', 'k': classify(t)})
    return out

OG = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]*content=["\']([^"\']+)', re.I)
OG2 = re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)', re.I)
def og_image(url):
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; flow-radar/1.0)'})
    with urllib.request.urlopen(req, timeout=8) as r:
        if 'news.google.com' in r.geturl(): return None
        h = r.read(250000).decode('utf-8', 'ignore')
    m = OG.search(h) or OG2.search(h)
    return html.unescape(m.group(1)) if m and m.group(1).startswith('http') else None

def main():
    items, log = [], []
    try: items += cnyes()
    except Exception as e: log.append(f'鉅亨網失敗：{e}')
    for q, topic in QUERIES:
        try: items += gnews(q, topic)
        except Exception as e: log.append(f'Google News「{q}」失敗：{e}')
    for f, name in ((bis, 'BIS'), (twse_material, '重大訊息')):
        try: items += f()
        except Exception as e: log.append(f'{name} 失敗：{e}')
    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: x['time'], reverse=True):
        key = re.sub(r'\W', '', it['t'])[:40]
        if key in seen: continue
        seen.add(key); uniq.append(it)
    # 新聞原始配圖：沿用上次結果，再為最新、尚無配圖的直連新聞抓 og:image（Google News 轉址連結無法取得，維持無圖）
    old = {}
    try: old = {x['url']: x.get('img') for x in json.load(open('data/news.json', encoding='utf-8'))['items']}
    except Exception: pass
    tries = 0
    for it in uniq[:200]:
        if it.get('img'): continue
        if it['url'] in old and old[it['url']] is not None: it['img'] = old[it['url']]; continue
        if 'news.google.com' in it['url'] or 'mops.twse' in it['url'] or tries >= 40: continue
        tries += 1
        try: it['img'] = og_image(it['url'])
        except Exception: it['img'] = None
    os.makedirs('data/news_archive', exist_ok=True)
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'items': uniq[:200], 'log': log,
               'note': '分類為關鍵字自動判斷，未經人工確認'}, open('data/news.json', 'w', encoding='utf-8'), ensure_ascii=False)
    ap = f'data/news_archive/{NOW:%Y-%m}.json'
    arc = json.load(open(ap, encoding='utf-8')) if os.path.exists(ap) else []
    have = {a['url'] for a in arc}
    arc += [u for u in uniq if u['url'] not in have]
    json.dump(arc, open(ap, 'w', encoding='utf-8'), ensure_ascii=False)
    print(len(uniq), 'items', log)

if __name__ == '__main__':
    main()
