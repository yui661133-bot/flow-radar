"""川普專區：社群貼文（Truth Social 公開存檔 RSS）、白宮官網、聯邦公報行政命令、相關新聞。依時間新到舊排列。輸出 data/trump.json"""
import json, re, html, datetime as dt, urllib.parse, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from fetch import get, NOW
TZ = dt.timezone(dt.timedelta(hours=8)); LOG = []
KEY = [('關稅', r'tariff|duty|duties|reciprocal|section 232|section 301'), ('中國', r'china|chinese|beijing|xi jinping'), ('台灣', r'taiwan'),
       ('半導體', r'semiconductor|chip|tsmc|nvidia'), ('聯準會', r'federal reserve|\bfed\b|powell|warsh|interest rate|rate (hike|cut)'), ('貿易協議', r'trade deal|agreement|negotiat'),
       ('能源', r'oil|energy|opec|drill'), ('制裁', r'sanction|export control|entity list'), ('股市', r'stock market|dow|nasdaq|s&p'),
       ('地緣政治', r'russia|ukraine|iran|israel|nato|\bwar\b'), ('移民', r'immigra|border|deport')]
HIGH = {'關稅', '中國', '台灣', '半導體', '聯準會', '制裁'}

def tags(t):
    tl = t.lower(); return [k for k, p in KEY if re.search(p, tl)]

def when(s):
    try: return parsedate_to_datetime(s).astimezone(TZ).isoformat(timespec='minutes')
    except Exception:
        try: return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(TZ).isoformat(timespec='minutes')
        except Exception: return None

def clean(s, n=320):
    s = html.unescape(re.sub(r'<[^>]+>', ' ', s or '')); s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= n else s[:n].rsplit(' ', 1)[0] + '…'

def rss(url, kind, src, n=30):
    out = []
    try: root = ET.fromstring(get(url, timeout=25).encode('utf-8'))
    except Exception as e: LOG.append(f'{src} 失敗：{e}'); return out
    for it in list(root.iter('item'))[:n]:
        title = clean(it.findtext('title'), 200); desc = clean(it.findtext('description') or it.findtext('{http://purl.org/rss/1.0/modules/content/}encoded'))
        t = when(it.findtext('pubDate') or '')
        if not t: continue
        body = desc if kind == 'post' else ''
        if kind == 'post' and (not title or title.startswith('[No Title]')): title = desc[:120]
        out.append({'time': t, 'kind': kind, 'src': src, 't': title, 'x': body, 'url': it.findtext('link')})
    LOG.append(f'{src}：{len(out)} 則'); return out

def fedreg():
    base = 'https://www.federalregister.gov/api/v1/documents.json?'
    E = lambda q: urllib.parse.urlencode(q, safe='')
    tries = [
        [('per_page', 20), ('order', 'newest'), ('conditions[type][]', 'PRESDOCU'), ('conditions[president][]', 'donald-trump')],
        [('per_page', 20), ('order', 'newest'), ('conditions[type][]', 'PRESDOCU')],
        [('per_page', 20), ('order', 'newest'), ('conditions[presidential_document_type][]', 'executive_order')]]
    out = []
    for q in tries:
        try:
            res = json.loads(get(base + E(q), timeout=25)).get('results', [])
        except Exception as e:
            LOG.append(f'聯邦公報查詢失敗（{len(q)} 條件）：{e}'); continue
        for d in res:
            ds = d.get('signing_date') or d.get('publication_date') or ''
            if ds < '2025-01-20': continue
            typ = {'executive_order': '行政命令', 'proclamation': '公告', 'memorandum': '備忘錄', 'determination': '決定'}.get(d.get('presidential_document_type') or '', '總統文件')
            no = f" EO {d['executive_order_number']}" if d.get('executive_order_number') else ''
            out.append({'time': f'{ds}T12:00+08:00', 'date_only': True, 'kind': 'eo', 'src': f'聯邦公報・{typ}{no}', 't': d.get('title') or '', 'x': clean(d.get('abstract') or ''), 'url': d.get('html_url')})
        if out: break
    LOG.append(f'聯邦公報：{len(out)} 則'); return out

