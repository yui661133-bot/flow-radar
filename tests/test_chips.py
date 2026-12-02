"""資金星盤 籌碼模組驗收測試（python -m pytest tests 或 python tests/test_chips.py）"""
import sys, os, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import chips

def _cal(n=22):
    d, out = dt.date(2026, 6, 1), []
    while len(out) < n:
        if d.weekday() < 5: out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out

def test_T01_all_sources_missing_counts():
    cal = _cal(22)
    D = {d: {'tx_f': [1, 2, -1], 'big': [1, 2, 3, 4, 5]} for d in cal[4:]}  # 前 4 日所有來源皆缺
    m = chips.coverage(D, 2026, 6, set(), None, cal)
    h, e = m['coverage']['tx_f']
    assert (h, e) == (18, 22) and round(h / e * 100, 1) == 81.8
    assert len(m['all_sources_missing']) == 4 and not chips.complete(m)

def test_T01b_no_calendar_never_complete():
    D = {d: {'tx_f': [1, 2, -1]} for d in _cal(22)}
    m = chips.coverage(D, 2026, 6, set(), None, None)
    assert m['calendar_src'] == 'union_fallback' and not chips.complete(m)

def test_T02_partial_institutions_no_proxy():
    v = {'_mtx': {'外資': [10, 5], '投信': [3, 1], 'OI': 1000}}
    # 模擬 month() 的計算段
    o = v['_mtx']; got = [w for w in chips.WHO if w in o]
    inst = sum(o[w][0] - o[w][1] for w in chips.WHO) if len(got) == 3 else None
    assert inst is None

def test_T03_option_net_null():
    assert chips.sub(None, 5) is None and chips.sub(5, None) is None and chips.sub(0, 0) == 0

def test_placeholder_zero_rows_dropped():
    v = {'tx_f': [0, 0, 0], 'tx_t': [0, 0, 0], 'tx_d': [0, 0, 0], 'opt_f': {'c': [0, 0, 0, 0]}}
    chips.drop_placeholders(v)
    assert 'tx_f' not in v and 'opt_f' not in v and not chips.has_data(v)

def test_T13_merge_keeps_old_valid():
    old = {'tx_f': [1, 2, -1], 'pc': [100, 90]}
    new = {'tx_f': None, 'pc': [None, 95]}
    out = chips.merge(old, new)
    assert out['tx_f'] == [1, 2, -1] and out['pc'] == [100, 95]

def test_T10_cost_model_math():
    d = {'2026-01-01': {'tx_f': [0, 0, -100], 'tx_px': 100}, '2026-01-02': {'tx_f': [0, 0, -150], 'tx_px': 110},
         '2026-01-03': {'tx_f': [0, 0, -50], 'tx_px': 90}}
    r, rolls, gaps = chips.carrying_cost(d)
    assert r['2026-01-02'][0] == 103.33 and r['2026-01-02'][4] == -20.0
    assert r['2026-01-03'][5] == 26.67

if __name__ == '__main__':
    for k, f in list(globals().items()):
        if k.startswith('test_'): f(); print('PASS', k)
