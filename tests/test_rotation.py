"""族群輪動驗收測試（python -m pytest tests/test_rotation.py）"""
import sys, os, json, datetime as dt, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rotation as R

NOW = dt.datetime(2026, 12, 10, 19, 0, tzinfo=R.TZ)


def _dates(n=20):
    d, out = dt.date(2026, 12, 10), []
    while len(out) < n:
        if d.weekday() < 5: out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out  # 新到舊


def _ind(name, daily, t=None, d=None, n=10, n_otc=0):
    t = t or [0.0] * 20; d = d or [0.0] * 20
    def s(a, w): return None if None in a[:w] else round(sum(a[:w]), 2)
    g = {'ind': name, 'n': n, 'n_otc': n_otc, 'daily': daily, 'tdaily': t, 'ddaily': d,
         'n_ok': {'f5': n, 'f20': n}}
    for k, a in (('f', daily), ('t', t), ('d', d)):
        g[f'{k}5'], g[f'{k}20'] = s(a, 5), s(a, 20)
    return g


def _flows(inds, log=None):
    return {'foreign': {'dates': _dates(), 'industries': inds, 'scope': '上市＋上櫃'}, 'log': log or []}


def test_quadrants():
    assert R.quadrant(1, 1) == '漲潮' and R.quadrant(1, -1) == '輪動'
    assert R.quadrant(-1, 1) == '觀望' and R.quadrant(-1, -1) == '退潮'
    assert R.quadrant(0, 1) == '邊界' and R.quadrant(None, 1) == '資料不足'


def test_hand_calc_x_y_area():
    # 近 5 日每天 +2，之前 15 天每天 -1（三法人合計，外資 1.5＋投信 0.5）
    f = [1.5] * 5 + [-1.0] * 15; t = [0.5] * 5 + [0.0] * 15
    out = R.build(_flows([_ind('半導體', f, t)]), {}, NOW, [])
    s = out['sectors'][0]
    assert s['all']['x'] == 10.0                     # 2×5
    assert s['all']['y'] == round(10 / 5 - (10 - 15) / 20, 2) == 2.25
    assert s['all']['q'] == '漲潮'
    assert s['area'] == 25.0                          # 2×5 + 1×15
    assert s['streak'] == 5
    assert s['f']['x'] == 7.5 and s['t']['x'] == 2.5


def test_missing_day_gives_null_not_zero():
    f = [1.0] * 20; f[2] = None
    out = R.build(_flows([_ind('航運', f)]), {}, NOW, [])
    s = out['sectors'][0]
    assert s['all']['x'] is None and s['all']['q'] == '資料不足'
    assert s['area'] is None and s['streak'] == 2


def test_etf_excluded_and_other_dropped_when_map_failed():
    inds = [_ind('ETF', [1.0] * 20), _ind('其他', [1.0] * 20, n=1008, n_otc=899), _ind('水泥', [1.0] * 20)]
    st = []
    out = R.build(_flows(inds, ['上櫃產業對照失敗：The read operation timed out']), {}, NOW, st)
    assert [s['ind'] for s in out['sectors']] == ['水泥']
    assert any('不列入' in x for x in st)


def test_other_kept_when_cache_used():
    inds = [_ind('其他', [1.0] * 20)]
    out = R.build(_flows(inds, ['上櫃產業對照失敗：timeout；改用快取（2026-12-09T18:40+08:00）']), {}, NOW, [])
    assert [s['ind'] for s in out['sectors']] == ['其他']


def test_concentration_and_breadth():
    pct, br, top, n = R.concentration({'2330': -600.0, '2303': 50.0, '2454': 150.0, '3711': None})
    assert top == '2330' and n == 3 and pct == 75.0 and br == round(2 / 3 * 100, 1)
    assert R.concentration({}) == (None, None, None, 0)


def test_stock_f5_skips_incomplete_and_etf():
    dates = _dates(5)
    with tempfile.TemporaryDirectory() as tmp:
        old = R.T86; R.T86 = tmp
        try:
            for i, d in enumerate(dates):
                day = {'twse': {'2330': ['台積電', 1000.0, 0.0, 0.0, 100.0], '0050': ['元大台灣50', 1.0, 0, 0, 1.0]},
                       'tpex': {}}
                if i != 3: day['twse']['2303'] = ['聯電', 1e6, 0.0, 0.0, 50.0]  # 第 4 天缺 → 不列入
                json.dump(day, open(f'{tmp}/{d}.json', 'w'))
            per = R.stock_f5(dates, {'2330': '半導體', '2303': '半導體', '0050': '半導體'})
        finally:
            R.T86 = old
    assert per == {'半導體': {'2330': round(5 * 1000 * 100 / 1e8, 2)}}


def test_rerun_identical_except_generated_at():
    inds = [_ind('水泥', [1.0, -2.0] * 10), _ind('鋼鐵', [0.5] * 20)]
    a = R.build(_flows(inds), {}, NOW, []); b = R.build(_flows(inds), {}, NOW + dt.timedelta(hours=1), [])
    a.pop('generated_at'); b.pop('generated_at')
    assert a == b


def test_too_few_days():
    fl = _flows([_ind('水泥', [1.0] * 20)]); fl['foreign']['dates'] = _dates(10)
    st = []
    assert R.build(fl, {}, NOW, st) is None and '不足' in st[0]


if __name__ == '__main__':
    for k, v in list(globals().items()):
        if k.startswith('test_'): v(); print('ok', k)