def gnews(q, n=20):
    url = f'https://news.google.com/rss/search?q={urllib.parse.quote(q + " when:3d")}&hl=en-US&gl=US&ceid=US:en'
    out = []
    try:
        for it in list(ET.fromstring(get(url, timeout=25)).iter('item'))[:n]:
            src = it.findtext('source') or ''; title = html.unescape(it.findtext('title') or '')
            title = re.sub(r'\s+-\s+' + re.escape(src) + r'$', '', title) if src else title
            t = when(it.findtext('pubDate') or '')
            if t: out.append({'time': t, 'kind': 'news', 'src': src or 'Google News', 't': title, 'x': '', 'url': it.findtext('link')})
        LOG.append(f'新聞「{q}」：{len(out)} 則')
    except Exception as e: LOG.append(f'新聞「{q}」失敗：{e}')
    return out

def main():
    items = []
    items += rss('https://trumpstruth.org/feed', 'post', 'Truth Social（trumpstruth.org 存檔）', 40)
    items += rss('https://www.whitehouse.gov/news/feed/', 'wh', '白宮新聞', 25)
    items += rss('https://www.whitehouse.gov/presidential-actions/feed/', 'wh', '白宮總統行動', 25)
    items += fedreg()
    for q in ['Trump tariff', 'Trump China trade', 'Trump Taiwan semiconductor', 'Trump Federal Reserve']: items += gnews(q, 12)
    seen, out = set(), []
    for x in sorted(items, key=lambda r: r['time'], reverse=True):
        k = re.sub(r'\W+', '', (x['t'] or x['x']).lower())[:80]
        if not k or k in seen: continue
        seen.add(k); x['tags'] = tags(x['t'] + ' ' + x['x']); x['hi'] = bool(set(x['tags']) & HIGH) or x['kind'] in ('eo',)
        out.append(x)
    old = {}
    try: old = json.load(open('data/trump.json', encoding='utf-8'))
    except Exception: pass
    # 保留舊項目（30 天內），避免來源暫時失敗時清空
    keep = {re.sub(r'\W+', '', (r['t'] or r['x']).lower())[:80]: r for r in old.get('items', []) if r['time'] >= (NOW - dt.timedelta(days=30)).isoformat()}
    for x in out: keep[re.sub(r'\W+', '', (x['t'] or x['x']).lower())[:80]] = x
    allx = sorted(keep.values(), key=lambda r: r['time'], reverse=True)[:300]
    try:
        import translate
        for r in allx[:150]:
            if not r.get('tz'):
                z = translate.zh(r['t'], budget=200)
                if z: r['tz'] = z
            if r.get('x') and not r.get('xz') and r['kind'] in ('post', 'eo'):
                z = translate.zh(r['x'], budget=200)
                if z: r['xz'] = z
        translate.save(); LOG.append(f"翻譯：快取 {translate.STATS['hit']}、新增 {translate.STATS['new']}、失敗 {translate.STATS['fail']}")
    except Exception as e: LOG.append(f'翻譯失敗：{e}')
    cnt = {k: sum(1 for r in allx if r['kind'] == k) for k in ('post', 'wh', 'eo', 'news')}
    json.dump({'generated_at': NOW.isoformat(timespec='seconds'), 'items': allx, 'count': cnt, 'log': LOG,
               'sources': {'post': 'https://trumpstruth.org/', 'wh': 'https://www.whitehouse.gov/news/', 'eo': 'https://www.federalregister.gov/presidential-documents', 'news': 'https://news.google.com/'},
               'note': 'Truth Social 貼文取自公開存檔網站 trumpstruth.org（非官方 API）；白宮與聯邦公報為官方來源；新聞為 Google News 彙整。原文為英文。'},
              open('data/trump.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(cnt, LOG)

if __name__ == '__main__': main()
