"""英文→繁體中文機器翻譯（含快取 data/tr_cache.json）。
主要：Google 翻譯公開端點（translate.googleapis.com, client=gtx，免金鑰、非正式 API）；失敗時改用 MyMemory 免費 API。
翻譯結果僅供閱讀參考，原文保留。"""
import json, os, re, time, hashlib, urllib.parse, urllib.request
CACHE = 'data/tr_cache.json'; UA = {'User-Agent': 'Mozilla/5.0 (flow-radar translate)'}
_c = None; STATS = {'hit': 0, 'new': 0, 'fail': 0}

def _load():
    global _c
    if _c is None:
        try: _c = json.load(open(CACHE, encoding='utf-8'))
        except Exception: _c = {}
    return _c

def save():
    c = _load()
    if len(c) > 6000:  # 只留最近 6000 筆
        c = dict(list(c.items())[-6000:])
    json.dump(c, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

def needs(s):
    """含英文字母且幾乎沒有中文才翻"""
    if not s: return False
    cjk = sum(1 for ch in s if '一' <= ch <= '鿿')
    return cjk < 2 and len(re.findall(r'[A-Za-z]', s)) >= 6

def _get(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))

def _gtx(s):
    j = _get('https://translate.googleapis.com/translate_a/single?' + urllib.parse.urlencode({'client': 'gtx', 'sl': 'auto', 'tl': 'zh-TW', 'dt': 't', 'q': s}))
    return ''.join(p[0] for p in j[0] if p and p[0]).strip()

def _mymemory(s):
    j = _get('https://api.mymemory.translated.net/get?' + urllib.parse.urlencode({'q': s[:480], 'langpair': 'en|zh-TW'}))
    t = (j.get('responseData') or {}).get('translatedText') or ''
    return '' if 'MYMEMORY WARNING' in t.upper() else t.strip()

def zh(s, budget=None):
    """回傳中文翻譯；失敗回傳 None（不以原文冒充譯文）"""
    if not needs(s): return None
    c = _load(); k = hashlib.md5(s.encode('utf-8')).hexdigest()[:16]
    if k in c: STATS['hit'] += 1; return c[k]
    if budget is not None and STATS['new'] >= budget: return None
    for f in (_gtx, _mymemory):
        try:
            t = f(s)
            if t and t != s:
                c[k] = t; STATS['new'] += 1; time.sleep(0.15); return t
        except Exception:
            time.sleep(0.5)
    STATS['fail'] += 1; return None
