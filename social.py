"""散戶社群情緒：PTT 股票版（B 級・社群資料・非官方）

抓 https://www.ptt.cc/bbs/Stock 最近文章與推文，計算多空情緒，並先排除疑似網軍、詐騙：
  1. 詐騙／帶單特徵：加 LINE、群組連結、老師帶單、保證獲利、免費報牌、私訊、短網址、Telegram 等 → 整篇或整則推文剔除
  2. 洗版：同一句推文（正規化後）被 3 個以上帳號重複貼 → 全部剔除；同帳號在同篇推文最多算 1 次
  3. 權重上限：每個帳號一天最多算 1 票（多空各自以「不同帳號數」計），避免少數帳號刷量
  4. 公告、版務文章不計；推文噓文比只算通過過濾的帳號
限制：PTT 網頁看不到帳號註冊時間與登入次數，無法直接辨識新帳號；過濾是規則式，可能漏判或誤判。

輸出 data/social.json：每日情緒指數（0～100，50＝中性）、多空帳號數、過熱／恐慌關鍵字、熱門標的、排除統計。
歷史：每次往回補到 SOCIAL_DAYS 天（只算標題與推噓數，詳細推文只抓最近 2 天）。
"""
import json, os, re, time, datetime as dt, urllib.request, http.cookiejar, html
from collections import Counter, defaultdict

OUT = 'data/social.json'
BASE = 'https://www.ptt.cc'
TPE = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TPE)
DEEP_DAYS = 7          # 抓推文內容的天數
SOCIAL_DAYS = 45       # 標題層級歷史天數
MAX_PAGES = 260
MAX_ARTICLES = 750

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
op.addheaders = [('User-Agent', 'Mozilla/5.0 (flow-radar research; contact via GitHub yui661133-bot/flow-radar)'), ('Cookie', 'over18=1')]


def get(url, tries=3):
    for i in range(tries):
        try:
            with op.open(url, timeout=25) as r: return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e; time.sleep(2 + 3 * i)
    raise last


SCAM = re.compile(r'(加\s*(賴|line|LINE)|line\s*[:：@]|@[a-z0-9_]{4,}|lin\.ee|line\.me|t\.me/|telegram|飆股群|帶單|老師帶|跟單|報牌|免費(領|送|加入)|保證(獲利|賺)|穩賺|零風險|私訊|私我|加我|投顧|內線|明牌群|bit\.ly|reurl|tinyurl|ppt\.cc/|lihi|飛機群|入群|群組)', re.I)
BULL = re.compile(r'(多單|做多|噴|起飛|漲停|上車|加碼|抄底|all\s*in|歐印|發大財|賺爛|噴爛|買爆|續抱|看多|大漲|紅通通|台積.*1[0-9]00|突破|創高|翻多)', re.I)
BEAR = re.compile(r'(空單|做空|崩|跌停|停損|套牢|被套|斷頭|追繳|畢業|腰斬|韭菜|逃命|出場|看空|大跌|綠油油|慘|哭啊|認賠|賠爛|恐慌|爆量長黑|翻空|股災)', re.I)
HOT = re.compile(r'(all\s*in|歐印|發大財|借錢|房子.*(股|單)|信貸|質押|融資.*(滿|加碼)|不可能跌|穩了|躺著賺)', re.I)
PANIC = re.compile(r'(畢業|斷頭|追繳|賠光|不玩了|砍光|全部出清|認賠殺出|心態崩|股災)', re.I)
YEARS = {str(y) for y in range(1990, 2031)} | {f'{m:02d}{d:02d}' for m in range(1, 13) for d in range(1, 32)} | {str(k * 100) for k in range(10, 100)}
TICK = re.compile(r'(?<![\d.])(\d{4,6})(?![\d.%億萬元張口點])')


def norm(s):
    return re.sub(r'[\s\W_]+', '', s.lower())[:40]


