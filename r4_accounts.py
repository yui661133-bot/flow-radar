"""R4 第三版第 1～2 步：探測證交所「投資人開戶人數變動統計表」「投資人開戶數年齡分布統計表」
「定期定額交易戶數統計排行月報表」的官方下載位置（AI 應用與自動化工程師；主控代做 2026-12-12）

本機連不到證交所，由 Actions（r4acc.yml）執行。這一步只探測、不產生任何數值：
- 依序試幾個候選網址（統計報表清單頁與其 JSON 介面），記錄 HTTP 狀態、內容類型、前 800 字；
- 從回應中找出 .xls/.xlsx/.csv/.ods/.pdf 檔案連結，下載最新 3 個原檔到 data/r4/raw/（不改內容）；
- 結果寫 data/r4/accounts_probe.json，下一輪由主控依實際格式寫解析程式。
不估算、不補值；全部失敗時 status 寫明原因，R4 該項維持「資料不足」。
"""
import json, os, re, time, urllib.error, urllib.parse, urllib.request, datetime as dt

TZ = dt.timezone(dt.timedelta(hours=8))
OUT = 'data/r4/accounts_probe.json'
RAW = 'data/r4/raw'
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar R4 probe)', 'Accept': '*/*'}
BASES = ['https://www.twse.com.tw']
# subType 264＝年齡分布（月）、265＝開戶人數變動（月）、261＝經紀商開戶統計（年）；定期定額排行的 subType 未知，靠清單頁找
PATHS = []
for st in ('265', '264', '261'):
    for t in ('02', '07'):
        PATHS += [f'/rwd/zh/statistics/statisticsList?type={t}&subType={st}&response=json',
                  f'/zh/statistics/statisticsList?type={t}&subType={st}']
PATHS += ['/rwd/zh/statistics/index/02?response=json', '/zh/statistics/index/02',
          '/rwd/zh/statistics/index/07?response=json', '/zh/statistics/index/07',
          '/zh/products/broker/dca', '/zh/ReportIndex/reportIndex?keyword=%E9%96%8B%E6%88%B6&response=json',
          '/zh/ReportIndex/reportIndex?keyword=%E5%AE%9A%E6%9C%9F%E5%AE%9A%E9%A1%8D&response=json']
EXT = re.compile(r'''["'(]([^"'()\s]+?\.(?:xlsx?|csv|ods|pdf))["')]''', re.I)


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as f:
        return f.status, f.headers.get('Content-Type', ''), f.read()


def main():
    os.makedirs(RAW, exist_ok=True)
    res, links, ids, apis = [], [], [], []
    for b in BASES:
        for p in PATHS:
            u = b + p
            r = {'url': u}
            try:
                s, ct, body = get(u)
                txt = body.decode('utf-8', 'replace')
                r.update(status=s, type=ct, bytes=len(body), head=txt[:800])
                for m in EXT.findall(txt):
                    full = urllib.parse.urljoin(u, m.replace('\\/', '/'))
                    if full not in links: links.append(full)
                kw = [k for k in ('開戶', '定期定額', '年齡') if k in txt]
                r['keywords'] = kw
                if kw:  # 第 2 輪：有關鍵字的回應存全文，供下輪找頁面內的資料介面與報表 Id
                    fn = re.sub(r'[^\w]', '_', p)[:90] + '.txt'
                    open(os.path.join(RAW, fn), 'w').write(txt); r['saved'] = fn
                    try:
                        for row in json.loads(txt).get('data', []):
                            if any(k in ''.join(map(str, row)) for k in ('開戶', '定期定額')): ids.append(row)
                    except ValueError:
                        for m in re.findall(r'''["']((?:/rwd)?/[\w/]*(?:statistics|staticFiles)[^"'\s]*)["']''', txt):
                            if m not in apis: apis.append(m)
            except urllib.error.HTTPError as e:
                r.update(status=e.code, error=str(e))
            except Exception as e:  # 連線失敗也記錄
                r.update(status=None, error=repr(e)[:200])
            res.append(r)
            time.sleep(2)
    # 第 2 輪：用報表 Id 試清單介面（格式未知，逐一試，只記錄不解析）
    for row in ids[:6]:
        rid = str(row[-1])
        for f in (f'/rwd/zh/statistics/statisticsList?type=02&subType={rid}&response=json',
                  f'/rwd/zh/statistics/list?subType={rid}&response=json',
                  f'/rwd/zh/statistics/{rid}?response=json'):
            u = BASES[0] + f; r = {'url': u, 'report': row[0]}
            try:
                s, ct, body = get(u); txt = body.decode('utf-8', 'replace')
                r.update(status=s, bytes=len(body), head=txt[:600])
                for m in EXT.findall(txt):
                    full = urllib.parse.urljoin(u, m.replace('\\/', '/'))
                    if full not in links: links.append(full)
            except Exception as e:
                r.update(status=None, error=repr(e)[:200])
            res.append(r); time.sleep(2)
    got = []
    rel = [l for l in links if any(k in urllib.parse.unquote(l) for k in ('開戶', '定期', 'account', 'dca', '264', '265'))] or links
    for l in rel[:3]:
        try:
            s, ct, body = get(l)
            name = re.sub(r'[^\w.\-]', '_', urllib.parse.unquote(l.rsplit('/', 1)[-1]))[-80:]
            open(os.path.join(RAW, name), 'wb').write(body)
            got.append({'url': l, 'file': name, 'bytes': len(body), 'type': ct})
        except Exception as e:
            got.append({'url': l, 'error': repr(e)[:200]})
        time.sleep(2)
    ok = any(r.get('status') == 200 and r.get('keywords') for r in res)
    out = {'as_of': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'source': '證交所統計報表（探測）',
           'status': 'ok' if ok else '全部候選網址無可用內容，R4 開戶數維持資料不足',
           'reports': ids, 'page_apis': apis[:60], 'probes': res, 'links': links[:60], 'downloaded': got}
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print(out['status'], len(links), 'links', len(got), 'downloaded')


if __name__ == '__main__':
    main()
