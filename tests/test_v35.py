"""v35：期間加總不把缺值當 0、交易日曆解析、排程判斷"""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import flows, calendar_tw, sched_check as S


def test_ssum_strict():
    assert flows.ssum([1.0, 2.0, 3.0]) == 6.0
    assert flows.ssum([1.0, None, 3.0]) is None      # 缺任一天 → 不提供期間合計
    assert flows.ssum([]) is None


def test_calendar_parse():
    rows = [{'Name': '中華民國開國紀念日', 'Date': '1160101', 'Weekday': '五', 'Description': '依規定放假1日。'},
            {'Name': '農曆春節前最後交易日', 'Date': '1160211', 'Weekday': '三', 'Description': ''},
            {'Name': '市場無交易，僅辦理結算交割作業', 'Date': '2027/02/12', 'Weekday': '四', 'Description': ''}]
    hol, trade = calendar_tw.parse(rows)
    assert set(hol) == {'2027-01-01', '2027-02-12'} and set(trade) == {'2027-02-11'}


def test_sched_decisions():
    T = S.TPE; hol = {'2026-12-25'}
    mon = dt.datetime(2026, 12, 7, 19, 0, tzinfo=T)
    assert S.expected(mon, hol) == dt.date(2026, 12, 7)
    assert S.decide(mon, dt.date(2026, 12, 4), mon - dt.timedelta(hours=10), False, False, hol)[0] == 1
    assert S.decide(mon, dt.date(2026, 12, 4), mon - dt.timedelta(minutes=20), False, False, hol)[0] == 0   # 剛跑完，等下一時段
    assert S.decide(mon, dt.date(2026, 12, 4), mon - dt.timedelta(hours=10), True, False, hol)[0] == 0      # 執行中不重複派送
    xmas = dt.datetime(2026, 12, 25, 19, 0, tzinfo=T)
    assert S.expected(xmas, hol) == dt.date(2026, 12, 24)
    assert S.decide(xmas, dt.date(2026, 12, 24), xmas - dt.timedelta(hours=2), False, False, hol)[0] == 0
    sat = dt.datetime(2026, 12, 5, 8, 0, tzinfo=T)
    assert S.decide(sat, dt.date(2026, 12, 4), sat - dt.timedelta(hours=13), False, False, hol)[0] == 1        # 超過 12 小時：更新美股／總經