def parse_index(h):
    items = []
    prev = re.search(r'href="(/bbs/Stock/index\d+\.html)"[^>]*>[^<]*上頁', h)
    h = h.split('r-list-sep')[0]  # 置底公告之後的文章不算
    for blk in re.findall(r'<div class="r-ent">(.*?)<div class="mark">', h, re.S):
        a = re.search(r'<a href="(/bbs/Stock/M\.(\d+)\.A\.[0-9A-F]+\.html)">(.*?)</a>', blk, re.S)
        if not a: continue
        nrec = re.search(r'<div class="nrec">(?:<span[^>]*>)?([^<]*)', blk)
        author = re.search(r'<div class="author">([^<]*)', blk)
        n = (nrec.group(1).strip() if nrec else '') or '0'
        n = 100 if n == '爆' else (-int(n[1:]) * 10 if n.startswith('X') and n[1:].isdigit() else (-10 if n == 'XX' else (int(n) if n.isdigit() else 0)))
        items.append({'url': BASE + a.group(1), 'ts': int(a.group(2)), 'title': html.unescape(re.sub('<[^>]+>', '', a.group(3))).strip(),
                      'author': (author.group(1).strip() if author else ''), 'nrec': n})
    return items, (BASE + prev.group(1) if prev else None)


def parse_article(h):
    m = re.search(r'<div id="main-content"[^>]*>(.*?)<span class="f2">※ 發信站', h, re.S)
    body = html.unescape(re.sub('<[^>]+>', '', m.group(1))) if m else ''
    pushes = []
    for tag, uid, txt in re.findall(r'push-tag">\s*([^<]+?)\s*</span>\s*<span class="[^"]*push-userid">\s*([^<]+?)\s*</span>\s*<span class="[^"]*push-content">(.*?)</span>', h, re.S):
        pushes.append((tag.strip(), uid.strip(), html.unescape(re.sub('<[^>]+>', '', txt)).lstrip(':').strip()))
    return body, pushes


def day_of(ts):
    return dt.datetime.fromtimestamp(ts, TPE).date().isoformat()


DIAG = []


def crawl():
    url, posts, pages = BASE + '/bbs/Stock/index.html', [], 0
    oldest = (NOW - dt.timedelta(days=SOCIAL_DAYS)).timestamp()
    while url and pages < MAX_PAGES:
        h = get(url); items, url = parse_index(h); pages += 1
        if pages == 1: DIAG.append(f'首頁 {len(h)} 字、文章 {len(items)}、上頁連結 {"有" if url else "無"}')
        posts += items
        if items and max(i['ts'] for i in items) < oldest: break
        time.sleep(0.4)
    seen = set(); out = []
    for p in posts:
        if p['url'] in seen or p['ts'] < oldest: continue
        seen.add(p['url']); out.append(p)
    return out, pages


