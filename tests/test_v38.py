"""v38：量化精選股"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
HTML = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
import picks


def test_view_wired():
    assert '<section data-view="picks"' in HTML and 'function renderPicks' in HTML and '<a href="#picks">精選股</a>' in HTML


def test_rating_thresholds():
    assert picks.rating(95) == '強力買進' and picks.rating(80) == '強力買進' and picks.rating(79.9) == '買進'
    assert picks.rating(40) == '持有' and picks.rating(20) == '賣出' and picks.rating(0) == '強力賣出'


def test_pct_rank_needs_sample():
    assert picks.pct_rank({str(i): i for i in range(10)}) == {}
    r = picks.pct_rank({str(i): i for i in range(100)})
    assert r['99'] == 100.0 and r['0'] == 1.0


def test_workflow_runs_after_taiex():
    y = open(os.path.join(ROOT, '.github/workflows/fetch.yml'), encoding='utf-8').read()
    assert y.index('picks.py') > y.index('taiex_hist.py')
