"""taiex_hist 回歸測試（第 8 輪稽核第 15 頁）"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import taiex_hist as T

def mk(dates, row=(100.0, 101.0, 99.0, 100.5, 1000.0)):
    return {d: list(row) for d in dates}

def test_calendar_denominator_independent():
    # 22 個應有交易日（其他來源）只取得 18 日 → 完整度 81.8%，不得標記完整
    cal = {f'2026-03-{i:02d}' for i in range(1, 23)}
    got = sorted(cal)[:18]
    m = T.assess('2026-03', mk(got), {'FMTQIK': set(got), 'MI_INDEX': cal}, True, [])
    assert m['td'] == 22 and m['coverage'] == 81.8 and not m['ok_close'] and not m['ok']
    assert len(m['missing']) == 4 and 'FMTQIK' in m['src_disagree']

def test_ohlc_high_missing_is_incomplete():
    rows = mk(['2026-03-02']); rows['2026-03-02'][1] = None
    m = T.assess('2026-03', rows, {'FMTQIK': {'2026-03-02'}}, True, [])
    assert m['ok_close'] and not m['ok_ohlc'] and m['bad_ohlc'] == ['2026-03-02']

def test_ohlc_inconsistent_range():
    assert not T.ohlc_valid([100, 99, 98, 100.5, 10])   # 高 < 收
    assert not T.ohlc_valid([100, 102, 100.2, 101, 10])  # 低 > 開
    assert not T.ohlc_valid([100, 102, 99, 101, None])   # 缺成交金額
    assert T.ohlc_valid([100, 102, 99, 101, 10])

def test_stat_failure_not_usable():
    assert not T.ohlc_schema_ok({'stat': '很抱歉，沒有符合條件的資料!', 'fields': ['日期', '開盤指數', '最高指數', '最低指數', '收盤指數']})
    assert not T.ohlc_schema_ok({'stat': 'OK', 'fields': ['日期', '收盤指數']})
    assert T.ohlc_schema_ok({'stat': 'OK', 'fields': ['日期', '開盤指數', '最高指數', '最低指數', '收盤指數']})

def test_complete_month_ok():
    cal = {'2026-03-02', '2026-03-03'}
    m = T.assess('2026-03', mk(cal), {'FMTQIK': cal, 'MI_5MINS_HIST': cal, 'MI_INDEX': cal}, True, [])
    assert m['ok'] and m['coverage'] == 100.0

def test_recent_month_never_final():
    cal = {'2026-12-01'}
    assert not T.assess('2026-12', mk(cal), {'FMTQIK': cal}, True, [], recent=True)['ok']