def main():
    old = {}
    if os.path.exists(OUT):
        try: old = json.load(open(OUT, encoding='utf-8'))
        except Exception: old = {}
    log = []
    try:
        posts, pages = crawl()
    except Exception as e:
        log.append(f'PTT 讀取失敗：{e}')
        if old: old['log'] = log; old['checked_at'] = NOW.isoformat(timespec='minutes'); json.dump(old, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
        print(log); return
    log.append(f'PTT Stock：{pages} 頁、{len(posts)} 篇（{SOCIAL_DAYS} 天內）')
    ex = Counter()
    days = defaultdict(lambda: {'bull': set(), 'bear': set(), 'posts': 0, 'hot': 0, 'panic': 0, 'push': 0, 'boo': 0, 'tick': Counter(), 'authors': Counter()})
    kept = []
    for p in posts:
        t = p['title']
        if re.match(r'^\[(公告|版務)\]', t) or t.startswith('Fw:') and '公告' in t: ex['公告版務'] += 1; continue
        if SCAM.search(t): ex['詐騙／帶單特徵（標題）'] += 1; continue
        D = days[day_of(p['ts'])]
        D['authors'][p['author']] += 1
        if D['authors'][p['author']] > 3: ex['同帳號當日發文超過 3 篇（只計前 3 篇）'] += 1; continue
        D['posts'] += 1; kept.append(p)
        if BULL.search(t): D['bull'].add(p['author'])
        if BEAR.search(t): D['bear'].add(p['author'])
        if HOT.search(t): D['hot'] += 1
        if PANIC.search(t): D['panic'] += 1
        for c in TICK.findall(t):
            if c not in YEARS and (len(c) == 4 or c.startswith('00')): D['tick'][c] += 1
    # 最近 DEEP_DAYS 天抓推文
    deep_from = (NOW - dt.timedelta(days=DEEP_DAYS)).timestamp(); n_art = 0; deep_days = set()
    deep = [p for p in kept if p['ts'] >= deep_from][:MAX_ARTICLES]
    lines = []
    for p in deep:
        try:
            ah = get(p['url']); body, pushes = parse_article(ah); n_art += 1; time.sleep(0.35)
            if n_art == 1: DIAG.append(f'第一篇 {len(ah)} 字、push-tag {ah.count("push-tag")} 處、解析 {len(pushes)} 則')
        except Exception as e:
            ex['文章讀取失敗'] += 1; continue
        if SCAM.search(body[:3000]): ex['詐騙／帶單特徵（內文）'] += 1; continue
        d = day_of(p['ts']); deep_days.add(d); seen_u = set()
        for tag, uid, txt in pushes:
            if uid in seen_u: continue
            seen_u.add(uid); lines.append((d, tag, uid, txt))
    rep = Counter(norm(x[3]) for x in lines if len(norm(x[3])) >= 4)
    spam = {k for k, c in rep.items() if c >= 3}
    for d, tag, uid, txt in lines:
        if SCAM.search(txt): ex['詐騙／帶單特徵（推文）'] += 1; continue
        if norm(txt) in spam: ex['洗版重複推文（3 帳號以上同句）'] += 1; continue
        D = days[d]
        if tag == '推': D['push'] += 1
        elif tag == '噓': D['boo'] += 1
        if BULL.search(txt): D['bull'].add(uid)
        if BEAR.search(txt): D['bear'].add(uid)
        if HOT.search(txt): D['hot'] += 1
        if PANIC.search(txt): D['panic'] += 1
        for c in TICK.findall(txt):
            if c not in YEARS and (len(c) == 4 or c.startswith('00')): D['tick'][c] += 1
    log += DIAG
    log.append(f'推文：{n_art} 篇文章、{len(lines)} 則（每帳號每篇 1 則），洗版句型 {len(spam)} 種')
    hist = {r['date']: r for r in old.get('days') or []}
    for d, D in days.items():
        b, s = len(D['bull'] - D['bear']), len(D['bear'] - D['bull'])
        tot = b + s
        idx = round(50 + 50 * (b - s) / (tot + 20), 1)  # 加 20 的平滑：樣本少時往 50 靠
        isdeep = d in deep_days or bool(hist.get(d, {}).get('deep'))
        if not isdeep and d not in deep_days: idx = None  # 只有標題的日子樣本太少，不給指數
        if d not in deep_days and hist.get(d, {}).get('deep'): continue  # 已有完整推文資料的舊日子不覆蓋
        hist[d] = {'date': d, 'idx': idx, 'bull': b, 'bear': s, 'posts': D['posts'], 'hot': D['hot'], 'panic': D['panic'],
                   'push': D['push'] if d in deep_days else hist.get(d, {}).get('push'), 'boo': D['boo'] if d in deep_days else hist.get(d, {}).get('boo'),
                   'deep': d in deep_days or bool(hist.get(d, {}).get('deep')), 'top': [c for c, _ in D['tick'].most_common(8)]}
    rows = [hist[k] for k in sorted(hist)][-180:]
    today = rows[-1] if rows else None
    out = {'generated_at': NOW.isoformat(timespec='minutes'), 'checked_at': NOW.isoformat(timespec='minutes'), 'grade': 'B', 'kind': '社群資料',
           'source': 'PTT 股票版（www.ptt.cc/bbs/Stock）', 'days': rows, 'excluded': dict(ex), 'log': log,
           'method': '情緒指數＝50＋50×（偏多帳號數−偏空帳號數）÷（兩者合計＋20）；同帳號一天只算一次，先排除詐騙、帶單與洗版內容',
           'limits': 'PTT 網頁看不到帳號註冊時間，無法直接辨識新帳號；關鍵字判斷可能誤判反諷；只代表 PTT 討論者，不等於全體散戶'}
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(log)); print('excluded', dict(ex)); print('today', today)


if __name__ == '__main__':
    main()
