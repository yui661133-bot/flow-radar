"""#14 第 3 步（產業研究員，主控代做 12/12）：台股存貨總額季序列（2019Q1 起）。
來源：公開資訊觀測站 XBRL 全市場季檔 mopsov.twse.com.tw tifrs-YYYYQn.zip（官方 A 級，免金鑰）。
探測結果（data/fin/tw_inv_probe.json）：XBRL 只標記存貨總額 ifrs-full:Inventories，原料／在製品／製成品只在附註 PDF，不估算。
- 每家取「期末日＝該季季底、且沒有維度（segment）」的 Inventories 數值；scale 換算後存千元（與月營收同單位）
- 每季快取 data/fin/tw_inv_q/YYYYQn.json {代號: 千元}，已抓的季不重抓（最近 2 季每次重抓，補晚申報）；FIN_MINUTES 控制時間
- 全部季別處理完組成 data/fin/tw_inv/<代號>.json {code,q:[[YYYYQn,千元]]} 與 data/fin/tw_inv_status.json（含 2330 自我檢查樣本）
缺值為 null／不寫入，不補 0。"""
import json, os, re, io, time, glob, zipfile, ssl, datetime as dt, urllib.request

TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
D = 'data/fin/tw_inv_q'
LIMIT = float(os.environ.get('FIN_MINUTES', '38')) * 60
T0 = time.time()
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar research; +https://github.com/yui661133-bot/flow-radar)'}
QEND = {1: '03-31', 2: '06-30', 3: '09-30', 4: '12-31'}
CTX = re.compile(r'<xbrli:context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</xbrli:context>', re.S | re.I)
FACT = re.compile(r'<ix:nonFraction\b([^>]*\bname="ifrs-full:Inventories"[^>]*)>(.*?)</ix:nonFraction>', re.S | re.I)
ATTR = re.compile(r'(\w+)="([^"]*)"')
CODE = re.compile(r'-(\w{4,6})-(\d{4})Q(\d)\.html$')


def parse(html, end):
    """回傳存貨總額（千元）或 None：只取 instant＝end 且無 segment 的 context"""
    ok = set()
    for cid, body in CTX.findall(html):
        if 'segment' in body or 'scenario' in body: continue
        m = re.search(r'<xbrli:instant>\s*([\d-]+)\s*</xbrli:instant>', body)
        if m and m.group(1) == end: ok.add(cid)
    for attrs, txt in FACT.findall(html):
        a = dict(ATTR.findall(attrs))
        if a.get('contextRef') not in ok: continue
        t = re.sub(r'<[^>]+>', '', txt).replace(',', '').strip()
        if not re.fullmatch(r'\d+(\.\d+)?', t): continue
        v = float(t) * 10 ** int(a.get('scale', '0') or 0)
        if a.get('sign') == '-': v = -v
        return round(v / 1000)
    return None


def quarter(y, q):
    url = f'https://mopsov.twse.com.tw/server-java/FileDownLoad?step=9&fileName=tifrs-{y}Q{q}.zip&filePath=/home/html/nas/ifrs/{y}/'
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600, context=ssl.create_default_context()) as r: b = r.read()
    if b[:2] != b'PK': raise RuntimeError('不是 zip（尚未公布或網址變更）')
    Z, end, out = zipfile.ZipFile(io.BytesIO(b)), f'{y}-{QEND[q]}', {}
    for n in Z.namelist():
        m = CODE.search(n)
        if not m: continue
        v = parse(Z.read(n).decode('utf-8', 'replace'), end)
        if v is not None: out[m.group(1)] = v
    return out


def build():
    per = {}
    for f in sorted(glob.glob(f'{D}/*.json')):
        k = os.path.basename(f)[:6]
        for code, v in json.load(open(f)).items(): per.setdefault(code, []).append([k, v])
    os.makedirs('data/fin/tw_inv', exist_ok=True)
    for code, q in per.items():
        json.dump({'code': code, 'unit': '千元', 'q': q, 'source': '公開資訊觀測站 XBRL 季報 ifrs-full:Inventories（存貨總額，期末餘額）'},
                  open(f'data/fin/tw_inv/{code}.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    return len(per), per.get('2330', [])[-6:]


def main():
    os.makedirs(D, exist_ok=True)
    fp = 'data/fin/tw_inv_status.json'
    fail = json.load(open(fp)).get('fail', {}) if os.path.exists(fp) else {}
    qs, st = [], []
    for y in range(2019, NOW.year + 1):
        for q in range(1, 5):
            if dt.date(y, int(QEND[q][:2]), int(QEND[q][3:])) < NOW.date(): qs.append((y, q))
    recent = qs[-2:]
    for y, q in qs:
        k, f = f'{y}Q{q}', f'{D}/{y}Q{q}.json'
        if os.path.exists(f) and (y, q) not in recent: continue
        if fail.get(k, 0) >= 3 and (y, q) not in recent: continue
        if time.time() - T0 > LIMIT: st.append('本輪時間到，下輪接續'); break
        try:
            got = quarter(y, q)
            if got: json.dump(got, open(f, 'w'), separators=(',', ':')); st.append(f'{k}：{len(got)} 家'); fail.pop(k, None)
            else: fail[k] = fail.get(k, 0) + 1; st.append(f'{k}：0 家')
        except Exception as e:
            fail[k] = fail.get(k, 0) + 1; st.append(f'{k}：{str(e)[:80]}')
    done = len(glob.glob(f'{D}/*.json'))
    complete = all(os.path.exists(f'{D}/{y}Q{q}.json') or fail.get(f'{y}Q{q}', 0) >= 3 or (y, q) in recent for y, q in qs)
    n, chk = build() if done else (0, [])
    json.dump({'generated_at': NOW.isoformat(timespec='minutes'), 'quarters': len(qs), 'quarters_done': done, 'complete': complete,
               'companies': n, 'check_2330': chk, 'fail': fail, 'status': st[-40:]}, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(done, complete, n, chk, st[:6])


if __name__ == '__main__':
    main()
