"""cb_hikes.py 計次邏輯測試（測試用小型樣本，不寫入 data/）"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cb_hikes as C

CSV = '''FREQ:Frequency,REF_AREA:Reference area,TIME_PERIOD:Time period,OBS_VALUE:Value
D:Daily,US:United States,2025-12-31,4.0
D:Daily,US:United States,2026-01-15,4.25
D:Daily,US:United States,2026-01-20,4.25
D:Daily,US:United States,2026-03-01,4.5
D:Daily,US:United States,2026-05-01,4.25
M:Monthly,US:United States,2026-01,4.25
M:Monthly,GB:United Kingdom,2025-12,3.75
M:Monthly,GB:United Kingdom,2026-01,4.0
M:Monthly,GB:United Kingdom,2026-02,4.0
M:Monthly,GB:United Kingdom,2026-03,4.0
M:Monthly,GB:United Kingdom,2026-04,4.0
M:Monthly,GB:United Kingdom,2026-05,4.0
M:Monthly,GB:United Kingdom,2026-06,4.0
'''

def test_count():
    C.START = '2025-12'
    rows, names = C.parse_csv(CSV)
    assert names['US'] == 'United States'
    r = C.build(rows, names)
    S = {x[0]: x for x in r['series']}
    assert r['banks']['US']['freq'] == 'D' and r['banks']['GB']['freq'] == 'M'
    assert S['2026-01'][1] == 2          # US +GB 各一次升息（月底對月底）
    assert S['2026-03'][1] == 1
    assert S['2026-05'][2] == 1          # US 降息
    assert S['2026-02'][5] == 1          # 2 月只有 GB 有資料（US 日資料 2 月無觀察值）
    assert S['2026-05'][3] == 3 and S['2026-05'][4] == 1   # 2025-12～2026-05 合計
    assert S['2026-04'][3] is None       # 不足 6 個月不算滾動
    assert r['recent_moves'][0]['d'] == '2026-05-01'

def test_noisy():
    C.START = '2025-12'
    rows = [('D', 'AR', f'2026-01-{d:02d}', 30 + (d % 2)) for d in range(1, 20)] + [('D', 'AR', '2025-12-31', 29.0), ('D', 'AR', '2026-02-02', 35.0)]
    r = C.build(rows, {'AR': 'Argentina'})
    S = {x[0]: x for x in r['series']}
    assert S['2026-01'][1] == 0 and S['2026-02'][1] == 1   # 1 月日跳動不計；2 月月底對 1 月月底升

if __name__ == '__main__':
    test_count(); test_noisy(); print('ok')
