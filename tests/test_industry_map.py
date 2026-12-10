"""產業別快取測試：抓取失敗時沿用快取，不把整個市場歸為「其他」"""
import sys, os, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import flows

TWSE = [{'公司代號': f'{1000 + i}', '產業別': '24'} for i in range(600)]
TPEX = [{'SecuritiesCompanyCode': f'{6000 + i}', 'SecuritiesIndustryCode': '28'} for i in range(450)]


def _run(fake, cache=None):
    with tempfile.TemporaryDirectory() as tmp:
        path = f'{tmp}/industry_map.json'
        if cache is not None: json.dump(cache, open(path, 'w'))
        old_j, old_p = flows.jget, flows.IMAP_CACHE
        flows.jget, flows.IMAP_CACHE = fake, path
        flows.LOG.clear()
        try:
            m = flows.company_map()
            saved = json.load(open(path)) if os.path.exists(path) else None
        finally:
            flows.jget, flows.IMAP_CACHE = old_j, old_p
        return m, saved, list(flows.LOG)


def test_both_ok_writes_cache():
    m, saved, log = _run(lambda u: TWSE if 'twse' in u else TPEX)
    assert m['1000'] == '半導體' and m['6000'] == '電子零組件' and not log
    assert len(saved['twse']['map']) == 600 and len(saved['tpex']['map']) == 450


def test_tpex_timeout_uses_cache():
    def fake(u):
        if 'tpex' in u: raise TimeoutError('The read operation timed out')
        return TWSE
    cache = {'tpex': {'generated_at': '2026-12-09T18:40+08:00', 'map': {'6000': '電子零組件'}}}
    m, saved, log = _run(fake, cache)
    assert m['6000'] == '電子零組件' and '改用快取' in log[0]
    assert saved['tpex'] == cache['tpex'] and len(saved['twse']['map']) == 600


def test_partial_response_rejected():
    m, saved, log = _run(lambda u: TWSE[:10] if 'twse' in u else TPEX)
    assert '1000' not in m and '只取得 10 檔' in log[0] and '無快取' in log[0]


def test_no_cache_no_crash():
    def boom(u): raise OSError('down')
    m, saved, log = _run(boom)
    assert m == {} and saved is None and len(log) == 2
