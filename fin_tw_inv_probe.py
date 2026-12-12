"""#14 第 3 步第 1 次（產業研究員，主控代做 12/12）：探測台股季報存貨明細（原料／在製品／製成品）的免費官方來源。
本機連不到公開資訊觀測站，由 Actions（finprobe.yml）執行，結果寫 data/fin/tw_inv_probe.json，只記錄可行性，不產生任何數值資料。
候選：
 A. 公開資訊觀測站 t164sb01 IFRS 財報 HTML（單一公司單季）：找「原料」「在製品」「製成品」「存貨」字樣
 B. 公開資訊觀測站 XBRL 全市場季檔 tifrs-YYYYQn.zip（HEAD 看是否可下載與大小）
 C. 證交所 OpenAPI 資產負債表（t187ap07_L_ci）：只有存貨總額時記為「只有總額」"""
import json, re, datetime as dt, urllib.request, ssl

TZ = dt.timezone(dt.timedelta(hours=8))
UA = {'User-Agent': 'Mozilla/5.0 (flow-radar research; +https://github.com/yui661133-bot/flow-radar)'}


def fetch(url, method='GET', n=400000):
    req = urllib.request.Request(url, headers=UA, method=method)
    with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
        return r.status, dict(r.headers), (r.read(n) if method == 'GET' else b'')


def main():
    out = {'generated_at': dt.datetime.now(TZ).isoformat(timespec='minutes'), 'tests': []}
    def rec(name, url, f):
        try: out['tests'].append({'name': name, 'url': url, **f(url)})
        except Exception as e: out['tests'].append({'name': name, 'url': url, 'ok': False, 'error': str(e)[:200]})
    def a(url):
        st, h, b = fetch(url); t = b.decode('utf-8', 'replace')
        if 'charset=big5' in t.lower()[:3000] or '�' in t[:2000]: t = b.decode('big5', 'replace')
        hits = {k: len(re.findall(k, t)) for k in ('存貨', '原料', '在製品', '製成品', '商品存貨')}
        snip = [m.group(0) for m in re.finditer(r'.{0,30}(在製品|製成品).{0,60}', t)][:6]
        return {'ok': st == 200 and hits['存貨'] > 0, 'status': st, 'bytes': len(b), 'hits': hits, 'snippets': snip}
    for host in ('mopsov.twse.com.tw', 'mops.twse.com.tw'):  # 第 2 次：舊版觀測站搬到 mopsov
        rec(f'A2 {host} t164sb01 2330 2025Q3', f'https://{host}/server-java/t164sb01?step=1&CO_ID=2330&SYEAR=2025&SSEASON=3&REPORT_ID=C', a)
    def z(url):
        st, h, bb = fetch(url, n=2000); return {'ok': st == 200 and bb[:2] == b'PK', 'status': st, 'is_zip': bb[:2] == b'PK', 'head': bb[:120].decode('utf-8', 'replace')}
    rec('B2 mopsov XBRL zip 2025Q3', 'https://mopsov.twse.com.tw/server-java/FileDownLoad?step=9&fileName=tifrs-2025Q3.zip&filePath=/home/html/nas/ifrs/2025/', z)
    rec('B3 mops XBRL zip 2025Q3（讀檔頭）', 'https://mops.twse.com.tw/server-java/FileDownLoad?step=9&fileName=tifrs-2025Q3.zip&filePath=/home/html/nas/ifrs/2025/', z)
    for y, q in ((2025, 3),):
        rec(f'A t164sb01 2330 {y}Q{q}', f'https://mops.twse.com.tw/server-java/t164sb01?step=1&CO_ID=2330&SYEAR={y}&SSEASON={q}&REPORT_ID=C', a)
    def b(url):
        st, h, _ = fetch(url, 'HEAD'); return {'ok': st == 200, 'status': st, 'length': h.get('Content-Length'), 'type': h.get('Content-Type')}
    for y, q in ((2024, 4),):
        rec(f'B XBRL zip {y}Q{q}', f'https://mops.twse.com.tw/server-java/FileDownLoad?step=9&fileName=tifrs-{y}Q{q}.zip&filePath=/home/html/nas/ifrs/{y}/', b)
    def c(url):
        st, h, bb = fetch(url, n=3000000); J = json.loads(bb.decode('utf-8'))
        keys = list(J[0].keys()) if J else []
        return {'ok': st == 200 and bool(J), 'status': st, 'rows': len(J), 'inventory_keys': [k for k in keys if '存貨' in k], 'n_keys': len(keys)}
    rec('C OpenAPI 資產負債表 一般業', 'https://openapi.twse.com.tw/v1/opendata/t187ap07_L_ci', c)
    # 第 3 次（12/12）：mopsov XBRL 全市場季檔可下載（PK 檔頭）→ 下載 2025Q3，看 2330 檔內存貨相關標籤（只記標籤名稱與筆數，不寫數值資料）
    try:
        import zipfile, io
        req = urllib.request.Request('https://mopsov.twse.com.tw/server-java/FileDownLoad?step=9&fileName=tifrs-2025Q3.zip&filePath=/home/html/nas/ifrs/2025/', headers=UA)
        with urllib.request.urlopen(req, timeout=300, context=ssl.create_default_context()) as r: zb = r.read()
        Z = zipfile.ZipFile(io.BytesIO(zb)); names = Z.namelist()
        tsmc = [n for n in names if '-2330-' in n]
        info = {'name': 'D XBRL 2025Q3 內容', 'ok': bool(tsmc), 'zip_mb': round(len(zb) / 1e6, 1), 'files': len(names), 'sample_names': names[:5], 'tsmc_files': tsmc}
        if tsmc:
            t = Z.read(tsmc[0]).decode('utf-8', 'replace')
            tags = re.findall(r'name="([^"]+)"', t)
            inv = sorted({x for x in tags if re.search(r'Inventor|RawMaterial|WorkInProgress|FinishedGoods|Merchandise|Supplies', x)})
            info['inventory_tags'] = inv[:40]
            info['n_tags'] = len(set(tags))
            info['zh_hits'] = {k: t.count(k) for k in ('原料', '在製品', '製成品', '存貨')}
        out['tests'].append(info)
    except Exception as e:
        out['tests'].append({'name': 'D XBRL 2025Q3 內容', 'ok': False, 'error': str(e)[:200]})
    json.dump(out, open('data/fin/tw_inv_probe.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False)[:1500])


if __name__ == '__main__':
    main()
