"""v37 P0：資料真實性修正的回歸測試（只測本機可執行的部分；網路抓取未在此測）"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()


def test_risk_engine_has_states_and_rules():
    for s in ['新觸發', '持續中', '已解除', '未觸發', '累積中']: assert s in HTML
    assert 'function rtBuild' in HTML and 'function renderRT' in HTML


def test_trend_card_no_fake_confidence():
    assert '依當日資料・非機率' in HTML


def test_us_pending_not_demo():
    assert 'function usPending' in HTML and '待串接' in HTML


def test_stale_oecd_series_removed():
    import market
    assert 'USALOLITONOSTSAM' not in market.LONG


def test_tdcc_variants_reported_without_loosening():
    import flows
    per = {'1101': {'sh_tot': 100, 'adj': 3, 'lv': {i: (0, 0) for i in range(1, 15)} | {15: (100, 100.0)}}}
    r = flows.tdcc_verify(per)
    assert r['ok_shares'] == 0            # 加上調整數後 103≠100，仍判不符（未放寬）
    assert r['variants']['adj_excl'] == 1  # 但「不含調整數」對得上 → 診斷資訊
    assert r['variants']['bad_with_adj'] == 1


def test_calendar_derived_past_labels_source():
    import calendar_tw
    h, last = calendar_tw.derived_past()
    assert last and all('反推' in v for v in h.values())
    assert '2026-12-25' not in h or '反推' in h['2026-12-25']
